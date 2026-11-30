# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Exact binary16 and binary32 remainder through LLVM and the GSUB font backend."""

from itertools import product
import json
import random

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, LLVMError, Limits, ResourceLimit, WasmTrap, compile_ir, evaluate, font
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_integer import FLOATS
from test_vectors import native_vector


def remainder_ir(attributes='', flags='', *, width=32):
    typ = FLOATS[width][0]
    return f'''define i{width} @compute(i{width} %x, i{width} %y) {attributes} {{
        %a = bitcast i{width} %x to {typ}
        %b = bitcast i{width} %y to {typ}
        %r = frem {flags}{typ} %a, %b
        %bits = bitcast {typ} %r to i{width}
        ret i{width} %bits
    }}'''


def preferred_nan(value):
    return 0x7fc00000 if (value & 0x7fffffff) > 0x7f800000 else value


@pytest.mark.parametrize('binary', [False, True])
def test_remainder_matches_native_across_exponents_and_ieee_classes(binary, tmp_path):
    source = remainder_ir()
    program = compile_ir(bitcode(source) if binary else source, optimize=binary)
    rng = random.Random(490)
    pairs = list(product(payloads(32), repeat=2))
    # Full-width and near-maximum gaps, with both normal and subnormal divisors.
    pairs += [(0x7f7fffff, 0x00800001), (0x7f7fffff, 0x007ffffd)]
    pairs += [(0x7f000000 | rng.getrandbits(23), rng.getrandbits(24)) for _ in range(32)]
    pairs += [(rng.getrandbits(32), rng.getrandbits(32)) for _ in range(32)]
    with native_vector(tmp_path, source, link_flags=('-lm',)) as native:
        for a, b in pairs:
            assert evaluate(program, (a, b)) == ((preferred_nan(native(a, b)),), set()), (hex(a), hex(b))


@pytest.mark.parametrize('binary', [False, True])
def test_half_remainder_matches_native_across_exponents_and_ieee_classes(binary, tmp_path):
    source = remainder_ir(width=16)
    rng = random.Random(516)
    pairs = list(product(payloads(16), repeat=2))
    pairs += [(0x7bff, divisor) for divisor in range(1, 16)]
    pairs += [(rng.getrandbits(16), rng.getrandbits(16)) for _ in range(64)]
    with font(tmp_path, bitcode(source) if binary else source, optimize=binary) as machine, native_vector(
        tmp_path, source, link_flags=('-lm',)
    ) as native:
        for a, b in pairs:
            actual = native(a, b)
            expected = 0x7e00 if (actual & 0x7fff) > 0x7c00 else actual
            assert machine.invoke(a, b) == expected, (hex(a), hex(b))
        assert machine.invoke(0x8400, 3) == 0x8001
        assert machine.invoke(0xfbff, 1) == 0x8000


@pytest.mark.parametrize('attributes,subnormal_remainder,small_input', [
    ('', 0x80000002, 0x80000001),
    ('"denormal-fp-math"="preserve-sign,ieee"', 0x80000000, 0x80000000),
    ('"denormal-fp-math"="positive-zero,ieee"', 0, 0),
    ('"denormal-fp-math"="ieee,preserve-sign"', 0x7fc00000, 0x80000000),
    ('"denormal-fp-math"="ieee,positive-zero"', 0x7fc00000, 0),
    ('"denormal-fp-math"="positive-zero" "denormal-fp-math-f32"="ieee"', 0x80000002, 0x80000001),
])
def test_remainder_applies_denormal_modes(attributes, subnormal_remainder, small_input):
    program = compile_ir(remainder_ir(attributes))
    assert evaluate(program, (0x80800000, 3)) == ((subnormal_remainder,), set())
    assert evaluate(program, (0x80000001, 0x3f800000)) == ((small_input,), set())
    assert evaluate(program, (0x80000000, 0x3f800000)) == ((0x80000000,), set())


@pytest.mark.parametrize('attributes,subnormal_remainder,small_input', [
    ('', 0x8001, 0x8001),
    ('"denormal-fp-math"="preserve-sign,ieee"', 0x8000, 0x8000),
    ('"denormal-fp-math"="positive-zero,ieee"', 0, 0),
    ('"denormal-fp-math"="ieee,preserve-sign"', 0x7e00, 0x8000),
    ('"denormal-fp-math"="ieee,positive-zero"', 0x7e00, 0),
    ('"denormal-fp-math"="preserve-sign" "denormal-fp-math-f32"="ieee"', 0x7e00, 0x8000),
])
def test_half_remainder_applies_denormal_modes(attributes, subnormal_remainder, small_input):
    program = compile_ir(remainder_ir(attributes, width=16))
    assert evaluate(program, (0x8400, 3)) == ((subnormal_remainder,), set())
    assert evaluate(program, (0x8001, 0x3c00)) == ((small_input,), set())
    assert evaluate(program, (0x8000, 0x3c00)) == ((0x8000,), set())


