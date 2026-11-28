# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Explicit static rounding for constrained square root and exponent scaling."""

from fractions import Fraction
import math
import struct

import pytest

from test_bits_hints import bitcode
from test_constrained_math import constrained_ir as math_ir
from test_constrained_minmax_ldexp import constrained_ir as scale_ir
from test_floating_integer import FLOATS, float_bits
from test_llvm import LLVMError, WasmTrap, compile_ir, evaluate, font


MODES = ('tonearest', 'tonearestaway', 'upward', 'downward', 'towardzero')
NEAREST = {'tonearest', 'tonearestaway'}


def sqrt_reference(bits, width, mode):
    sign = 1 << (width - 1)
    infinity = float_bits(math.inf, width)
    if bits in (0, sign, infinity):
        return bits
    if bits & sign or bits > infinity:
        return float_bits(math.nan, width)

    def rational(encoding):
        return Fraction(struct.unpack(FLOATS[width][1], encoding.to_bytes(width // 8, 'big'))[0])

    exact = rational(bits)
    guess = float_bits(math.sqrt(float(exact)), width)
    square = rational(guess)**2
    if square == exact:
        return guess
    low = guess - 1 if square > exact else guess
    high = low + 1
    assert rational(low)**2 < exact < rational(high)**2
    if mode == 'upward':
        return high
    if mode in ('downward', 'towardzero'):
        return low
    midpoint = (rational(low) + rational(high)) / 2
    if exact == midpoint**2:
        return high if mode == 'tonearestaway' or low & 1 else low
    return high if exact > midpoint**2 else low


@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('width', [32, 64])
@pytest.mark.parametrize('vector', [False, True])
def test_sqrt_static_rounding(width, vector, mode):
    source, _ = math_ir('sqrt', width, vector, rounding=mode)
    program = compile_ir(bitcode(source) if vector else source)
    sign = 1 << (width - 1)
    infinity = float_bits(math.inf, width)
    one = float_bits(1.0, width)
    four = float_bits(4.0, width)
    cases = (0, sign, 1, 2, one - 1, one, one + 1, float_bits(2.0, width),
             four - 1, four, four + 1, infinity - 1, infinity, infinity | 1,
             sign | one, sign | 1)
    lanes = 2 if vector else 1
    for index in range(0, len(cases), lanes):
        inputs = cases[index:index + lanes]
        expected = tuple(sqrt_reference(value, width, mode) for value in inputs)
        assert evaluate(program, inputs) == (expected, set()), (width, mode, inputs)


@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('vector', [False, True])
def test_binary16_sqrt_static_rounding_in_harfbuzz(vector, mode, tmp_path):
    source, name = math_ir('sqrt', 16, vector, rounding=mode)
    bits = (0, 0x8000, 1, 2, 0x03ff, 0x0400, 0x3bff, 0x3c00, 0x3c01, 0x4000,
            0x43ff, 0x4400, 0x4401, 0x7bff, 0x7c00, 0xfc00, 0x7c01, 0xfe01,
            0xbc00, 0x8001)
    lanes = 2 if vector else 1
    with font(tmp_path, bitcode(source) if vector else source, optimize=True) as machine:
        assert machine.manifest['floating_bit_intrinsics'] == [name]
        for offset in range(0, len(bits), lanes):
            inputs = bits[offset:offset + lanes]
            expected = tuple(sqrt_reference(value, 16, mode) for value in inputs)
            assert machine.invoke(*inputs) == (expected if vector else expected[0]), (mode, inputs)


@pytest.mark.parametrize('denormals,expected', [
    ('dynamic,ieee', (0x0c00, 0x7e00)),
    ('dynamic,preserve-sign', (0, 0x8000)),
    ('ieee,positive-zero', (0, 0)),
])
def test_binary16_sqrt_input_denormals_use_generic_mode(denormals, expected):
    source, _ = math_ir('sqrt', 16, vector=True, rounding='upward',
                        attributes=f'"denormal-fp-math"="{denormals}" "denormal-fp-math-f32"="ieee"')
    program = compile_ir(bitcode(source))
    assert evaluate(program, (1, 0x8001)) == (expected, set())
    assert evaluate(program, (0x8000, 0x7c00)) == ((0x8000, 0x7c00), set())


def test_binary16_sqrt_keeps_vector_poison_local(tmp_path):
    source = """declare <2 x half> @llvm.experimental.constrained.sqrt.v2f16(<2 x half>, metadata, metadata)
define i16 @compute(i1 %lane) strictfp {
  %root = call <2 x half> @llvm.experimental.constrained.sqrt.v2f16(
      <2 x half> <half 2.0, half poison>, metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %selected = extractelement <2 x half> %root, i1 %lane
  %bits = bitcast half %selected to i16
  ret i16 %bits
}"""
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0) == 0x3da9
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


@pytest.mark.parametrize('options,error', [
    ({'rounding': 'dynamic'}, 'requires a static IEEE rounding mode'),
    ({'exceptions': 'maytrap'}, 'requires fpexcept.ignore'),
    ({'exceptions': 'strict'}, 'requires fpexcept.ignore'),
    ({'attributes': '"denormal-fp-math"="ieee,dynamic" "denormal-fp-math-f32"="ieee"'},
     'dynamic input denormal mode'),
    ({'flags': 'nnan '}, 'fast-math'),
])
def test_binary16_sqrt_rejects_unsupported_controls(options, error):
    source, _ = math_ir('sqrt', 16, **options)
    with pytest.raises(LLVMError, match=error):
        compile_ir(source, optimize=True)


def ldexp_cases(width, mode):
    sign = 1 << (width - 1)
    infinity = float_bits(math.inf, width)
    fraction, bias = {16: (10, 15), 32: (23, 127), 64: (52, 1023)}[width]
    smallest_normal = 1 << fraction
    one = float_bits(1.0, width)
    midpoint_scale = -(bias + fraction)
    quiet_bit = 1 << (fraction - 1)
    for sign_bit, away in ((0, mode == 'upward'), (sign, mode == 'downward')):
        half_up = int(away or mode == 'tonearestaway')
        inexact_up = int(away or mode in NEAREST)
        overflow = infinity if inexact_up else infinity - 1
        yield (sign_bit | one, (1 << 31) - 1), sign_bit | overflow
        yield (sign_bit | one, -(1 << 31)), sign_bit | int(away)
        yield (sign_bit | (one - 1), midpoint_scale), sign_bit | int(away)
        yield (sign_bit | one, midpoint_scale), sign_bit | half_up
        yield (sign_bit | (one + 1), midpoint_scale), sign_bit | inexact_up
        yield (sign_bit | 3, -1), sign_bit | (1 + inexact_up)
        yield (sign_bit | (smallest_normal * 2 - 1), -1), sign_bit | (smallest_normal - 1 + inexact_up)
        yield (sign_bit | 1, fraction), sign_bit | smallest_normal
        yield (sign_bit, (1 << 31) - 1), sign_bit
        yield (sign_bit | infinity, -(1 << 31)), sign_bit | infinity
        yield (sign_bit | infinity | 0x35, 0), sign_bit | infinity | quiet_bit | 0x35


@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('width', [16, 32, 64])
@pytest.mark.parametrize('lanes', [0, 2])
def test_ldexp_static_rounding(width, lanes, mode):
    source, _ = scale_ir('ldexp', width, lanes, rounding=mode)
    program = compile_ir(bitcode(source) if lanes else source)
    cases = list(ldexp_cases(width, mode))
    lanes = lanes or 1
    for index in range(0, len(cases), lanes):
        lane_cases = cases[index:index + lanes]
        args = tuple(value for (value, _), _ in lane_cases)
        exponents = tuple(exponent & 0xffffffff for (_, exponent), _ in lane_cases)
        expected = tuple(result for _, result in lane_cases)
        assert evaluate(program, args + exponents) == (expected, set()), (width, mode, lane_cases)


@pytest.mark.parametrize('denormals,expected', [('ieee', 0x80000001), ('preserve-sign,ieee', 0x80000000),
                                               ('positive-zero,ieee', 0), ('ieee,preserve-sign', 0x80000000)])
def test_ldexp_directed_rounding_respects_denormal_modes(denormals, expected):
    source, _ = scale_ir('ldexp', 32, rounding='downward', attributes=f'"denormal-fp-math"="{denormals}"')
    assert evaluate(compile_ir(source), (0x80000001, 0xffffffff)) == ((expected,), set())


def test_upward_sqrt_runs_in_harfbuzz(tmp_path):
    source, _ = math_ir('sqrt', 32, rounding='upward')
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0x40000000) == 0x3fb504f4
        assert machine.invoke(0x80000000) == 0x80000000


def test_downward_ldexp_runs_in_harfbuzz_and_keeps_poison_local(tmp_path):
    source = '''declare <2 x float> @llvm.experimental.constrained.ldexp.v2f32.v2i32(
        <2 x float>, <2 x i32>, metadata, metadata)
define i32 @compute(i32 %bits, i1 %lane) strictfp {
  %value = bitcast i32 %bits to float
  %input = insertelement <2 x float> poison, float %value, i32 0
  %scaled = call <2 x float> @llvm.experimental.constrained.ldexp.v2f32.v2i32(
      <2 x float> %input, <2 x i32> <i32 -150, i32 0>,
      metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %selected = extractelement <2 x float> %scaled, i1 %lane
  %result = bitcast float %selected to i32
  ret i32 %result
}'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0xbf800000, 0) == 0x80000001
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0xbf800000, 1)
