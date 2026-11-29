# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Floating reductions with a start value, lane masks, and explicit length."""
from functools import reduce
from itertools import product
import json
import math

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, evaluate, font
from build_examples import DEMOS, demo_options
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_extrema_reduce import EXTREMA
from test_floating_integer import float_bits
from test_floating_minmax import number, reference
from test_vectors import native_vector


OPERATIONS = ('fadd', 'fmul', *EXTREMA)
EXAMPLE = HERE / 'examples/vp-floating-reductions.ll'


def reduction_ir(op, width, *, native=False, attributes=''):
    typ = 'float' if width == 32 else 'double'
    scalar, ints, floats, mask = f'i{width}', f'<2 x i{width}>', f'<2 x {typ}>', '<2 x i1>'
    intrinsic = f'@llvm.vp.reduce.{op}.v2f{width}'
    lines = [] if native else [f'declare {typ} {intrinsic}({typ}, {floats}, {mask}, i32)']
    operation = EXTREMA.get(op)
    if native and operation:
        lines.append(f'declare {typ} @llvm.{operation}.f{width}({typ}, {typ})')
    lines += [
        f'define {scalar} @compute({scalar} %initial, {ints} %bits, {mask} %mask, i32 %evl) {attributes} {{',
        f'  %start = bitcast {scalar} %initial to {typ}',
        f'  %values = bitcast {ints} %bits to {floats}',
    ]
    if native:
        result = '%start'
        for lane in range(2):
            previous, result = result, f'%r{lane}'
            operands = f'{typ} {previous}, %value{lane}'
            if operation:
                step = f'call {typ} @llvm.{operation}.f{width}({typ} {previous}, {typ} %value{lane})'
            else:
                step = f'{op} {operands}'
            lines += [
                f'  %mask{lane} = extractelement {mask} %mask, i32 {lane}',
                f'  %within{lane} = icmp ult i32 {lane}, %evl',
                f'  %enabled{lane} = and i1 %mask{lane}, %within{lane}',
                f'  %value{lane} = extractelement {floats} %values, i32 {lane}',
                f'  %step{lane} = {step}',
                f'  {result} = select i1 %enabled{lane}, {typ} %step{lane}, {typ} {previous}',
            ]
    else:
        result = '%reduced'
        lines.append(f'  {result} = call {typ} {intrinsic}({typ} %start, {floats} %values, {mask} %mask, i32 %evl)')
    return '\n'.join(lines + [f'  %output = bitcast {typ} {result} to {scalar}', f'  ret {scalar} %output', '}'])


