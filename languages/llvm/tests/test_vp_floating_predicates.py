# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Native references and lane-local poison for VP floating predicates."""
from itertools import product
import json

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, font
from build_examples import DEMOS, demo_options
from test_bits_hints import bitcode
from test_floating_bits import ieee_class, payloads
from test_floating_compare import PREDICATES
from test_vectors import native_vector


EXAMPLE = HERE / 'examples/vp-floating-predicates.ll'
FUNCTION = 'vp_floating_predicates'
VP_PREDICATES = tuple(predicate for predicate in PREDICATES if predicate not in ('false', 'true'))


def predicate_ir(width):
    typ = {16: 'half', 32: 'float', 64: 'double'}[width]
    return (EXAMPLE.read_text().replace('v2f32', f'v2f{width}').replace('x float>', f'x {typ}>')
            .replace('<2 x i32> %a', f'<2 x i{width}> %a').replace('<2 x i32> %b', f'<2 x i{width}> %b'))


@pytest.mark.parametrize('width,binary', [(16, False), (16, True), (32, False), (64, True)])
@pytest.mark.parametrize('predicate', VP_PREDICATES)
def test_vp_floating_predicates_match_native(width, binary, predicate, tmp_path):
    class_masks = (0, 3, 144, 1023) if width != 16 else (0, 3, 144, 1023, *(1 << i for i in range(10)))
    class_mask = class_masks[VP_PREDICATES.index(predicate) % len(class_masks)]
    source = predicate_ir(width).replace('!"olt"', f'!"{predicate}"')
    source = source.replace('i32 3, <2 x i1> %mask', f'i32 {class_mask}, <2 x i1> %mask')
    typ = {16: 'half', 32: 'float', 64: 'double'}[width]
    floats = f'<2 x {typ}>'
    native_source = '\n'.join(line for line in source.splitlines() if not line.startswith('declare'))
    native_source = f'declare <2 x i1> @llvm.is.fpclass.v2f{width}({floats}, i32 immarg)\n' + native_source
    native_source = native_source.replace(
        f'call <2 x i1> @llvm.vp.fcmp.v2f{width}({floats} %left, {floats} %right, metadata !"{predicate}", <2 x i1> %mask, i32 %evl)',
        f'fcmp {predicate} {floats} %left, %right',
    ).replace(
        f'@llvm.vp.is.fpclass.v2f{width}({floats} %left, i32 {class_mask}, <2 x i1> %mask, i32 %evl)',
        f'@llvm.is.fpclass.v2f{width}({floats} %left, i32 {class_mask})',
    )
    inputs = payloads(width)
    with native_vector(tmp_path, native_source, function=FUNCTION) as native, font(
        tmp_path, bitcode(source) if binary else source, function=FUNCTION, optimize=binary
    ) as machine:
        assert set(machine.manifest['vp_intrinsics']) == {
            f'llvm.vp.fcmp.v2f{width}', f'llvm.vp.is.fpclass.v2f{width}',
        }
        for i, left in enumerate(inputs):
            a = (left, inputs[(i + 7) % len(inputs)])
            b = (inputs[len(inputs) - i - 1], a[1])
            for mask in product(range(2), repeat=2):
                for evl in range(3):
                    args = a + b + mask + (evl,)
                    actual = machine.invoke(*args)
                    assert actual == native(*args), args
                    assert actual[2:] == tuple(
                        int(i < evl and mask[i] and bool(ieee_class(bits, width) & class_mask))
                        for i, bits in enumerate(a)
                    )


@pytest.mark.parametrize('width,override,comparison', [
    (16, '', 1),
    (16, ' "denormal-fp-math-f32"="ieee"', 1),
    (32, '', 1),
    (32, ' "denormal-fp-math-f32"="ieee"', 0),
])
def test_vp_fcmp_input_denormals_and_raw_classification(width, override, comparison, tmp_path):
    source = predicate_ir(width).replace('i32 %evl) {', f'i32 %evl) "denormal-fp-math"="ieee,preserve-sign"{override} {{')
    source = source.replace('!"olt"', '!"oeq"').replace('i32 3, <2 x i1> %mask', 'i32 144, <2 x i1> %mask')
    sign = 1 << (width - 1)
    with font(tmp_path, source, function=FUNCTION) as machine:
        assert machine.invoke(1, sign | 1, 0, 0, 1, 1, 2) == (comparison, comparison, 1, 1)
        assert machine.invoke(0, sign, sign, 0, 1, 1, 2) == (1, 1, 0, 0)


