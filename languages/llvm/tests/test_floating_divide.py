# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Quotient rounding and special values for LLVM floating division."""

from itertools import product
import json
import random

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, evaluate, font
from build_examples import demo_options
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_integer import FLOATS, float_bits
from test_vectors import native_vector


def divide_ir(width, attributes='', flags=''):
    typ = FLOATS[width][0]
    return f'''define i{width} @compute(i{width} %x, i{width} %y) {attributes} {{
        %a = bitcast i{width} %x to {typ}
        %b = bitcast i{width} %y to {typ}
        %quotient = fdiv {flags}{typ} %a, %b
        %bits = bitcast {typ} %quotient to i{width}
        ret i{width} %bits
    }}'''


@pytest.mark.parametrize('width', [16, 32, 64])
def test_division_against_native_and_rounding_boundaries(width, tmp_path):
    source = divide_ir(width)
    fraction_width, exponent_width = {16: (10, 5), 32: (23, 8), 64: (52, 11)}[width]
    bias = (1 << (exponent_width - 1)) - 1
    sign = 1 << (width - 1)
    infinity = float_bits(float('inf'), width)
    preferred_nan = infinity | (1 << (fraction_width - 1))
    one = float_bits(1.0, width)
    two = float_bits(2.0, width)
    smallest_normal = 1 << fraction_width
    rng = random.Random(982 + width)
    pairs = list(product(payloads(width), repeat=2))
    pairs += [(rng.getrandbits(width), rng.getrandbits(width)) for _ in range(60)]
    for _ in range(80):
        b_exponent = rng.randrange(bias, 2 * bias + 1)
        a_exponent = max(0, b_exponent - bias + 1 + rng.randrange(-fraction_width - 4, 4))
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
        assert machine.invoke(one, float_bits(3.0, width)) == float_bits(1.0 / 3.0, width)
        assert machine.invoke(1, two) == 0
        assert machine.invoke(1, sign | two) == sign
        assert machine.invoke(1, two - 1) == 1
        assert machine.invoke(3, two) == 2
        assert machine.invoke(2 * smallest_normal - 1, two) == smallest_normal
        assert machine.invoke(infinity - 1, one - 1) == infinity
        assert machine.invoke(1, 1) == one
        assert machine.invoke(smallest_normal, 1) == float_bits(2.0**fraction_width, width)


@pytest.mark.parametrize('attributes,scaled,halved,divisor_flushed,both_flushed', [
    ('', 0xb4000000, 0x80400000, 0x4b000000, 0x3f800000),
    ('"denormal-fp-math"="ieee,positive-zero"', 0, 0x80400000, 0x7f800000, 0x7fc00000),
    ('"denormal-fp-math"="ieee,preserve-sign"', 0x80000000, 0x80400000, 0x7f800000, 0x7fc00000),
    ('"denormal-fp-math"="preserve-sign,ieee"', 0xb4000000, 0x80000000, 0x4b000000, 0x3f800000),
    ('"denormal-fp-math"="positive-zero,ieee"', 0xb4000000, 0, 0x4b000000, 0x3f800000),
    ('"denormal-fp-math"="positive-zero" "denormal-fp-math-f32"="ieee"',
     0xb4000000, 0x80400000, 0x4b000000, 0x3f800000),
])
def test_division_applies_input_and_output_denormal_modes(
    attributes, scaled, halved, divisor_flushed, both_flushed
):
    program = compile_ir(divide_ir(32, attributes))
    assert evaluate(program, (0x80000001, 0x00800000)) == ((scaled,), set())
    assert evaluate(program, (0x80800000, 0x40000000)) == ((halved,), set())
    assert evaluate(program, (0x00800000, 1)) == ((divisor_flushed,), set())
    assert evaluate(program, (1, 1)) == ((both_flushed,), set())