@pytest.mark.parametrize('width', [32, 64])
@pytest.mark.parametrize('op', OPERATIONS)
def test_vp_floating_reductions_match_native(op, width, tmp_path):
    source = reduction_ir(op, width)
    binary = width == 64
    source = bitcode(source) if binary else source
    program = compile_ir(source, optimize=binary)
    sign = 1 << (width - 1)
    values = payloads(width)
    cases = [(value, values[-i - 1], values[i // 2]) for i, value in enumerate(values)]
    cases += [(sign, 0, sign), (0, sign, 0), (values[7], values[8], values[9])]
    if op == 'fadd':
        large, one = float_bits(2**(24 if width == 32 else 53), width), float_bits(1.0, width)
        cases += [(large, one, large | sign), (large, large | sign, one)]
    elif op == 'fmul':
        largest, two, half = values[6] - 1, float_bits(2.0, width), float_bits(0.5, width)
        cases += [(largest, two, half), (largest, half, two), (1, half, two), (1, two, half)]
    with native_vector(tmp_path, reduction_ir(op, width, native=True), link_flags=('-lm',)) as native, font(
        tmp_path, source, optimize=binary
    ) as machine:
        assert machine.manifest['vp_intrinsics'] == [f'llvm.vp.reduce.{op}.v2f{width}']
        for index, (start, *lanes) in enumerate(cases):
            for mask, evl in product(product(range(2), repeat=2), range(3)):
                args = start, *lanes, *mask, evl
                selected = [bits for lane, bits in enumerate(lanes) if lane < evl and mask[lane]]
                native_bits = native(*args)
                if not selected:
                    expected = start
                elif op in EXTREMA:
                    expected = reduce(lambda a, b: reference(EXTREMA[op], a, b, width), selected, start)
                    if not any(math.isnan(number(bits, width)) for bits in (start, *selected)):
                        if op in ('fmin', 'fmax') and expected & (sign - 1) == 0:
                            assert native_bits & (sign - 1) == 0
                        else:
                            assert native_bits == expected
                else:
                    expected = values[8] if math.isnan(number(native_bits, width)) else native_bits
                assert evaluate(program, args) == ((expected,), set()), args
                if index % 5 == 0 and (mask, evl) in [((1, 1), 2), ((0, 1), 2), ((1, 1), 0)]:
                    assert machine.invoke(*args) == expected


@pytest.mark.parametrize('op,mode,values,expected', [
    ('fmaximum', 'positive-zero,ieee', (0x80000002, 0x80000001, 0x80000000), 0x80000000),
    ('fmaximum', 'ieee,positive-zero', (0x80000002, 0x80000001, 0x80000000), 0),
    ('fmul', 'positive-zero,ieee', (0x80800000, 0x3f000000, 0x40000000), 0),
    ('fmul', 'ieee,preserve-sign', (0x80800000, 0x3f000000, 0x40000000), 0x80000000),
])
def test_vp_reduction_denormal_modes_and_empty_result(op, mode, values, expected):
    source = reduction_ir(op, 32, attributes=f'"denormal-fp-math-f32"="{mode}"')
    program = compile_ir(source)
    assert evaluate(program, (*values, 1, 1, 2)) == ((expected,), set())
    assert evaluate(program, (*values, 0, 0, 2)) == ((values[0],), set())
    assert evaluate(program, (0x80000001, *values[1:], 1, 1, 0)) == ((0x80000001,), set())


@pytest.mark.parametrize('op', OPERATIONS)
def test_vp_reduction_poison_and_length_controls(op, tmp_path):
    name = f'@llvm.vp.reduce.{op}.v2f32'
    source = f'''declare float {name}(float, <2 x float>, <2 x i1>, i32)
define i32 @compute(i1 %poison_start, i1 %enable, i1 %poison_mask, i1 %poison_length, i32 %evl) {{
  %start = select i1 %poison_start, float poison, float 2.0
  %length = select i1 %poison_length, i32 poison, i32 %evl
  %tail = select i1 %poison_mask, i1 poison, i1 %enable
  %mask = insertelement <2 x i1> <i1 true, i1 poison>, i1 %tail, i32 1
  %value = call float {name}(float %start, <2 x float> <float 1.0, float poison>, <2 x i1> %mask, i32 %length)
  %bits = bitcast float %value to i32
  ret i32 %bits
}}'''
    expected = float_bits({'fadd': 3.0, 'fmin': 1.0, 'fminimum': 1.0}.get(op, 2.0), 32)
    with font(tmp_path, source) as machine:
        assert machine.invoke(0, 1, 1, 0, 1) == expected
        assert machine.invoke(0, 0, 0, 0, 2) == expected
        assert machine.invoke(0, 1, 1, 0, 0) == float_bits(2.0, 32)
        for args, trap in [
            ((1, 0, 0, 0, 0), 'poison_result'),
            ((0, 1, 0, 0, 2), 'poison_result'),
            ((0, 1, 1, 0, 2), 'unsupported_poison_vp_control'),
            ((0, 0, 0, 1, 1), 'unsupported_poison_vp_control'),
            ((0, 0, 0, 0, 3), 'undefined_behavior'),
        ]:
            with pytest.raises(WasmTrap, match=trap):
                machine.invoke(*args)


@pytest.mark.parametrize('attributes,error', [
    ('strictfp', 'strictfp'),
    ('"denormal-fp-math"="ieee,dynamic"', 'dynamic input denormal mode'),
    ('"denormal-fp-math"="dynamic,ieee"', 'dynamic output denormal mode'),
])
def test_vp_reduction_validates_environment(attributes, error):
    with pytest.raises(LLVMError, match=error):
        compile_ir(reduction_ir('fadd', 32, attributes=attributes), optimize=True)


def test_vp_reduction_bundle(tmp_path):
    name, source, function, inputs, expected = next(demo for demo in DEMOS if demo[1] == EXAMPLE.name)
    bundled = HERE / 'fonts' / f'{name}.ttf'
    with font(tmp_path, EXAMPLE.with_suffix('.bc'), function=function, **demo_options(source)) as machine:
        assert machine.path.read_bytes() == bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest == {**manifest, 'llvm_version': list(llvm.llvm_version_info)}
        assert machine.invoke(*inputs) == expected
