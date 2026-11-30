# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Binary decomposition with exact signed fractions and integer exponents."""

import json
import math
import random
import shutil
import struct
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, evaluate, font
from build_examples import demo_options
from test_bits_hints import bitcode
from test_floating_bits import IEEE_FIELDS, payloads
from test_floating_integer import FLOATS, float_bits
from test_vectors import native_vector


I32_MASK = (1 << 32) - 1


def frexp_ir(width, *, lanes=0, attributes='', call='', exponent_width=32, roundtrip=False):
    floating, integer, exponent = FLOATS[width][0], f'i{width}', f'i{exponent_width}'
    shape = f'v{lanes}' if lanes else ''
    suffix = f'{shape}f{width}.{shape}i{exponent_width}'
    if lanes:
        floating, integer, exponent = (f'<{lanes} x {typ}>' for typ in (floating, integer, exponent))
    pair = f'{{ {floating}, {exponent} }}'
    output = integer if roundtrip else f'{{ {integer}, {exponent} }}'
    declaration = f'declare {floating} @llvm.ldexp.{suffix}({floating}, {exponent})' if roundtrip else ''
    tail = f'''%restored = call {floating} @llvm.ldexp.{suffix}({floating} %fraction, {exponent} %power)
        %result = bitcast {floating} %restored to {integer}''' if roundtrip else f'''
        %fraction_bits = bitcast {floating} %fraction to {integer}
        %first = insertvalue {output} poison, {integer} %fraction_bits, 0
        %result = insertvalue {output} %first, {exponent} %power, 1'''
    return f'''declare {pair} @llvm.frexp.{suffix}({floating})
    {declaration}
    define {output} @compute({integer} %bits) {attributes} {{
        %value = bitcast {integer} %bits to {floating}
        %split = call {pair} @llvm.frexp.{suffix}({floating} %value) {call}
        %fraction = extractvalue {pair} %split, 0
        %power = extractvalue {pair} %split, 1
        {tail}
        ret {output} %result
    }}'''