def test_half_vector_remainder_has_independent_lanes(tmp_path):
    source = '''define <3 x i16> @compute(<3 x i16> %x, <3 x i16> %y) {
        %a = bitcast <3 x i16> %x to <3 x half>
        %b = bitcast <3 x i16> %y to <3 x half>
        %r = frem <3 x half> %a, %b
        %bits = bitcast <3 x half> %r to <3 x i16>
        ret <3 x i16> %bits
    }'''
    args = (0x8400, 0xfbff, 0xc700, 3, 1, 0xc000)
    with font(tmp_path, bitcode(source)) as machine, native_vector(
        tmp_path, source, link_flags=('-lm',)
    ) as native:
        assert machine.invoke(*args) == native(*args) == (0x8001, 0x8000, 0xbc00)


def test_half_vector_remainder_propagates_poison_per_lane(tmp_path):
    source = '''define i16 @compute(i1 %index) {
        %r = frem <2 x half> <half -4.0, half 0.0>, <half 2.0, half poison>
        %lane = extractelement <2 x half> %r, i1 %index
        %bits = bitcast half %lane to i16
        ret i16 %bits
    }'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == 0x8000
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


@pytest.mark.parametrize('operands', ['poison, 1.0', '0.0, poison'])
def test_remainder_propagates_poison_even_for_zero_dividend(operands, tmp_path):
    source = f'''define i32 @compute(i1 %run) {{
        %result = frem float {operands}
        %bits = bitcast float %result to i32
        %selected = select i1 %run, i32 %bits, i32 42
        ret i32 %selected
    }}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == 42
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


@pytest.mark.parametrize('attributes,flags,message', [
    ('"denormal-fp-math"="ieee,dynamic"', '', 'dynamic input denormal mode'),
    ('"denormal-fp-math"="dynamic,ieee"', '', 'dynamic output denormal mode'),
    ('strictfp', '', 'strictfp floating remainder'),
    ('', 'nnan arcp ', 'fast-math'),
])
def test_remainder_rejects_unsupported_modes(attributes, flags, message):
    with pytest.raises(LLVMError, match=message):
        compile_ir(remainder_ir(attributes, flags), optimize=True)


def test_dynamic_vector_remainder_has_independent_lanes_and_respects_the_gate_limit(tmp_path):
    source = '''define <2 x i32> @compute(<2 x i32> %x, <2 x i32> %y) {
        %a = bitcast <2 x i32> %x to <2 x float>
        %b = bitcast <2 x i32> %y to <2 x float>
        %r = frem <2 x float> %a, %b
        %bits = bitcast <2 x float> %r to <2 x i32>
        ret <2 x i32> %bits
    }'''
    with pytest.raises(ResourceLimit, match='max_gates=24000'):
        compile_ir(source)
    program = compile_ir(bitcode(source), limits=Limits(max_gates=32000))
    pairs = [(0x40e00000, 0x40000000), (0xc0800000, 0x40000000),
             (0x7f7fffff, 0x00800001), (0x80000007, 3), (0x7f800000, 0x3f800000)]
    with native_vector(tmp_path, remainder_ir(), link_flags=('-lm',)) as native:
        for (a0, b0), (a1, b1) in zip(pairs, reversed(pairs)):
            expected = preferred_nan(native(a0, b0)), preferred_nan(native(a1, b1))
            assert evaluate(program, (a0, a1, b0, b1)) == (expected, set())


def test_clang_remainder_bitcode_builds_and_runs_at_default_limits(tmp_path):
    source = HERE / 'examples/clang-floating-remainder.bc'
    bundled = HERE / 'fonts/clang_floating_remainder.ttf'
    cases = [
        (0x40e00000, 0x40000000),
        (0xc0e00000, 0xc0000000),
        (0xc0800000, 0x40000000),
        (0x7f7fffff, 0x00800001),
        (0x00800000, 0x007fffff),
        (0xc0500000, 0x7f800000),
        (0x3f800000, 0x80000000),
        (0x7f800000, 0x3f800000),
        (0x3f800000, 0x7f800001),
    ]
    with font(tmp_path, source, function='floating_remainder') as machine, native_vector(
        tmp_path, remainder_ir(), link_flags=('-lm',)
    ) as native:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest == {**manifest, 'llvm_version': list(llvm.llvm_version_info)}
        for a, b in cases:
            assert machine.invoke(a, b) == preferred_nan(native(a, b)), (hex(a), hex(b))
