# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Predicated float and integer casts checked against ordinary native LLVM casts."""
import json
import math

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, evaluate, font
from build_examples import DEMOS, demo_options
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_integer import float_bits
from test_floating_minmax import number
from test_masked_memory import encode
from test_vectors import native_vector


EXAMPLE = HERE / 'examples/vp-floating-conversions.ll'
FLOAT_NAMES = {'f16': 'half', 'f32': 'float', 'f64': 'double'}


def vector_type(code):
    return f'<2 x {FLOAT_NAMES.get(code, code)}>'


def cast_ir(op, source, target, *, native=False, attributes=''):
    src, dst = vector_type(source), vector_type(target)
    src_bits, dst_bits = vector_type('i' + source[1:]), vector_type('i' + target[1:])
    mask = '<2 x i1>'
    name = f'@llvm.vp.{op}.v2{target}.v2{source}'
    declaration = '' if native else f'declare {dst} {name}({src}, {mask}, i32)'
    input_value = '%bits' if src == src_bits else '%input'
    input_cast = '' if src == src_bits else f'%input = bitcast {src_bits} %bits to {src}'
    operation = (f'{op} {src} {input_value} to {dst}' if native else
                 f'call {dst} {name}({src} {input_value}, {mask} %mask, i32 %evl)')
    output_value = '%converted' if dst == dst_bits else '%integer_bits'
    output_cast = '' if dst == dst_bits else f'%integer_bits = bitcast {dst} %converted to {dst_bits}'
    return f'''{declaration}
define {dst_bits} @compute({src_bits} %bits, {mask} %mask, i32 %evl) {attributes} {{
  {input_cast}
  %converted = {operation}
  {output_cast}
  %length_lane = insertelement <2 x i32> poison, i32 %evl, i32 0
  %length = shufflevector <2 x i32> %length_lane, <2 x i32> poison, <2 x i32> zeroinitializer
  %within = icmp ult <2 x i32> <i32 0, i32 1>, %length
  %enabled = and {mask} %within, %mask
  %result = select {mask} %enabled, {dst_bits} {output_value}, {dst_bits} zeroinitializer
  ret {dst_bits} %result
}}'''


@pytest.mark.parametrize('op,source,target', [
    ('fpext', 'f32', 'f64'), ('fptrunc', 'f64', 'f32'),
    ('sitofp', 'i1', 'f32'), ('sitofp', 'i65', 'f64'),
    ('uitofp', 'i33', 'f32'), ('uitofp', 'i128', 'f64'),
    ('fptosi', 'f32', 'i8'), ('fptosi', 'f64', 'i65'),
    ('fptoui', 'f32', 'i128'), ('fptoui', 'f64', 'i1'),
])
def test_vp_casts_match_native(op, source, target, tmp_path):
    src_width, dst_width = int(source[1:]), int(target[1:])
    to_integer = op in ('fptosi', 'fptoui')
    if source.startswith('f'):
        inputs = payloads(src_width)
        if op == 'fptrunc':
            for value in (1.0 + 2**-24, 1.0 + 3 * 2**-24, 2**-150, 2**128 - 2**103):
                midpoint = float_bits(value, src_width)
                inputs.extend(range(midpoint - 1, midpoint + 2))
        elif to_integer:
            bound = 2.0**(dst_width - (op == 'fptosi'))
            inputs += [float_bits(x, src_width) for x in (-bound - 0.5, -bound, -1, -0.75, 0.75, 1, bound)]
    else:
        sign = 1 << (src_width - 1)
        inputs = [0, 1, sign - 1, sign, 2 * sign - 1]
        for halfway in (2**24 + 1, 2**53 + 1):
            if halfway + 1 < 2 * sign:
                inputs.extend(range(halfway - 1, halfway + 2))
    ir = cast_ir(op, source, target)
    native_ir = cast_ir(op, source, target, native=True)
    preferred_nan = 0x7fc00000 if dst_width == 32 else 0x7ff8000000000000
    binary = max(src_width, dst_width) >= 64
    with native_vector(tmp_path, native_ir) as native, font(
        tmp_path, bitcode(ir) if binary else ir, optimize=binary
    ) as machine:
        assert machine.manifest['vp_intrinsics'] == [f'llvm.vp.{op}.v2{target}.v2{source}']
        for i, left in enumerate(inputs):
            lanes = left, inputs[(i + 5) % len(inputs)]
            numbers = tuple(number(bits, src_width) for bits in lanes) if source.startswith('f') else ()
            for mask, evl in [((1, 1), 2), ((0, 1), 2), ((1, 1), 1), ((1, 0), 0)]:
                args = (*encode(lanes, src_width), *mask, evl)
                enabled = [mask[lane] and lane < evl for lane in range(2)]
                if to_integer:
                    lower = -int(bound) if op == 'fptosi' else 0
                    if any(on and (not math.isfinite(value) or not lower <= int(value) < int(bound))
                           for on, value in zip(enabled, numbers)):
                        with pytest.raises(WasmTrap, match='poison_result'):
                            machine.invoke(*args)
                        continue
                expected = list(native(*args))
                if op in ('fpext', 'fptrunc'):
                    for lane, (on, value) in enumerate(zip(enabled, numbers)):
                        if on and math.isnan(value):
                            expected[lane] = preferred_nan
                assert machine.invoke(*args) == tuple(expected), (op, source, target, args)


