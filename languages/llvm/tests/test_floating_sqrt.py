# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Square-root rounding, special cases and denormal input handling."""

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


def sqrt_ir(width, attributes='', call_flags='', call_attributes=''):
    typ = FLOATS[width][0]
    return f'''declare {typ} @llvm.sqrt.f{width}({typ})
    define i{width} @compute(i{width} %bits) {attributes} {{
        %value = bitcast i{width} %bits to {typ}
        %root = call {call_flags}{typ} @llvm.sqrt.f{width}({typ} %value) {call_attributes}
        %result = bitcast {typ} %root to i{width}
        ret i{width} %result
    }}'''


@pytest.mark.parametrize('width', [16, 32, 64])
@pytest.mark.parametrize('binary,optimize', [(False, False), (True, True)])
def test_square_root_matches_native(width, binary, optimize, tmp_path):
    source = sqrt_ir(width)
    sign = 1 << (width - 1)
    infinity = float_bits(float('inf'), width)
    preferred_nan = float_bits(float('nan'), width)
    random_bits = random.Random(701 + width)
    inputs = set(payloads(width))
    inputs.update(random_bits.getrandbits(width - 1) for _ in range(64))
    for value in (0.25, 0.5, 1.0, 2.0, 4.0, 9.0, 16.0):
        bits = float_bits(value, width)
        inputs.update(range(bits - 3, bits + 4))
    with native_vector(tmp_path, source, link_flags=('-lm',)) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=optimize
    ) as machine:
        for bits in sorted(inputs):
            result = native(bits)
            expected = preferred_nan if (result & (sign - 1)) > infinity else result
            assert machine.invoke(bits) == expected, hex(bits)


@pytest.mark.parametrize('width', [16, 32, 64])
@pytest.mark.parametrize('attributes,flush', [
    ('"denormal-fp-math"="dynamic,ieee"', 'ieee'),
    ('"denormal-fp-math"="ieee,preserve-sign"', 'preserve-sign'),
    ('"denormal-fp-math"="ieee,positive-zero"', 'positive-zero'),
    ('"denormal-fp-math"="preserve-sign" "denormal-fp-math-f32"="ieee"', 'override'),
])
def test_square_root_input_denormal_modes(width, attributes, flush):
    program = compile_ir(sqrt_ir(width, attributes))
    sign = 1 << (width - 1)
    if flush == 'override':
        flush = 'ieee' if width == 32 else 'preserve-sign'
    if flush == 'ieee':
        # Use subnormal inputs whose roots are exactly representable.
        sample, exponent = {16: (1, -12), 32: (2, -74), 64: (1, -537)}[width]
        root = 2.0**exponent
        positive, negative = float_bits(root, width), float_bits(float('nan'), width)
    else:
        sample, positive, negative = 1, 0, sign if flush == 'preserve-sign' else 0
    assert evaluate(program, (sample,)) == ((positive,), set())
    assert evaluate(program, (sign | sample,)) == ((negative,), set())
    assert evaluate(program, (sign,)) == ((sign,), set())


@pytest.mark.parametrize('width', [16, 32, 64])
def test_vector_square_root_preserves_each_lane(width, tmp_path):
    typ = FLOATS[width][0]
    source = f'''declare <2 x {typ}> @llvm.sqrt.v2f{width}(<2 x {typ}>)
    define <2 x i{width}> @compute(<2 x i{width}> %bits) {{
        %input = bitcast <2 x i{width}> %bits to <2 x {typ}>
        %root = call <2 x {typ}> @llvm.sqrt.v2f{width}(<2 x {typ}> %input)
        %result = bitcast <2 x {typ}> %root to <2 x i{width}>
        ret <2 x i{width}> %result
    }}'''
    args = (float_bits(2.0, width), 1 << (width - 1))
    with native_vector(tmp_path, source, link_flags=('-lm',)) as native, font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(*args) == native(*args)
        assert machine.invoke(*reversed(args)) == tuple(reversed(native(*args)))


@pytest.mark.parametrize('width', [16, 64])
def test_vector_square_root_propagates_poison_per_lane(width, tmp_path):
    typ = FLOATS[width][0]
    source = f'''declare <2 x {typ}> @llvm.sqrt.v2f{width}(<2 x {typ}>)
    define i{width} @compute(i{width} %bits, i1 %lane) {{
        %value = bitcast i{width} %bits to {typ}
        %input = insertelement <2 x {typ}> poison, {typ} %value, i32 0
        %root = call <2 x {typ}> @llvm.sqrt.v2f{width}(<2 x {typ}> %input)
        %selected = extractelement <2 x {typ}> %root, i1 %lane
        %result = bitcast {typ} %selected to i{width}
        ret i{width} %result
    }}'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(float_bits(9.0, width), 0) == float_bits(3.0, width)
        assert machine.invoke(1 << (width - 1), 0) == 1 << (width - 1)
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(float_bits(9.0, width), 1)


def test_square_root_preserves_numeric_origins_and_drops_nan_origins(tmp_path):
    source = '''declare double @llvm.sqrt.f64(double)
    define i32 @compute(i32 %value, i1 %negative) {
        %p = alloca i32
        store i32 %value, ptr %p
        %address = ptrtoint ptr %p to i64
        %positive = uitofp i64 %address to double
        %negated = fneg double %positive
        %input = select i1 %negative, double %negated, double %positive
        %root = call double @llvm.sqrt.f64(double %input)
        %integer = fptoui double %root to i64
        %scaled = shl i64 %integer, 16
        %nan_bits = bitcast double %root to i64
        %cleared = and i64 %nan_bits, 0
        %forged = or i64 %cleared, 4294967296
        %result = select i1 %negative, i64 %forged, i64 %scaled
        %q = inttoptr i64 %result to ptr
        %r = load i32, ptr %q
        ret i32 %r
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(42, 0) == 42
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(42, 1)


@pytest.mark.parametrize('width', [16, 64])
@pytest.mark.parametrize('attributes,call_flags,call_attributes,error', [
    ('"denormal-fp-math"="ieee,dynamic"', '', '', 'dynamic input denormal mode'),
    ('strictfp', '', '', 'strictfp floating square root'),
    ('', '', 'strictfp', 'strictfp floating square root'),
    ('', 'nnan ', '', 'fast-math'),
])
def test_square_root_rejects_unsupported_modes(width, attributes, call_flags, call_attributes, error):
    with pytest.raises(LLVMError, match=error):
        compile_ir(sqrt_ir(width, attributes, call_flags, call_attributes), optimize=True)


def test_clang_square_root_bitcode_reproduces_font(tmp_path):
    source = HERE / 'examples/clang-floating-sqrt.bc'
    bundled = HERE / 'fonts/clang_floating_sqrt.ttf'
    options = demo_options(source.with_suffix('.ll').name)
    with font(tmp_path, source, function='floating_sqrt', **options) as machine:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest == {**manifest, 'llvm_version': list(llvm.llvm_version_info)}
        assert machine.invoke(0x40000000) == 0x3fb504f3
        assert machine.invoke(0xbf800000) == 0x7fc00000
        assert machine.invoke(0x80000000) == 0x80000000
