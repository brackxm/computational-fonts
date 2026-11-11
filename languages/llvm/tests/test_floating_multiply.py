# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Exact-product rounding and special values for LLVM floating multiplication."""

from itertools import product
import json
import random

import pytest

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, evaluate, font
from build_examples import demo_options
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_integer import FLOATS, float_bits
from test_vectors import native_vector


def multiply_ir(width, attributes='', flags=''):
    typ = FLOATS[width][0]
    return f'''define i{width} @compute(i{width} %x, i{width} %y) {attributes} {{
        %a = bitcast i{width} %x to {typ}
        %b = bitcast i{width} %y to {typ}
        %product = fmul {flags}{typ} %a, %b
        %bits = bitcast {typ} %product to i{width}
        ret i{width} %bits
    }}'''


@pytest.mark.parametrize('width', [32, 64])
def test_multiplication_against_native_and_rounding_boundaries(width, tmp_path):
    source = multiply_ir(width)
    fraction_width, exponent_width = (23, 8) if width == 32 else (52, 11)
    bias = (1 << (exponent_width - 1)) - 1
    sign = 1 << (width - 1)
    infinity = float_bits(float('inf'), width)
    preferred_nan = infinity | (1 << (fraction_width - 1))
    one = float_bits(1.0, width)
    one_and_half = float_bits(1.5, width)
    half = float_bits(0.5, width)
    rng = random.Random(207)
    pairs = list(product(payloads(width), repeat=2))
    pairs += [(rng.getrandbits(width), rng.getrandbits(width)) for _ in range(60)]
    for _ in range(80):
        a_exponent = rng.randrange(1, bias + 1)
        b_exponent = max(0, bias + 1 - a_exponent + rng.randrange(-fraction_width - 4, 4))
        a = (a_exponent << fraction_width) | rng.getrandbits(fraction_width)
        b = (b_exponent << fraction_width) | rng.getrandbits(fraction_width)
        pairs.append((a, b | (sign if rng.randrange(2) else 0)))

    with native_vector(tmp_path, source) as native, font(
        tmp_path, bitcode(source) if width == 64 else source, optimize=width == 64
    ) as machine:
        for a, b in pairs:
            result = native(a, b)
            expected = preferred_nan if (result & (sign - 1)) > infinity else result
            assert machine.invoke(a, b) == expected, (hex(a), hex(b))
        assert machine.invoke(one_and_half, one + 1) == one_and_half + 2
        assert machine.invoke(one_and_half, one + 3) == one_and_half + 4
        assert machine.invoke(1, half) == 0
        assert machine.invoke(sign | 1, half) == sign
        assert machine.invoke(1, half + 1) == 1
        assert machine.invoke(3, half) == 2
        assert machine.invoke(infinity - 1, one + 1) == infinity
        assert machine.invoke(1, float_bits(2.0**bias, width)) == float_bits(2.0**(1 - fraction_width), width)


@pytest.mark.parametrize('attributes,scaled,halved,infinite', [
    ('', 0xb4800000, 0x80400000, 0x7f800000),
    ('"denormal-fp-math"="ieee,positive-zero"', 0, 0x80400000, 0x7fc00000),
    ('"denormal-fp-math"="ieee,preserve-sign"', 0x80000000, 0x80400000, 0x7fc00000),
    ('"denormal-fp-math"="preserve-sign,ieee"', 0xb4800000, 0x80000000, 0x7f800000),
    ('"denormal-fp-math"="positive-zero,ieee"', 0xb4800000, 0, 0x7f800000),
    ('"denormal-fp-math"="positive-zero" "denormal-fp-math-f32"="ieee"',
     0xb4800000, 0x80400000, 0x7f800000),
])
def test_multiplication_applies_input_and_output_denormal_modes(attributes, scaled, halved, infinite):
    program = compile_ir(multiply_ir(32, attributes))
    largest_power = float_bits(2.0**127, 32)
    assert evaluate(program, (0x80000001, largest_power)) == ((scaled,), set())
    assert evaluate(program, (0x80800000, 0x3f000000)) == ((halved,), set())
    assert evaluate(program, (1, 0x7f800000)) == ((infinite,), set())