@pytest.mark.parametrize('op,source,target,attributes,args,expected', [
    ('fpext', 'f32', 'f64', '"denormal-fp-math"="ieee" "denormal-fp-math-f32"="ieee,preserve-sign"',
     (1, 0x80000001, 1, 1, 2), (0, 0x8000000000000000)),
    ('fptrunc', 'f64', 'f32', '"denormal-fp-math"="ieee" "denormal-fp-math-f32"="preserve-sign,dynamic"',
     (float_bits(2**-149, 64), float_bits(-2**-149, 64), 1, 1, 2), (0, 0x80000000)),
])
def test_vp_precision_casts_use_modes_for_each_type(op, source, target, attributes, args, expected):
    program = compile_ir(cast_ir(op, source, target, attributes=attributes))
    assert evaluate(program, args) == (expected, set())


def test_vp_cast_poison_and_length_controls(tmp_path):
    source = '''declare <2 x i8> @llvm.vp.fptosi.v2i8.v2f64(<2 x double>, <2 x i1>, i32)
define i8 @compute(i1 %lane, i1 %poison_mask, i1 %poison_length, i32 %evl) {
  %tail = select i1 %poison_mask, i1 poison, i1 true
  %mask = insertelement <2 x i1> <i1 true, i1 poison>, i1 %tail, i32 1
  %length = select i1 %poison_length, i32 poison, i32 %evl
  %values = call <2 x i8> @llvm.vp.fptosi.v2i8.v2f64(
    <2 x double> <double 3.75, double poison>, <2 x i1> %mask, i32 %length)
  %result = extractelement <2 x i8> %values, i1 %lane
  ret i8 %result
}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0, 1, 0, 1) == 3
        for args in ((1, 1, 0, 1), (1, 0, 0, 2)):
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(*args)
        for args in ((0, 1, 0, 2), (0, 0, 1, 1)):
            with pytest.raises(WasmTrap, match='unsupported_poison_vp_control'):
                machine.invoke(*args)
        with pytest.raises(WasmTrap, match='undefined_behavior'):
            machine.invoke(0, 0, 0, 3)


@pytest.mark.parametrize('op,source,target,attributes,error', [
    ('fpext', 'f32', 'f64', '"denormal-fp-math-f32"="ieee,dynamic"', 'dynamic input denormal mode'),
    ('fptrunc', 'f64', 'f32', '"denormal-fp-math-f32"="dynamic,ieee"', 'dynamic output denormal mode'),
    ('sitofp', 'i8', 'f32', 'strictfp', 'strictfp'),
    ('fptoui', 'f32', 'i129', '', 'unsupported integer type'),
])
def test_vp_casts_validate_before_optimization(op, source, target, attributes, error):
    with pytest.raises(LLVMError, match=error):
        compile_ir(cast_ir(op, source, target, attributes=attributes), optimize=True)


def test_vp_floating_conversions_bundle(tmp_path):
    name, source, function, inputs, expected = next(demo for demo in DEMOS if demo[1] == EXAMPLE.name)
    bundled = HERE / 'fonts' / f'{name}.ttf'
    with font(tmp_path, EXAMPLE.with_suffix('.bc'), function=function, **demo_options(source)) as machine:
        assert machine.path.read_bytes() == bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest == {**manifest, 'llvm_version': list(llvm.llvm_version_info)}
        assert machine.invoke(*inputs) == expected
