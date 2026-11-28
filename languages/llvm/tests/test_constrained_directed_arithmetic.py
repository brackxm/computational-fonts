# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Check constrained arithmetic using exact rational IEEE rounding."""

from contextlib import nullcontext
from fractions import Fraction
from itertools import product
import random
import struct

import pytest

from test_bits_hints import bitcode
from test_constrained_arithmetic import constrained_ir
from test_floating_integer import FLOATS, float_bits
from test_llvm import WasmTrap, compile_ir, evaluate, font


MODES = ('tonearest', 'tonearestaway', 'upward', 'downward', 'towardzero')
FRACTION_AND_BIAS = {16: (10, 15), 32: (23, 127), 64: (52, 1023)}


def reference(operation, a, b, width, mode):
    fraction, bias = FRACTION_AND_BIAS[width]
    sign_bit = 1 << (width - 1)
    infinity = (2 * bias + 1) << fraction
    quiet_nan = infinity | (1 << (fraction - 1))
    if operation == 'fsub':
        b ^= sign_bit
    a_mag, b_mag = a & (sign_bit - 1), b & (sign_bit - 1)
    either_infinite = a_mag == infinity or b_mag == infinity
    product_sign = (a ^ b) & sign_bit
    if max(a_mag, b_mag) > infinity:
        return quiet_nan
    if operation == 'frem':
        if a_mag == infinity or b_mag == 0:
            return quiet_nan
        if a_mag == 0 or b_mag == infinity:
            return a
    if operation == 'fdiv':
        if a_mag == b_mag and a_mag in (0, infinity):
            return quiet_nan
        if a_mag == infinity or b_mag == 0:
            return product_sign | infinity
        if a_mag == 0 or b_mag == infinity:
            return product_sign
    if either_infinite:
        if operation == 'fmul':
            return product_sign | infinity if a_mag and b_mag else quiet_nan
        if a_mag == b_mag and product_sign:
            return quiet_nan
        return a if a_mag == infinity else b

    def rational(bits):
        return Fraction(struct.unpack(FLOATS[width][1], bits.to_bytes(width // 8, 'big'))[0])

    left, right = rational(a), rational(b)
    if operation == 'frem':
        exact = left - int(left / right) * right
    elif operation == 'fdiv':
        exact = left / right
    elif operation == 'fmul':
        exact = left * right
    else:
        exact = left + right
    if exact == 0:
        if operation == 'frem':
            return a & sign_bit
        if operation == 'fmul':
            return product_sign
        if product_sign:
            return sign_bit if mode == 'downward' else 0
        return a & sign_bit

    sign = sign_bit if exact < 0 else 0
    magnitude = abs(exact)
    exponent = magnitude.numerator.bit_length() - magnitude.denominator.bit_length()
    if magnitude < Fraction(2)**exponent:
        exponent -= 1
    exponent = max(exponent, 1 - bias)
    units = magnitude / Fraction(2)**(exponent - fraction)
    significand, tail = divmod(units.numerator, units.denominator)
    nearest = mode in ('tonearest', 'tonearestaway')
    away = mode == ('downward' if sign else 'upward')
    if nearest:
        half = 2 * tail - units.denominator
        if half > 0 or (half == 0 and (mode == 'tonearestaway' or significand & 1)):
            significand += 1
    elif away and tail:
        significand += 1

    if exponent > bias or (exponent == bias and significand >= 2 << fraction):
        return sign | (infinity if nearest or away else infinity - 1)
    if exponent == 1 - bias and significand < 1 << fraction:
        return sign | significand
    return sign | (((exponent + bias) << fraction) + significand - (1 << fraction))


def cases(width, operation):
    fraction, bias = FRACTION_AND_BIAS[width]
    sign = 1 << (width - 1)
    infinity = float_bits(float('inf'), width)
    half = float_bits(0.5, width)
    one = float_bits(1.0, width)
    one_and_half = float_bits(1.5, width)
    two = float_bits(2.0, width)
    quarter_ulp = float_bits(2.0**(-fraction - 2), width)
    half_ulp = float_bits(2.0**(-fraction - 1), width)
    overflow_half_ulp = float_bits(2.0**(bias - fraction - 1), width)
    smallest_normal = 1 << fraction
    largest_finite = infinity - 1
    positive = [
        (0, 0), (one, 0), (one, one),
        (one, 1), (one, quarter_ulp), (one, half_ulp - 1), (one, half_ulp), (one, half_ulp + 1),
        (one + 1, half_ulp), (one + 1, one_and_half), (one + 3, one_and_half),
        (one + 1, one - 1), (one, one - 1), (one + 1, half),
        (largest_finite, overflow_half_ulp - 1), (largest_finite, overflow_half_ulp),
        (largest_finite, largest_finite), (largest_finite, two), (largest_finite, one + 1),
        (largest_finite, 1), (largest_finite, smallest_normal),
        (smallest_normal, smallest_normal - 1), (smallest_normal - 1, 1),
        (smallest_normal, half), (1, half), (1, half + 1), (3, half), (1, 1), (1, one + 1),
        (infinity, 0), (infinity, one), (infinity, infinity), (infinity | 1, one),
    ]
    if operation == 'fdiv':
        three = float_bits(3.0, width)
        positive.extend([
            (one, three), (one, one + 1), (one, infinity), (one, infinity | 1),
            (0, three), (0, infinity), (1, two - 1), (1, two), (1, two + 1),
            (3, two), (5, two), (2 * smallest_normal - 1, two), (1, largest_finite),
            (largest_finite, half), (largest_finite, one - 1), (smallest_normal, 1),
        ])
    for (a, b), (left_sign, right_sign) in product(positive, product((0, sign), repeat=2)):
        yield a | left_sign, b | right_sign
    rng = random.Random(617)
    for _ in range(28):
        yield rng.getrandbits(width), rng.getrandbits(width)


@pytest.mark.parametrize('rounding', MODES)
@pytest.mark.parametrize('operation,width', [
    *product(('fadd', 'fsub', 'fmul', 'fdiv'), (16, 32, 64)), ('frem', 16),
])
@pytest.mark.parametrize('lanes', [1, 2])
def test_constrained_arithmetic_rounding(operation, width, lanes, rounding, tmp_path):
    source = constrained_ir(operation, width, lanes if lanes > 1 else None, rounding='round.' + rounding)
    ir = bitcode(source) if lanes > 1 else source
    program = compile_ir(ir, optimize=True)
    inputs = list(cases(width, operation))
    with (font(tmp_path, ir, optimize=True) if width == 16 else nullcontext()) as machine:
        for index in range(0, len(inputs), lanes):
            pairs = inputs[index:index + lanes]
            left, right = zip(*pairs)
            expected = tuple(reference(operation, a, b, width, rounding) for a, b in pairs)
            assert evaluate(program, left + right) == (expected, set()), (operation, width, rounding, pairs)
            if machine is not None:
                assert machine.invoke(*(left + right)) == (expected if lanes > 1 else expected[0])


@pytest.mark.parametrize('mode,quotient,tiny,remainder', [
    ('ieee', 0xe400, 0x8001, 0x8001),
    ('preserve-sign,ieee', 0xe400, 0x8000, 0x8000),
    ('positive-zero,ieee', 0xe400, 0, 0),
    ('ieee,preserve-sign', 0xfc00, 0x8000, 0x7e00),
    ('ieee,positive-zero', 0x7c00, 0, 0x7e00),
])
def test_directed_half_division_and_remainder_use_generic_denormal_modes(mode, quotient, tiny, remainder):
    attributes = f'strictfp "denormal-fp-math"="{mode}" "denormal-fp-math-f32"="dynamic"'
    division = compile_ir(constrained_ir('fdiv', 16, rounding='round.downward', attributes=attributes))
    exact_remainder = compile_ir(constrained_ir('frem', 16, rounding='round.upward', attributes=attributes))
    assert evaluate(division, (0x0400, 0x8001)) == ((quotient,), set())
    assert evaluate(division, (0x8001, 0x4000)) == ((tiny,), set())
    assert evaluate(exact_remainder, (0x8400, 3)) == ((remainder,), set())


def test_constrained_half_remainder_ignores_dynamic_rounding(tmp_path):
    source = constrained_ir('frem', 16, rounding='round.dynamic')
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0x8400, 3) == 0x8001


@pytest.mark.parametrize('mode,expected', [
    ('ieee', 0x80000001),
    ('preserve-sign,ieee', 0x80000000),
    ('positive-zero,ieee', 0),
    ('ieee,preserve-sign', 0x80000000),
    ('ieee,positive-zero', 0),
])
def test_directed_multiply_honors_denormal_modes(mode, expected):
    source = constrained_ir('fmul', 32, rounding='round.downward',
                            attributes=f'strictfp "denormal-fp-math-f32"="{mode}"')
    assert evaluate(compile_ir(source), (0x80000001, 0x3f000000)) == ((expected,), set())


@pytest.mark.parametrize('mode,quotient,tiny', [
    ('ieee', 0xcb000000, 0x80000001),
    ('preserve-sign,ieee', 0xcb000000, 0x80000000),
    ('positive-zero,ieee', 0xcb000000, 0),
    ('ieee,preserve-sign', 0xff800000, 0x80000000),
    ('ieee,positive-zero', 0x7f800000, 0),
])
def test_directed_division_honors_denormal_modes(mode, quotient, tiny):
    source = constrained_ir('fdiv', 32, rounding='round.downward',
                            attributes=f'strictfp "denormal-fp-math-f32"="{mode}"')
    program = compile_ir(source)
    assert evaluate(program, (0x00800000, 0x80000001)) == ((quotient,), set())
    assert evaluate(program, (0x80000001, 0x40000000)) == ((tiny,), set())


def test_directed_division_runs_in_harfbuzz_and_keeps_poison_local(tmp_path):
    name = '@llvm.experimental.constrained.fdiv.v2f32'
    source = f'''declare <2 x float> {name}(<2 x float>, <2 x float>, metadata, metadata)
define i32 @compute(i32 %bits, i32 %divisor_bits, i1 %lane) strictfp {{
  %input = bitcast i32 %bits to float
  %divisor = bitcast i32 %divisor_bits to float
  %left = insertelement <2 x float> poison, float %input, i32 0
  %right = insertelement <2 x float> zeroinitializer, float %divisor, i32 0
  %quotient = call <2 x float> {name}(<2 x float> %left, <2 x float> %right,
      metadata !"round.towardzero", metadata !"fpexcept.ignore") strictfp
  %chosen = extractelement <2 x float> %quotient, i1 %lane
  %result = bitcast float %chosen to i32
  ret i32 %result
}}'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0x3f800000, 0x40400000, 0) == 0x3eaaaaaa
        assert machine.invoke(0x7f7fffff, 0x3f000000, 0) == 0x7f7fffff
        assert machine.invoke(0x7f7fffff, 0, 0) == 0x7f800000
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x3f800000, 0x40400000, 1)


def test_directed_subtraction_runs_in_harfbuzz_and_keeps_poison_local(tmp_path):
    name = '@llvm.experimental.constrained.fsub.v2f32'
    source = f'''declare <2 x float> {name}(<2 x float>, <2 x float>, metadata, metadata)
define i32 @compute(i32 %bits, i1 %lane) strictfp {{
  %value = bitcast i32 %bits to float
  %input = insertelement <2 x float> poison, float %value, i32 0
  %difference = call <2 x float> {name}(<2 x float> %input, <2 x float> <float 1.0, float 1.0>,
      metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %chosen = extractelement <2 x float> %difference, i1 %lane
  %result = bitcast float %chosen to i32
  ret i32 %result
}}'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0x3f800000, 0) == 0x80000000
        assert machine.invoke(0x3fc00000, 0) == 0x3f000000
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x3f800000, 1)
