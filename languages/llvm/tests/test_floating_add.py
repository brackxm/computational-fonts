# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""IEEE addition and subtraction through the integer register interface."""

from itertools import product
import json
import random

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, font
from build_examples import demo_options
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_integer import FLOATS, float_bits
from test_vectors import native_vector


def add_ir(width, attributes='', flags=''):
    typ = FLOATS[width][0]
    result = f'{{i{width}, i{width}}}'
    return f'''define {result} @compute(i{width} %x, i{width} %y) {attributes} {{
        %a = bitcast i{width} %x to {typ}
        %b = bitcast i{width} %y to {typ}
        %sum = fadd {flags}{typ} %a, %b
        %difference = fsub {flags}{typ} %a, %b
        %s = bitcast {typ} %sum to i{width}
        %d = bitcast {typ} %difference to i{width}
        %r = insertvalue {result} poison, i{width} %s, 0
        %out = insertvalue {result} %r, i{width} %d, 1
        ret {result} %out
    }}'''


@pytest.mark.parametrize('width', [32, 64])
def test_float_add_sub_against_native_and_boundary_values(width, tmp_path):
    source = add_ir(width)
    fraction, max_power = (23, 127) if width == 32 else (52, 1023)
    sign = 1 << (width - 1)
    infinity = float_bits(float('inf'), width)
    preferred_nan = 0x7fc00000 if width == 32 else 0x7ff8000000000000
    one = float_bits(1.0, width)
    half_ulp = float_bits(2.0**(-fraction - 1), width)
    half_below_one = float_bits(2.0**(-fraction - 2), width)
    half_overflow_ulp = float_bits(2.0**(max_power - fraction - 1), width)
    smallest_normal = 1 << fraction
    rng = random.Random(519)
    pairs = list(product(payloads(width), repeat=2))
    pairs += [(rng.getrandbits(width), rng.getrandbits(width)) for _ in range(120)]
    for _ in range(80):
        a = rng.getrandbits(width) & (sign - 1)
        b = (a + rng.randrange(-7, 8)) & (sign - 1)
        pairs.append((a, sign | b))

    with native_vector(tmp_path, source) as native, font(
        tmp_path, bitcode(source) if width == 64 else source, optimize=width == 64
    ) as machine:
        for a, b in pairs:
            expected = tuple(preferred_nan if (r & (sign - 1)) > infinity else r for r in native(a, b))
            assert machine.invoke(a, b) == expected, (hex(a), hex(b))
        assert machine.invoke(one, half_ulp)[0] == one
        assert machine.invoke(one, half_ulp + 1)[0] == one + 1
        assert machine.invoke(one + 1, half_ulp)[0] == one + 2
        assert machine.invoke(one, half_below_one)[1] == one
        assert machine.invoke(one, half_below_one + 1)[1] == one - 1
        assert machine.invoke(one, one - 1)[1] == half_ulp
        assert machine.invoke(smallest_normal, smallest_normal - 1)[1] == 1
        assert machine.invoke(smallest_normal - 1, 1)[0] == smallest_normal
        assert machine.invoke(infinity - 1, half_overflow_ulp - 1)[0] == infinity - 1
        assert machine.invoke(infinity - 1, half_overflow_ulp)[0] == infinity


def half_add_ir(lanes=1, attributes=''):
    bits = 'i16' if lanes == 1 else f'<{lanes} x i16>'
    floating = 'half' if lanes == 1 else f'<{lanes} x half>'
    return f'''define {bits} @compute({bits} %x, {bits} %y) {attributes} {{
        %a = bitcast {bits} %x to {floating}
        %b = bitcast {bits} %y to {floating}
        %sum = fadd {floating} %a, %b
        %result = bitcast {floating} %sum to {bits}
        ret {bits} %result
    }}'''