@pytest.mark.parametrize('width,typ', [(16, 'half'), (32, 'float')])
@pytest.mark.parametrize('op', ['fcmp', 'is.fpclass'])
def test_vp_floating_predicate_poison_and_control(width, typ, op, tmp_path):
    cmp = op == 'fcmp'
    floats = f'<2 x {typ}>'
    signature = f'{floats}, metadata' if cmp else 'i32 immarg'
    argument = f'{floats} zeroinitializer, metadata !"olt"' if cmp else 'i32 8'
    intrinsic = f'@llvm.vp.{op}.v2f{width}'
    source = f'''declare <2 x i1> {intrinsic}({floats}, {signature}, <2 x i1>, i32)
define i1 @compute(i1 %lane, i1 %enable, i1 %poison_mask, i1 %poison_length, i32 %evl) {{
  %tail = select i1 %poison_mask, i1 poison, i1 %enable
  %mask = insertelement <2 x i1> <i1 true, i1 poison>, i1 %tail, i32 1
  %length = select i1 %poison_length, i32 poison, i32 %evl
  %result = call <2 x i1> {intrinsic}({floats} <{typ} -1.0, {typ} poison>, {argument}, <2 x i1> %mask, i32 %length)
  %selected = extractelement <2 x i1> %result, i1 %lane
  ret i1 %selected
}}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0, 1, 1, 0, 1) == 1
        assert machine.invoke(0, 0, 0, 0, 2) == 1
        for args, trap in [
            ((1, 1, 0, 0, 1), 'poison_result'),
            ((1, 0, 0, 0, 2), 'poison_result'),
            ((1, 1, 0, 0, 2), 'poison_result'),
            ((0, 1, 1, 0, 2), 'unsupported_poison_vp_control'),
            ((0, 1, 0, 1, 2), 'unsupported_poison_vp_control'),
            ((0, 1, 0, 0, 3), 'undefined_behavior'),
            ((0, 1, 0, 0, 0xffffffff), 'undefined_behavior'),
        ]:
            with pytest.raises(WasmTrap, match=trap):
                machine.invoke(*args)


@pytest.mark.parametrize('width', [16, 32])
@pytest.mark.parametrize('old,new,error', [
    ('i32 %evl) {', 'i32 %evl) "denormal-fp-math"="ieee,dynamic" {', 'dynamic'),
    ('i32 %evl) {', 'i32 %evl) strictfp {', 'strictfp'),
    ('i32 3, <2 x i1> %mask', 'i32 1024, <2 x i1> %mask', 'class mask|test mask'),
    ('i32 3, <2 x i1> %mask', 'i32 -1, <2 x i1> %mask', 'class mask|test mask'),
    ('i32 3, <2 x i1> %mask', 'i32 %evl, <2 x i1> %mask', 'immarg|class mask|test mask'),
    ('!"olt"', '!"slt"', 'predicate|comparison metadata'),
    ('!"olt"', '!"true"', 'predicate|comparison metadata'),
    ('!"olt"', '!"false"', 'predicate|comparison metadata'),
    ('%cmp = call', '%cmp = call nnan', 'fast-math|floating point type'),
])
def test_invalid_vp_floating_predicates(width, old, new, error):
    with pytest.raises(LLVMError, match=error):
        compile_ir(predicate_ir(width).replace(old, new), function=FUNCTION, optimize=True)


def test_vp_floating_predicates_bundle(tmp_path):
    name, source, function, inputs, expected = next(demo for demo in DEMOS if demo[0] == FUNCTION)
    bundled = HERE / 'fonts' / f'{name}.ttf'
    with font(tmp_path, EXAMPLE.with_suffix('.bc').read_bytes(), function=function, **demo_options(source)) as machine:
        assert machine.path.read_bytes() == bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest == {**manifest, 'llvm_version': list(llvm.llvm_version_info)}
        assert machine.invoke(*inputs) == expected
