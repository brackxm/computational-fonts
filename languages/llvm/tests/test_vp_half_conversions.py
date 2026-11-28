# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Binary16 VP conversions in native HarfBuzz."""
import math

import pytest

from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_integer import float_bits
from test_floating_minmax import FORMATS, number
from test_llvm import LLVMError, WasmTrap, compile_ir, evaluate, font
from test_masked_memory import encode
from test_vectors import native_vector
from test_vp_floating_conversions import cast_ir


@pytest.mark.parametrize('op,source,target,binary', [
    ('fpext', 'f16', 'f32', False), ('fpext', 'f16', 'f64', True),
    ('fptrunc', 'f32', 'f16', True), ('fptrunc', 'f64', 'f16', False),
])
def test_vp_half_precision_casts(op, source, target, binary, tmp_path):
    src_width, dst_width = int(source[1:]), int(target[1:])
    inputs = payloads(src_width)
    if op == 'fptrunc':
        sign = 1 << (src_width - 1)
        # Both binary64 neighbors of each midpoint would first round to the
        # same binary32 value, masking a double-rounding error.
        for midpoint in (1 + 2**-11, 1 + 3 * 2**-11, 2**-25, 65520):
            bits = float_bits(midpoint, src_width)
            inputs.extend((bits + delta) | s for delta in (-1, 0, 1) for s in (0, sign))
    text = cast_ir(op, source, target)
    with font(tmp_path, bitcode(text) if binary else text, optimize=True) as machine:
        assert machine.manifest['vp_intrinsics'] == [f'llvm.vp.{op}.v2{target}.v2{source}']
        for lane0, lane1 in zip(inputs, reversed(inputs)):
            values = [number(bits, src_width) for bits in (lane0, lane1)]
            converted = [FORMATS[dst_width][2] if math.isnan(value) else float_bits(value, dst_width)
                         for value in values]
            for mask, evl in [((1, 1), 2), ((0, 1), 2), ((1, 1), 1), ((1, 0), 0)]:
                expected = tuple(value if mask[i] and i < evl else 0 for i, value in enumerate(converted))
                assert machine.invoke(lane0, lane1, *mask, evl) == expected


@pytest.mark.parametrize('op,width', [('sitofp', 1), ('uitofp', 16), ('sitofp', 33), ('uitofp', 128)])
def test_vp_integer_to_half_matches_native(op, width, tmp_path):
    shape = f'i{width}'
    sign = 1 << (width - 1)
    inputs = [0, 1, sign - 1, sign, 2 * sign - 1]
    if width >= 16:
        inputs += [2048, 2049, 2051, 65504, 65519, 65520, 65521]
    if op == 'sitofp' and width >= 17:
        inputs += [value % (2 * sign) for value in (-2049, -65519, -65520, -65521)]
    source = cast_ir(op, shape, 'f16')
    with (font(tmp_path, bitcode(source) if width > 64 else source) as machine,
          native_vector(tmp_path, cast_ir(op, shape, 'f16', native=True)) as native):
        for lane0, lane1 in zip(inputs, reversed(inputs)):
            for mask, evl in [((1, 1), 2), ((1, 0), 2), ((1, 1), 1), ((0, 0), 0)]:
                args = (*encode((lane0, lane1), width), *mask, evl)
                assert machine.invoke(*args) == native(*args), (op, width, args)


@pytest.mark.parametrize('op,width', [('fptosi', 1), ('fptoui', 8), ('fptosi', 65), ('fptoui', 128)])
def test_vp_half_to_integer_result_and_poison(op, width, tmp_path):
    source = cast_ir(op, 'f16', f'i{width}')
    signed = op == 'fptosi'
    limit = 1 << (width - int(signed))
    lower = -limit if signed else 0
    inputs = payloads(16) + [float_bits(value, 16) for value in
                            (-256, -1.5, -0.75, 0.75, 1, 3.75, 255.875, 256, 32768)]
    with font(tmp_path, bitcode(source) if width > 64 else source) as machine:
        for lane0, lane1 in zip(inputs, reversed(inputs)):
            for mask, evl in [((1, 1), 2), ((0, 1), 2), ((1, 1), 1), ((0, 0), 0)]:
                args = lane0, lane1, *mask, evl
                values = [number(bits, 16) if mask[i] and i < evl else 0
                          for i, bits in enumerate((lane0, lane1))]
                if any(not math.isfinite(value) or not lower <= int(value) < limit for value in values):
                    with pytest.raises(WasmTrap, match='poison_result'):
                        machine.invoke(*args)
                else:
                    expected = tuple(encode((int(value) % (1 << width) for value in values), width))
                    assert machine.invoke(*args) == expected, (op, width, args)