@pytest.mark.parametrize('lanes,binary', [(1, False), (3, True)])
def test_half_addition_against_native_and_boundary_values(lanes, binary, tmp_path):
    source = half_add_ir(lanes)
    rng = random.Random(519)
    pairs = list(product(payloads(16), repeat=2))
    pairs += [(rng.getrandbits(16), rng.getrandbits(16)) for _ in range(128)]
    boundary = {
        (0x3c00, 0x1000): 0x3c00,
        (0x3c00, 0x1001): 0x3c01,
        (0x3c01, 0x1000): 0x3c02,
        (0x7bff, 0x4bff): 0x7bff,
        (0x7bff, 0x4c00): 0x7c00,
        (0x0400, 0x83ff): 1,
        (0x03ff, 1): 0x0400,
        (0, 0x8000): 0,
        (0x8000, 0x8000): 0x8000,
        (0x3c00, 0xbc00): 0,
        (0x7c00, 0xfc00): 0x7e00,
    }
    pairs += list(boundary)
    pairs += pairs[:(-len(pairs) % lanes)]

    with native_vector(tmp_path, source) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=binary
    ) as machine:
        if binary:
            assert machine.manifest['optimization_skipped']['reason'] == 'floating-bit-operations'
        for start in range(0, len(pairs), lanes):
            left, right = zip(*pairs[start:start+lanes])
            args = (*left, *right)
            native_result = native(*args)
            values = (native_result,) if lanes == 1 else native_result
            expected = tuple(0x7e00 if (value & 0x7fff) > 0x7c00 else value for value in values)
            assert all(expected[i] == boundary[pair] for i, pair in enumerate(zip(left, right))
                       if pair in boundary)
            assert machine.invoke(*args) == (expected[0] if lanes == 1 else expected), args


@pytest.mark.parametrize('attributes,subnormals,cancellation', [
    ('"denormal-fp-math"="ieee" "denormal-fp-math-f32"="positive-zero"', 0x8002, 0x8001),
    ('"denormal-fp-math"="ieee,preserve-sign"', 0x8000, 0x8400),
    ('"denormal-fp-math"="ieee,positive-zero"', 0, 0x8400),
    ('"denormal-fp-math"="preserve-sign,ieee"', 0x8000, 0x8000),
    ('"denormal-fp-math"="positive-zero,ieee"', 0, 0),
])
def test_half_addition_applies_generic_input_and_output_denormal_modes(
    attributes, subnormals, cancellation, tmp_path
):
    with font(tmp_path, half_add_ir(attributes=attributes)) as machine:
        assert machine.invoke(0x8001, 0x8001) == subnormals
        assert machine.invoke(0x8400, 0x03ff) == cancellation
        assert machine.invoke(0x8000, 0x8000) == 0x8000


@pytest.mark.parametrize('width,attributes,subnormals,cancellation', [
    (64, '', 'negative_subnormal', 'negative_subnormal'),
    (64, '"denormal-fp-math"="ieee,positive-zero"', 'positive_zero', 'negative_normal'),
    (64, '"denormal-fp-math"="ieee,preserve-sign"', 'negative_zero', 'negative_normal'),
    (64, '"denormal-fp-math"="preserve-sign,ieee"', 'negative_zero', 'negative_zero'),
    (64, '"denormal-fp-math"="positive-zero,ieee"', 'positive_zero', 'positive_zero'),
    (32, '"denormal-fp-math"="positive-zero" "denormal-fp-math-f32"="ieee"',
     'negative_subnormal', 'negative_subnormal'),
])
def test_addition_applies_input_and_output_denormal_modes(width, attributes, subnormals, cancellation, tmp_path):
    sign = 1 << (width - 1)
    smallest_normal = 1 << (23 if width == 32 else 52)
    expected = {'positive_zero': 0, 'negative_zero': sign, 'negative_normal': sign | smallest_normal}
    with font(tmp_path, add_ir(width, attributes)) as machine:
        assert machine.invoke(sign | 1, sign | 1)[0] == (
            sign | 2 if subnormals == 'negative_subnormal' else expected[subnormals]
        )
        assert machine.invoke(sign | smallest_normal, smallest_normal - 1)[0] == (
            sign | 1 if cancellation == 'negative_subnormal' else expected[cancellation]
        )
        assert machine.invoke(sign, sign) == (sign, 0)


