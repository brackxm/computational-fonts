# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Check binary16 storage conversion through LLVM's integer payloads."""

import math
import random
import struct

import pytest

from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_integer import FLOATS, float_bits
from test_llvm import LLVMError, WasmTrap, compile_ir, font
from test_vectors import native_vector


def half_ir(direction, width, attributes='', *, call_attributes='', poison=False):
    typ = FLOATS[width][0]
    intrinsic = f'llvm.convert.{direction}.fp16.f{width}'
    if direction == 'to':
        value = 'poison' if poison else '%v'
        return f'''declare i16 @{intrinsic}({typ})
        define i16 @compute(i{width} %bits) {attributes} {{
            %v = bitcast i{width} %bits to {typ}
            %r = call i16 @{intrinsic}({typ} {value}) {call_attributes}
            ret i16 %r
        }}'''
    value = 'poison' if poison else '%bits'
    return f'''declare {typ} @{intrinsic}(i16)
    define i{width} @compute(i16 %bits) {attributes} {{
        %v = call {typ} @{intrinsic}(i16 {value}) {call_attributes}
        %r = bitcast {typ} %v to i{width}
        ret i{width} %r
    }}'''


@pytest.mark.parametrize('direction', ['to', 'from'])
@pytest.mark.parametrize('width', [32, 64])
def test_half_conversion_against_native(direction, width, tmp_path):
    ir = half_ir(direction, width)
    binary = width == 64
    rng = random.Random(109)
    if direction == 'to':
        unpack = FLOATS[width][1]
        preferred_nan = 0x7e00
        inputs = payloads(width) + [rng.getrandbits(width) for _ in range(96)]
        inputs += [float_bits(rng.uniform(-2, 2) * 2**exponent, width) for exponent in range(-27, 18)]
    else:
        unpack = '>e'
        preferred_nan = float_bits(float('nan'), width)
        inputs = list(range(0, 1 << 16, 509))
        for magnitude in (0, 1, 0x3ff, 0x400, 0x3c00, 0x7bff, 0x7c00, 0x7c01, 0x7e03, 0x7fff):
            inputs.extend((magnitude, magnitude | 0x8000))
    unpacker = struct.Struct(unpack)
    with native_vector(tmp_path, ir) as native, font(
        tmp_path, bitcode(ir) if binary else ir, optimize=True
    ) as machine:
        for bits in inputs:
            value, = unpacker.unpack(bits.to_bytes(unpacker.size, 'big'))
            expected = preferred_nan if math.isnan(value) else native(bits)
            assert machine.invoke(bits) == expected, (direction, width, hex(bits))
        assert machine.manifest['floating_bit_intrinsics'] == [f'llvm.convert.{direction}.fp16.f{width}']
        assert machine.manifest['optimization_skipped']['reason'] == 'floating-bit-operations'


@pytest.mark.parametrize('width', [32, 64])
def test_half_narrowing_rounds_once_at_midpoints(width, tmp_path):
    cases = (
        (2**-25, 0, 0, 1),
        (3 * 2**-25, 1, 2, 2),
        (2**-14 - 2**-25, 0x3ff, 0x400, 0x400),
        (1.0 + 2**-11, 0x3c00, 0x3c00, 0x3c01),
        (1.0 + 3 * 2**-11, 0x3c01, 0x3c02, 0x3c02),
        (2.0 - 2**-11, 0x3fff, 0x4000, 0x4000),
        (65520.0, 0x7bff, 0x7c00, 0x7c00),
    )
    with font(tmp_path, half_ir('to', width)) as machine:
        for midpoint, *results in cases:
            bits = float_bits(midpoint, width)
            for delta, expected in zip((-1, 0, 1), results):
                assert machine.invoke(bits + delta) == expected
                assert machine.invoke((bits + delta) | (1 << (width - 1))) == expected | 0x8000


@pytest.mark.parametrize('direction,width,mode,f32_mode,source,expected', [
    ('to', 32, 'preserve-sign,dynamic', 'dynamic,ieee', 0xb3800000, 0x8000),
    ('to', 32, 'positive-zero,ieee', 'ieee', 0xb3800000, 0),
    ('to', 32, 'ieee', 'ieee,positive-zero', 0x80000001, 0),
    ('to', 64, 'preserve-sign', 'ieee', 0xbe70000000000000, 0x8000),
    ('from', 32, 'dynamic,preserve-sign', 'ieee,dynamic', 0x8001, 0x80000000),
    ('from', 32, 'ieee', 'preserve-sign,positive-zero', 0x8001, 0xb3800000),
    ('from', 64, 'ieee,positive-zero', 'ieee', 0x8001, 0),
])
def test_half_conversion_uses_source_input_and_target_output_modes(
    direction, width, mode, f32_mode, source, expected, tmp_path
):
    attrs = f'"denormal-fp-math"="{mode}" "denormal-fp-math-f32"="{f32_mode}"'
    with font(tmp_path, half_ir(direction, width, attrs)) as machine:
        assert machine.invoke(source) == expected
        in_width, out_width = (width, 16) if direction == 'to' else (16, width)
        assert machine.invoke(1 << (in_width - 1)) == 1 << (out_width - 1)


@pytest.mark.parametrize('direction', ['to', 'from'])
def test_half_conversion_propagates_poison(direction, tmp_path):
    with font(tmp_path, half_ir(direction, 32, poison=True)) as machine:
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0)


def test_half_conversion_keeps_numeric_pointer_origin_and_clears_nan_origin(tmp_path):
    source = '''declare float @llvm.convert.from.fp16.f32(i16)
    declare i16 @llvm.convert.to.fp16.f32(float)
    define i32 @compute(i32 %value, i1 %nan) {
        %p = alloca i32
        store i32 %value, ptr %p
        %address = ptrtoint ptr %p to i64
        %high = lshr i64 %address, 32
        %id = trunc i64 %high to i16
        %nan_bits = or i16 %id, 31744
        %bits = select i1 %nan, i16 %nan_bits, i16 %id
        %f = call float @llvm.convert.from.fp16.f32(i16 %bits)
        %h = call i16 @llvm.convert.to.fp16.f32(float %f)
        %low = and i16 %h, 511
        %add_one = zext i1 %nan to i16
        %object = or i16 %low, %add_one
        %extended = zext i16 %object to i64
        %restored = shl i64 %extended, 32
        %ptr = inttoptr i64 %restored to ptr
        %r = load i32, ptr %ptr
        ret i32 %r
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(42, 0) == 42
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(42, 1)


@pytest.mark.parametrize('direction,attrs,call_attrs,message', [
    ('from', '"denormal-fp-math"="ieee,dynamic"', '', 'dynamic input denormal mode'),
    ('to', '"denormal-fp-math"="dynamic,ieee"', '', 'dynamic output denormal mode'),
    ('from', 'strictfp', '', 'strictfp floating conversions'),
    ('to', '', 'strictfp', 'strictfp floating conversions'),
])
def test_half_conversion_rejects_unsupported_environments(direction, attrs, call_attrs, message):
    with pytest.raises(LLVMError, match=message):
        compile_ir(half_ir(direction, 32, attrs, call_attributes=call_attrs))