@pytest.mark.parametrize('attributes,scaled,halved,divisor_flushed,both_flushed', [
    ('', 0x9400, 0x8200, 0x6400, 0x3c00),
    ('"denormal-fp-math"="ieee,positive-zero"', 0, 0x8200, 0x7c00, 0x7e00),
    ('"denormal-fp-math"="ieee,preserve-sign"', 0x8000, 0x8200, 0x7c00, 0x7e00),
    ('"denormal-fp-math"="preserve-sign,ieee"', 0x9400, 0x8000, 0x6400, 0x3c00),
    ('"denormal-fp-math"="positive-zero,ieee"', 0x9400, 0, 0x6400, 0x3c00),
    ('"denormal-fp-math"="preserve-sign" "denormal-fp-math-f32"="ieee"',
     0x8000, 0x8000, 0x7c00, 0x7e00),
])
def test_half_division_applies_input_and_output_denormal_modes(
    attributes, scaled, halved, divisor_flushed, both_flushed
):
    program = compile_ir(divide_ir(16, attributes))
    assert evaluate(program, (0x8001, 0x0400)) == ((scaled,), set())
    assert evaluate(program, (0x8400, 0x4000)) == ((halved,), set())
    assert evaluate(program, (0x0400, 1)) == ((divisor_flushed,), set())
    assert evaluate(program, (1, 1)) == ((both_flushed,), set())


@pytest.mark.parametrize('width', [16, 32])
def test_vector_division_rounds_and_preserves_sign_per_lane(width, tmp_path):
    typ = FLOATS[width][0]
    ints, floats = f'<2 x i{width}>', f'<2 x {typ}>'
    source = f'''define {ints} @compute({ints} %x, {ints} %y) {{
        %a = bitcast {ints} %x to {floats}
        %b = bitcast {ints} %y to {floats}
        %quotient = fdiv {floats} %a, %b
        %bits = bitcast {floats} %quotient to {ints}
        ret {ints} %bits
    }}'''
    args = (1, float_bits(1.0, width), float_bits(-2.0, width), float_bits(3.0, width))
    with native_vector(tmp_path, source) as native, font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(*args) == native(*args) == (1 << (width - 1), float_bits(1.0 / 3.0, width))


@pytest.mark.parametrize('width', [16, 64])
def test_division_propagates_poison_per_lane(width, tmp_path):
    typ = FLOATS[width][0]
    source = f'''define i{width} @compute(i1 %index) {{
        %quotient = fdiv <2 x {typ}> <{typ} 2.0, {typ} poison>, <{typ} -0.0, {typ} 1.0>
        %value = extractelement <2 x {typ}> %quotient, i1 %index
        %bits = bitcast {typ} %value to i{width}
        ret i{width} %bits
    }}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == float_bits(float('-inf'), width)
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


def test_division_preserves_numeric_origins_and_drops_nan_origins(tmp_path):
    source = '''define i32 @compute(i32 %value, i1 %nan) {
        %p = alloca i32
        store i32 %value, ptr %p
        %address = ptrtoint ptr %p to i64
        %f = uitofp i64 %address to double
        %bits = bitcast double %f to i64
        %zero = and i64 %bits, 0
        %encoded = select i1 %nan, i64 %zero, i64 %bits
        %input = bitcast i64 %encoded to double
        %divisor = select i1 %nan, double 0.0, double 2.0
        %quotient = fdiv double %input, %divisor
        %integer = fptoui double %quotient to i64
        %scaled = shl i64 %integer, 1
        %quotient_bits = bitcast double %quotient to i64
        %cleared = and i64 %quotient_bits, 0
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
    ('strictfp', '', 'strictfp floating division'),
    ('', 'fast ', 'fast-math'),
])
def test_division_rejects_unsupported_environment(attributes, flags, error):
    with pytest.raises(LLVMError, match=error):
        compile_ir(divide_ir(64, attributes, flags), optimize=True)


def test_division_rejects_other_float_formats():
    source = '''define i128 @compute() {
        %quotient = fdiv ppc_fp128 poison, undef
        %bits = bitcast ppc_fp128 %quotient to i128
        ret i128 %bits
    }'''
    with pytest.raises(LLVMError, match='unsupported type ppc_fp128 for floating division'):
        compile_ir(source)


def test_clang_division_bitcode(tmp_path):
    source = HERE / 'examples/clang-floating-divide.bc'
    bundled = HERE / 'fonts/clang_floating_divide.ttf'
    options = demo_options(source.with_suffix('.ll').name)
    with font(tmp_path, source, function='floating_divide', **options) as machine:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest == {**manifest, 'llvm_version': list(llvm.llvm_version_info)}
        assert machine.invoke(0x3f800000, 0x40400000) == 0x3eaaaaab
        assert machine.invoke(1, 0x40000000) == 0
        assert machine.invoke(1, 0x3fffffff) == 1
        assert machine.invoke(0x3f800000, 0x80000000) == 0xff800000
        assert machine.invoke(0, 0) == 0x7fc00000
