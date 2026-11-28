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
from test_llvm import LLVMError, WasmTrap, compile_ir, evaluate, font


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
@pytest.mark.parametrize('width', [16, 32, 64])
@pytest.mark.parametrize('rounding', MODES)
@pytest.mark.parametrize('vector', [False, True])
def test_directed_fma_rounds_once(operation, width, rounding, vector, tmp_path):
    source, name = constrained_ir(operation, width, vector, rounding=rounding)
    source = bitcode(source) if vector else source
    inputs = list(cases(width))
    lanes = 2 if vector else 1
    examples = []
    for index in range(0, len(inputs), lanes):
        group = inputs[index:index + lanes]
        args = tuple(value for operands in zip(*group) for value in operands)
        expected = tuple(reference(*lane, width, rounding) for lane in group)
        examples.append((args, expected))

    if width == 16:
        with font(tmp_path, source, optimize=True) as machine:
            assert machine.manifest['floating_bit_intrinsics'] == [name]
            for args, expected in examples:
                assert machine.invoke(*args) == (expected if vector else expected[0]), args
        return

    program = compile_ir(source, optimize=True)
    assert program.metadata['floating_bit_intrinsics'] == [name]
    for args, expected in examples:
        assert evaluate(program, args) == (expected, set()), args


@pytest.mark.parametrize('width', [16, 32])
@pytest.mark.parametrize('mode,negative,subnormal', [
    ('ieee', True, True),
    ('preserve-sign,ieee', True, False),
    ('positive-zero,ieee', False, False),
    ('ieee,preserve-sign', True, False),
    ('ieee,positive-zero', False, False),
])
def test_directed_fma_applies_denormal_modes(width, mode, negative, subnormal):
    sign = 1 << (width - 1)
    attributes = f'"denormal-fp-math-f32"="{mode}"'
    if width == 16:
        attributes = f'"denormal-fp-math"="{mode}" "denormal-fp-math-f32"="dynamic"'
    source, _ = constrained_ir('fma', width, rounding='downward', attributes=attributes)
    expected = (sign if negative else 0) | subnormal
    assert evaluate(compile_ir(source), (sign | 1, float_bits(0.5, width), 0)) == ((expected,), set())


@pytest.mark.parametrize('width', [16, 32])
def test_directed_fma_in_harfbuzz_and_lane_poison(width, tmp_path):
    typ = FLOATS[width][0]
    vector = f'<2 x {typ}>'
    name = f'@llvm.experimental.constrained.fmuladd.v2f{width}'
    source = f"""
    declare {vector} {name}({vector}, {vector}, {vector}, metadata, metadata)
    define i{width} @compute(i{width} %bits, i1 %index) strictfp {{
        %data = bitcast i{width} %bits to {typ}
        %left = insertelement {vector} poison, {typ} %data, i32 0
        %result = call {vector} {name}(
            {vector} %left, {vector} <{typ} 1.0, {typ} 1.0>, {vector} <{typ} -1.0, {typ} -1.0>,
            metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
        %lane = extractelement {vector} %result, i1 %index
        %raw = bitcast {typ} %lane to i{width}
        ret i{width} %raw
    }}"""
    one = float_bits(1.0, width)
    fraction, _ = FRACTION_AND_BIAS[width]
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(one, 0) == 1 << (width - 1)
        assert machine.invoke(one + 1, 0) == float_bits(2.0**(-fraction), width)
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(one, 1)


@pytest.mark.parametrize('operation', ['fma', 'fmuladd'])
@pytest.mark.parametrize('options,error', [
    ({'rounding': 'dynamic'}, 'requires a static IEEE rounding mode'),
    ({'exceptions': 'maytrap'}, 'requires fpexcept.ignore'),
    ({'exceptions': 'strict'}, 'requires fpexcept.ignore'),
])
def test_directed_half_fma_rejects_unsupported_modes(operation, options, error):
    source, _ = constrained_ir(operation, 16, **options)
    with pytest.raises(LLVMError, match=error):
        compile_ir(source, optimize=True)