@pytest.mark.parametrize('op,source,target,attributes,inputs,expected', [
    ('fpext', 'f16', 'f32', '"denormal-fp-math"="dynamic,preserve-sign" "denormal-fp-math-f32"="ieee,dynamic"',
     (1, 0x8001), (0, 0x80000000)),
    ('fpext', 'f16', 'f64', '"denormal-fp-math-f32"="dynamic"',
     (1, 0x8001), (float_bits(2**-24, 64), float_bits(-2**-24, 64))),
    ('fptrunc', 'f32', 'f16', '"denormal-fp-math"="preserve-sign,dynamic" "denormal-fp-math-f32"="dynamic,ieee"',
     (float_bits(2**-24, 32), float_bits(-2**-24, 32)), (0, 0x8000)),
    ('fptrunc', 'f64', 'f16', '"denormal-fp-math"="positive-zero,ieee" "denormal-fp-math-f32"="dynamic"',
     (float_bits(2**-24, 64), float_bits(-2**-24, 64)), (0, 0)),
])
def test_vp_half_precision_casts_use_denormal_modes_for_each_type(op, source, target, attributes, inputs, expected):
    program = compile_ir(cast_ir(op, source, target, attributes=attributes))
    assert evaluate(program, (*inputs, 1, 1, 2)) == (expected, set())


def test_vp_half_cast_poison_is_lane_local(tmp_path):
    source = '''declare <2 x i8> @llvm.vp.fptoui.v2i8.v2f16(<2 x half>, <2 x i1>, i32)
define i8 @compute(i1 %lane, i1 %enable, i1 %poison_mask, i1 %poison_length, i32 %evl) {
  %tail = select i1 %poison_mask, i1 poison, i1 %enable
  %mask = insertelement <2 x i1> <i1 true, i1 poison>, i1 %tail, i32 1
  %length = select i1 %poison_length, i32 poison, i32 %evl
  %values = call <2 x i8> @llvm.vp.fptoui.v2i8.v2f16(
    <2 x half> <half 3.75, half 256.0>, <2 x i1> %mask, i32 %length)
  %result = extractelement <2 x i8> %values, i1 %lane
  ret i8 %result
}'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0, 1, 1, 0, 1) == 3
        assert machine.invoke(0, 1, 0, 0, 2) == 3
        for args, error in [
            ((1, 1, 0, 0, 2), 'poison_result'),
            ((1, 0, 0, 0, 2), 'poison_result'),
            ((1, 1, 0, 0, 1), 'poison_result'),
            ((0, 1, 1, 0, 2), 'unsupported_poison_vp_control'),
            ((0, 1, 0, 1, 2), 'unsupported_poison_vp_control'),
            ((0, 1, 0, 0, 3), 'undefined_behavior'),
        ]:
            with pytest.raises(WasmTrap, match=error):
                machine.invoke(*args)


@pytest.mark.parametrize('op,source,target,attributes,error', [
    ('fpext', 'f16', 'f32', '"denormal-fp-math"="ieee,dynamic"', 'dynamic input denormal mode'),
    ('fptrunc', 'f32', 'f16', '"denormal-fp-math"="dynamic,ieee"', 'dynamic output denormal mode'),
    ('uitofp', 'i8', 'f16', 'strictfp', 'strictfp'),
    ('fptosi', 'f16', 'i129', '', 'unsupported integer type'),
    ('fptrunc', 'f16', 'f32', '', 'bit size.*must be larger'),
])
def test_vp_half_casts_validate_before_optimization(op, source, target, attributes, error):
    with pytest.raises(LLVMError, match=error):
        compile_ir(cast_ir(op, source, target, attributes=attributes), optimize=True)
