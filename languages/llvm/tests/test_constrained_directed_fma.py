# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Compare directed fused multiply-add to single rounding of an exact result."""

from fractions import Fraction
from itertools import product
import random
import struct

import pytest

from test_bits_hints import bitcode
from test_constrained_directed_arithmetic import FRACTION_AND_BIAS, MODES
from test_constrained_math import constrained_ir
from test_floating_integer import FLOATS, float_bits
from test_llvm import WasmTrap, compile_ir, evaluate, font


def reference(left, right, addend, width, rounding):
    fraction, bias = FRACTION_AND_BIAS[width]
    sign_bit = 1 << (width - 1)
    infinity = (2 * bias + 1) << fraction
    nan = infinity | (1 << (fraction - 1))
    a, b, z = (bits & (sign_bit - 1) for bits in (left, right, addend))
    product_sign = (left ^ right) & sign_bit
    addend_sign = addend & sign_bit
    if max(a, b, z) > infinity:
        return nan
    if a == infinity or b == infinity:
        if not a or not b or (z == infinity and product_sign != addend_sign):
            return nan
        return product_sign | infinity
    if z == infinity:
        return addend

    def rational(bits):
        return Fraction(struct.unpack(FLOATS[width][1], bits.to_bytes(width // 8, 'big'))[0])

    exact = rational(left) * rational(right) + rational(addend)
    if exact == 0:
        if product_sign == addend_sign:
            return product_sign
        return sign_bit if rounding == 'downward' else 0

    sign = sign_bit if exact < 0 else 0
    magnitude = abs(exact)
    exponent = magnitude.numerator.bit_length() - magnitude.denominator.bit_length()
    if magnitude < Fraction(2)**exponent:
        exponent -= 1
    exponent = max(exponent, 1 - bias)
    units = magnitude / Fraction(2)**(exponent - fraction)
    significand, rest = divmod(units.numerator, units.denominator)
    nearest = rounding in ('tonearest', 'tonearestaway')
    away = rounding == ('downward' if sign else 'upward')
    if nearest:
        comparison = 2 * rest - units.denominator
        if comparison > 0 or (comparison == 0 and (rounding == 'tonearestaway' or significand & 1)):
            significand += 1
    elif away and rest:
        significand += 1

    if exponent > bias or (exponent == bias and significand >= 2 << fraction):
        return sign | (infinity if nearest or away else infinity - 1)
    if exponent == 1 - bias and significand < 1 << fraction:
        return sign | significand
    return sign | (((exponent + bias) << fraction) + significand - (1 << fraction))


def cases(width):
    fraction, bias = FRACTION_AND_BIAS[width]
    sign = 1 << (width - 1)
    infinity = float_bits(float('inf'), width)
    one = float_bits(1.0, width)
    half = float_bits(0.5, width)
    two = float_bits(2.0, width)
    largest = infinity - 1
    smallest_normal = 1 << fraction
    half_ulp = float_bits(2.0**(-fraction - 1), width)
    overflow_half_ulp = float_bits(2.0**(bias - fraction - 1), width)
    positive = [
        (0, one, 0), (one, one, one), (one, one, half_ulp),
        (one + 1, one, half_ulp), (one + 1, one - 2, one),
        (one + 1, float_bits(1.5, width), 1), (one, one, 1),
        (largest, two, largest), (largest, two, 1), (largest, one, overflow_half_ulp),
        (largest, one, overflow_half_ulp - 1), (1, half, 0), (1, half, 1), (1, half + 1, 0),
        (smallest_normal, one, 1), (smallest_normal, smallest_normal, one),
        (infinity, 0, one), (infinity, one, infinity), (one, one, infinity),
        (infinity | 1, one, one), (one, one, infinity | (1 << (fraction - 1))),
    ]
    for args in positive:
        for signs in product((0, sign), repeat=3):
            yield tuple(bits | sign for bits, sign in zip(args, signs))
    rng = random.Random(width + 711)
    for _ in range(24):
        yield tuple(rng.getrandbits(width) for _ in range(3))
        left, right, addend = (rng.getrandbits(fraction) for _ in range(3))
        yield (one | left, one | right, sign | two | addend)


@pytest.mark.parametrize('operation', ['fma', 'fmuladd'])
@pytest.mark.parametrize('width', [32, 64])
@pytest.mark.parametrize('rounding', MODES)
@pytest.mark.parametrize('vector', [False, True])
def test_directed_fma_rounds_once(operation, width, rounding, vector):
    source, name = constrained_ir(operation, width, vector, rounding=rounding)
    program = compile_ir(bitcode(source) if vector else source, optimize=True)
    assert program.metadata['floating_bit_intrinsics'] == [name]
    inputs = list(cases(width))
    lanes = 2 if vector else 1
    for index in range(0, len(inputs), lanes):
        group = inputs[index:index + lanes]
        args = tuple(value for operands in zip(*group) for value in operands)
        expected = tuple(reference(*lane, width, rounding) for lane in group)
        assert evaluate(program, args) == (expected, set()), (operation, width, rounding, group)


@pytest.mark.parametrize('mode,expected', [
    ('ieee', 0x80000001),
    ('preserve-sign,ieee', 0x80000000),
    ('positive-zero,ieee', 0),
    ('ieee,preserve-sign', 0x80000000),
    ('ieee,positive-zero', 0),
])
def test_directed_fma_applies_denormal_modes(mode, expected):
    source, _ = constrained_ir('fma', 32, rounding='downward',
                               attributes=f'"denormal-fp-math-f32"="{mode}"')
    assert evaluate(compile_ir(source), (0x80000001, 0x3f000000, 0)) == ((expected,), set())


def test_directed_fma_in_harfbuzz_and_lane_poison(tmp_path):
    source = """
    declare <2 x float> @llvm.experimental.constrained.fmuladd.v2f32(
        <2 x float>, <2 x float>, <2 x float>, metadata, metadata)
    define i32 @compute(i32 %bits, i1 %index) strictfp {
        %data = bitcast i32 %bits to float
        %left = insertelement <2 x float> poison, float %data, i32 0
        %result = call <2 x float> @llvm.experimental.constrained.fmuladd.v2f32(
            <2 x float> %left, <2 x float> <float 1.0, float 1.0>, <2 x float> <float -1.0, float -1.0>,
            metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
        %lane = extractelement <2 x float> %result, i1 %index
        %raw = bitcast float %lane to i32
        ret i32 %raw
    }"""
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0x3f800000, 0) == 0x80000000
        assert machine.invoke(0x3f800001, 0) == 0x34000000
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x3f800000, 1)