def reference(bits, width):
    infinity = float_bits(float('inf'), width)
    if (bits & ((1 << (width - 1)) - 1)) > infinity:
        quiet_bit = IEEE_FIELDS[width][0] - 1
        return bits | (1 << quiet_bit), 0
    fraction, exponent = math.frexp(struct.unpack(FLOATS[width][1], bits.to_bytes(width // 8, 'big'))[0])
    return float_bits(fraction, width), exponent & I32_MASK


@pytest.mark.parametrize('width', [16, 32, 64])
@pytest.mark.parametrize('binary', [False, True])
def test_frexp_matches_native_ieee_values(width, binary, tmp_path):
    source = frexp_ir(width)
    infinity = float_bits(float('inf'), width)
    sign = 1 << (width - 1)
    rng = random.Random(478 + width)
    values = payloads(width) + [rng.getrandbits(width) for _ in range(64)]
    with native_vector(tmp_path, source, link_flags=('-lm',)) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=binary
    ) as machine:
        for bits in values:
            expected = reference(bits, width)
            assert machine.invoke(bits) == expected, hex(bits)
            magnitude = bits & (sign - 1)
            if magnitude < infinity:
                assert native(bits) == expected, hex(bits)
            elif magnitude == infinity:
                assert native(bits)[0] == bits, hex(bits)
            else:
                # Only the NaN class is specified for the native fraction.
                assert (native(bits)[0] & (sign - 1)) > infinity, hex(bits)


@pytest.mark.parametrize('width,lanes', [(16, 0), (32, 0), (64, 0), (16, 3), (32, 3), (64, 2)])
def test_frexp_ldexp_roundtrip_for_finite_payloads(width, lanes, tmp_path):
    source = frexp_ir(width, lanes=lanes, roundtrip=True)
    sign = 1 << (width - 1)
    infinity = float_bits(float('inf'), width)
    values = [bits for bits in payloads(width) if (bits & (sign - 1)) < infinity]
    values += [float_bits(value, width) for value in (-7.5, -0.125, 0.25, 1.0, 2.0, 3.5)]
    with font(tmp_path, bitcode(source)) as machine:
        if not lanes:
            for bits in values:
                assert machine.invoke(bits) == bits
        else:
            for index in range(len(values)):
                args = tuple(values[(index + lane) % len(values)] for lane in range(lanes))
                assert machine.invoke(*args) == args


@pytest.mark.parametrize('width', [16, 32, 64])
def test_fixed_vector_frexp_returns_matching_vectors(width, tmp_path):
    sign = 1 << (width - 1)
    args = (1, float_bits(-3.75, width), sign)
    pairs = [reference(bits, width) for bits in args]
    expected = tuple(fraction for fraction, _ in pairs) + tuple(exponent for _, exponent in pairs)
    with font(tmp_path, frexp_ir(width, lanes=3)) as machine:
        assert machine.invoke(*args) == expected


@pytest.mark.parametrize('width,exponent_width', [(16, 1), (64, 8), (64, 16), (32, 64), (16, 128)])
def test_frexp_encodes_the_exponent_in_the_overloaded_result_type(width, exponent_width):
    program = compile_ir(bitcode(frexp_ir(width, exponent_width=exponent_width)), optimize=True)
    mask = (1 << exponent_width) - 1
    for bits in (0, 1, float_bits(-7.0, width), float_bits(-0.0, width),
                 float_bits(float('inf'), width) - 1, float_bits(float('inf'), width)):
        fraction, encoded = reference(bits, width)
        exponent = (encoded if encoded < 1 << 31 else encoded - (1 << 32)) & mask
        parts = (exponent,) if exponent_width <= 64 else (exponent & ((1 << 64) - 1), exponent >> 64)
        assert evaluate(program, (bits,)) == ((fraction, *parts), set())


def test_frexp_ldexp_roundtrip_with_narrow_vector_exponents(tmp_path):
    source = frexp_ir(64, lanes=2, exponent_width=16, roundtrip=True)
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(1, 0x7fefffffffffffff) == (1, 0x7fefffffffffffff)
        assert machine.invoke(0xc018000000000000, 0x8000000000000000) == (0xc018000000000000, 0x8000000000000000)


@pytest.mark.parametrize('width', [16, 32, 64])
@pytest.mark.parametrize('mode,zero_sign', [
    ('dynamic,ieee', None),
    ('ieee,preserve-sign', True),
    ('ieee,positive-zero', False),
])
def test_frexp_applies_input_denormal_modes(width, mode, zero_sign):
    program = compile_ir(frexp_ir(width, attributes=f'"denormal-fp-math"="{mode}"'))
    sign = 1 << (width - 1)
    expected = reference(sign | 1, width) if zero_sign is None else (sign if zero_sign else 0, 0)
    assert evaluate(program, (sign | 1,)) == (expected, set())
    assert evaluate(program, (sign,)) == ((sign, 0), set())


def test_frexp_f32_denormal_override():
    attributes = '"denormal-fp-math"="positive-zero" "denormal-fp-math-f32"="ieee"'
    program = compile_ir(frexp_ir(32, attributes=attributes))
    assert evaluate(program, (0x80000001,)) == (reference(0x80000001, 32), set())


def test_frexp_half_uses_generic_denormal_mode(tmp_path):
    attributes = '"denormal-fp-math"="ieee,preserve-sign" "denormal-fp-math-f32"="dynamic,dynamic"'
    with font(tmp_path, frexp_ir(16, attributes=attributes)) as machine:
        assert machine.invoke(0x8001) == (0x8000, 0)
        assert machine.invoke(0x0400) == (0x3800, -13 & I32_MASK)


@pytest.mark.parametrize('width', [16, 32])
@pytest.mark.parametrize('field', [0, 1])
def test_frexp_keeps_poison_in_the_correct_lane_for_both_results(width, field, tmp_path):
    floating = FLOATS[width][0]
    pair = f'{{ <2 x {floating}>, <2 x i32> }}'
    typ = floating if field == 0 else 'i32'
    result_type = f'i{width}' if field == 0 else 'i32'
    output = float_bits(0.5, width) if field == 0 else 2
    convert = f'%result = bitcast {floating} %lane to {result_type}' if field == 0 else '%result = add i32 %lane, 0'
    source = f'''declare {pair} @llvm.frexp.v2f{width}.v2i32(<2 x {floating}>)
    define {result_type} @compute(i1 %index) {{
        %pair = call {pair} @llvm.frexp.v2f{width}.v2i32(<2 x {floating}> <{floating} 2.0, {floating} poison>)
        %field = extractvalue {pair} %pair, {field}
        %lane = extractelement <2 x {typ}> %field, i1 %index
        {convert}
        ret {result_type} %result
    }}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == output
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


def test_frexp_fraction_preserves_virtual_pointer_origin_through_ldexp(tmp_path):
    source = '''declare { double, i32 } @llvm.frexp.f64.i32(double)
    declare double @llvm.ldexp.f64.i32(double, i32)
    define i32 @compute(i32 %initial) {
        %p = alloca i32
        store i32 %initial, ptr %p
        %address = ptrtoint ptr %p to i64
        %value = bitcast i64 %address to double
        %pair = call { double, i32 } @llvm.frexp.f64.i32(double %value)
        %frac = extractvalue { double, i32 } %pair, 0
        %exp = extractvalue { double, i32 } %pair, 1
        %restored = call double @llvm.ldexp.f64.i32(double %frac, i32 %exp)
        %bits = bitcast double %restored to i64
        %q = inttoptr i64 %bits to ptr
        %out = load i32, ptr %q
        ret i32 %out
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(19) == 19


def test_frexp_exponent_does_not_grant_virtual_pointer_origin(tmp_path):
    source = '''declare { double, i32 } @llvm.frexp.f64.i32(double)
    define i32 @compute(i32 %initial, i64 %raw) {
        %p = alloca i32
        store i32 %initial, ptr %p
        %address = ptrtoint ptr %p to i64
        %value = bitcast i64 %address to double
        %pair = call { double, i32 } @llvm.frexp.f64.i32(double %value)
        %exp = extractvalue { double, i32 } %pair, 1
        %zero = and i32 %exp, 0
        %wide = zext i32 %zero to i64
        %candidate = add i64 %raw, %wide
        %q = inttoptr i64 %candidate to ptr
        %out = load i32, ptr %q
        ret i32 %out
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(19, 1 << 32)


def test_half_frexp_preserves_origin_only_on_fraction(tmp_path):
    source = '''declare { half, i32 } @llvm.frexp.f16.i32(half)
    define i32 @compute(i32 %initial, i1 %use_exponent) {
        %p = alloca i32
        store i32 %initial, ptr %p
        %address = ptrtoint ptr %p to i64
        %id = lshr i64 %address, 32
        %bits = trunc i64 %id to i16
        %value = bitcast i16 %bits to half
        %pair = call { half, i32 } @llvm.frexp.f16.i32(half %value)
        %fraction = extractvalue { half, i32 } %pair, 0
        %exp = extractvalue { half, i32 } %pair, 1
        %fraction_bits = bitcast half %fraction to i16
        %fraction_id = sub i16 %fraction_bits, 14335
        %from_fraction = zext i16 %fraction_id to i32
        %from_exp = add i32 %exp, 24
        %object = select i1 %use_exponent, i32 %from_exp, i32 %from_fraction
        %wide = zext i32 %object to i64
        %restored = shl i64 %wide, 32
        %q = inttoptr i64 %restored to ptr
        %out = load i32, ptr %q
        ret i32 %out
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(19, 0) == 19
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(19, 1)


@pytest.mark.parametrize('width', [16, 64])
@pytest.mark.parametrize('options,message', [
    ({'attributes': '"denormal-fp-math"="ieee,dynamic"'}, 'dynamic input denormal mode'),
    ({'attributes': 'strictfp'}, 'strictfp'),
    ({'call': 'strictfp'}, 'strictfp'),
])
def test_frexp_rejects_unsupported_modes(options, message, width):
    with pytest.raises(LLVMError, match=message):
        compile_ir(frexp_ir(width, **options), optimize=True)


def test_clang_frexp_example(tmp_path):
    clang = shutil.which('clang')
    if not clang:
        pytest.skip('Clang is required to compile the C example')
    ir = subprocess.run(
        [clang, '-O1', '-fno-math-errno', '-S', '-emit-llvm', str(HERE / 'examples/floating-frexp.c'), '-o', '-'],
        capture_output=True, check=True, text=True,
    ).stdout
    if '@llvm.frexp.f64.i32' not in ir:
        pytest.skip('Installed Clang lowers frexp to a library call')
    with font(tmp_path, ir, function='floating_frexp') as machine:
        assert machine.invoke(float_bits(6.5, 64)) == (float_bits(0.8125, 64), 3)


def test_clang_frexp_bitcode_reproduces_font(tmp_path):
    path = HERE / 'examples/clang-floating-frexp.bc'
    bundled = HERE / 'fonts/clang_floating_frexp.ttf'
    with font(tmp_path, path, function='floating_frexp', **demo_options(path.with_suffix('.ll').name)) as machine:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest == {**manifest, 'llvm_version': list(llvm.llvm_version_info)}
        assert machine.invoke(1) == (float_bits(0.5, 64), -1073 & I32_MASK)