def test_vector_subtraction_keeps_cancellation_and_signed_zero_lane_local(tmp_path):
    source = '''define <3 x i32> @compute(<3 x i32> %x, <3 x i32> %y) {
        %a = bitcast <3 x i32> %x to <3 x float>
        %b = bitcast <3 x i32> %y to <3 x float>
        %r = fsub <3 x float> %a, %b
        %bits = bitcast <3 x float> %r to <3 x i32>
        ret <3 x i32> %bits
    }'''
    args = (0x00800000, 0x3f800000, 0x80000000, 0x007fffff, 0x3f7fffff, 0)
    expected = (1, 0x33800000, 0x80000000)
    with native_vector(tmp_path, source) as native, font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(*args) == native(*args) == expected


@pytest.mark.parametrize('width', [16, 64])
def test_addition_poison_propagates_per_lane(width, tmp_path):
    typ = FLOATS[width][0]
    source = f'''define i{width} @compute(i1 %index) {{
        %sum = fadd <2 x {typ}> <{typ} 1.0, {typ} poison>, <{typ} 2.0, {typ} 0.0>
        %value = extractelement <2 x {typ}> %sum, i1 %index
        %bits = bitcast {typ} %value to i{width}
        ret i{width} %bits
    }}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == float_bits(3.0, width)
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


def test_addition_preserves_numeric_origins_and_drops_nan_origins(tmp_path):
    source = '''define i32 @compute(i32 %value, i1 %nan) {
        %p = alloca i32
        store i32 %value, ptr %p
        %address = ptrtoint ptr %p to i64
        %f = uitofp i64 %address to double
        %bits = bitcast double %f to i64
        %inf = or i64 %bits, 9218868437227405312
        %encoded = select i1 %nan, i64 %inf, i64 %bits
        %input = bitcast i64 %encoded to double
        %delta = select i1 %nan, double 0xFFF0000000000000, double 0.5
        %sum = fadd double %input, %delta
        %integer = fptoui double %sum to i64
        %sum_bits = bitcast double %sum to i64
        %cleared = and i64 %sum_bits, 0
        %forged = or i64 %cleared, 4294967296
        %result = select i1 %nan, i64 %forged, i64 %integer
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
    ('strictfp', '', 'strictfp floating addition and subtraction'),
    ('', 'fast ', 'fast-math'),
])
def test_addition_rejects_unsupported_environment(attributes, flags, error):
    with pytest.raises(LLVMError, match=error):
        compile_ir(add_ir(64, attributes, flags), optimize=True)


def test_addition_rejects_other_float_formats():
    source = '''define i128 @compute() {
        %sum = fadd ppc_fp128 poison, undef
        %bits = bitcast ppc_fp128 %sum to i128
        ret i128 %bits
    }'''
    with pytest.raises(LLVMError, match='unsupported type ppc_fp128'):
        compile_ir(source)


def test_clang_float_add_sub_bitcode(tmp_path):
    source = HERE / 'examples/clang-floating-add.bc'
    bundled = HERE / 'fonts/clang_floating_addsub.ttf'
    options = demo_options(source.with_suffix('.ll').name)
    with font(tmp_path, source, function='floating_addsub', **options) as machine:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest == {**manifest, 'llvm_version': list(llvm.llvm_version_info)}
        assert machine.invoke(0x3f800000, 0x33800000, 0) == 0x3f800000
        assert machine.invoke(0x3f800000, 0x33800001, 0) == 0x3f800001
        assert machine.invoke(0x00800000, 0x007fffff, 1) == 1
        assert machine.invoke(0x7f800000, 0xff800000, 0) == 0x7fc00000
        assert machine.invoke(0x80000000, 0, 1) == 0x80000000