def test_vector_multiplication_rounds_and_preserves_sign_per_lane(tmp_path):
    source = '''define <2 x i32> @compute(<2 x i32> %x, <2 x i32> %y) {
        %a = bitcast <2 x i32> %x to <2 x float>
        %b = bitcast <2 x i32> %y to <2 x float>
        %product = fmul <2 x float> %a, %b
        %bits = bitcast <2 x float> %product to <2 x i32>
        ret <2 x i32> %bits
    }'''
    args = (0x80000000, 0x3fc00000, float_bits(-2.0, 32), 0x3f800001)
    with native_vector(tmp_path, source) as native, font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(*args) == native(*args) == (0, 0x3fc00002)


def test_multiplication_propagates_poison_per_lane(tmp_path):
    source = '''define i64 @compute(i1 %index) {
        %product = fmul <2 x double> <double 2.0, double poison>, <double 3.0, double 0.0>
        %value = extractelement <2 x double> %product, i1 %index
        %bits = bitcast double %value to i64
        ret i64 %bits
    }'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == float_bits(6.0, 64)
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


def test_multiplication_preserves_numeric_origins_and_drops_nan_origins(tmp_path):
    source = '''define i32 @compute(i32 %value, i1 %nan) {
        %p = alloca i32
        store i32 %value, ptr %p
        %address = ptrtoint ptr %p to i64
        %f = uitofp i64 %address to double
        %bits = bitcast double %f to i64
        %inf = or i64 %bits, 9218868437227405312
        %encoded = select i1 %nan, i64 %inf, i64 %bits
        %input = bitcast i64 %encoded to double
        %factor = select i1 %nan, double 0.0, double 2.0
        %product = fmul double %input, %factor
        %integer = fptoui double %product to i64
        %scaled = lshr i64 %integer, 1
        %product_bits = bitcast double %product to i64
        %cleared = and i64 %product_bits, 0
        %forged = or i64 %cleared, 4294967296
        %result = select i1 %nan, i64 %forged, i64 %scaled
        %q = inttoptr i64 %result to ptr
        %r = load i32, ptr %q
        ret i32 %r
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(42, 0) == 42
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(42, 1)


@pytest.mark.parametrize('attributes,flags,error', [
    ('"denormal-fp-math"="ieee,dynamic"', '', 'dynamic input denormal mode'),
    ('"denormal-fp-math"="dynamic,ieee"', '', 'dynamic output denormal mode'),
    ('strictfp', '', 'strictfp floating multiplication'),
    ('', 'fast ', 'fast-math'),
])
def test_multiplication_rejects_unsupported_environment(attributes, flags, error):
    with pytest.raises(LLVMError, match=error):
        compile_ir(multiply_ir(64, attributes, flags), optimize=True)


def test_multiplication_rejects_other_float_formats():
    source = '''define i16 @compute() {
        %product = fmul half poison, undef
        %bits = bitcast half %product to i16
        ret i16 %bits
    }'''
    with pytest.raises(LLVMError, match='expected binary32 or binary64'):
        compile_ir(source)


def test_clang_multiplication_bitcode(tmp_path):
    source = HERE / 'examples/clang-floating-multiply.bc'
    bundled = HERE / 'fonts/clang_floating_multiply.ttf'
    options = demo_options(source.with_suffix('.ll').name)
    with font(tmp_path, source, function='floating_multiply', **options) as machine:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        assert machine.manifest == json.loads(bundled.with_suffix('.json').read_text())
        assert machine.invoke(0x3fc00000, 0x3f800001) == 0x3fc00002
        assert machine.invoke(1, 0x3f000000) == 0
        assert machine.invoke(1, 0x3f000001) == 1
        assert machine.invoke(0, 0x7f800000) == 0x7fc00000
