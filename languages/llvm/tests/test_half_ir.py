# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Check operations on LLVM's first-class half values."""

import math

import pytest

from test_bits_hints import bitcode
from test_floating_bits import ieee_class, payloads
from test_floating_integer import FLOATS, float_bits
from test_llvm import LLVMError, WasmTrap, compile_ir, font
from test_vectors import native_vector


def precision_cast(direction, width, attributes=''):
    typ = FLOATS[width][0]
    source, target, instruction = ('half', typ, 'fpext') if direction == 'widen' else (typ, 'half', 'fptrunc')
    before, after = (16, width) if direction == 'widen' else (width, 16)
    return f'''define i{after} @compute(i{before} %bits) {attributes} {{
        %value = bitcast i{before} %bits to {source}
        %cast = {instruction} {source} %value to {target}
        %result = bitcast {target} %cast to i{after}
        ret i{after} %result
    }}'''


@pytest.mark.parametrize('width', [32, 64])
def test_scalar_half_fpext_matches_native(width, tmp_path):
    source = precision_cast('widen', width)
    payloads = [0, 1, 0x3ff, 0x400, 0x3c00, 0x7bff, 0x7c00, 0x7c01, 0x7e07, 0x7fff]
    with native_vector(tmp_path, source) as native, font(tmp_path, bitcode(source), optimize=True) as machine:
        for magnitude in payloads:
            for sign in (0, 0x8000):
                bits = magnitude | sign
                expected = float_bits(math.nan, width) if magnitude > 0x7c00 else native(bits)
                assert machine.invoke(bits) == expected
        assert machine.manifest['optimization_skipped']['reason'] == 'floating-bit-operations'


@pytest.mark.parametrize('width', [32, 64])
def test_scalar_half_fptrunc_rounds_directly_at_midpoints(width, tmp_path):
    source = precision_cast('narrow', width)
    cases = (
        (2**-25, (0, 0, 1)),
        (2**-14 - 2**-25, (0x3ff, 0x400, 0x400)),
        (1.0 + 2**-11, (0x3c00, 0x3c00, 0x3c01)),
        (1.0 + 3 * 2**-11, (0x3c01, 0x3c02, 0x3c02)),
        (65520.0, (0x7bff, 0x7c00, 0x7c00)),
    )
    with native_vector(tmp_path, source) as native, font(tmp_path, source) as machine:
        for midpoint, outputs in cases:
            for delta, expected in zip((-1, 0, 1), outputs):
                bits = float_bits(midpoint, width) + delta
                assert machine.invoke(bits) == native(bits) == expected
                signed_bits = bits | (1 << (width - 1))
                assert machine.invoke(signed_bits) == native(signed_bits) == (expected | 0x8000)
        assert machine.invoke(float_bits(-0.0, width)) == 0x8000
        assert machine.invoke(float_bits(math.inf, width)) == 0x7c00
        assert machine.invoke(float_bits(math.nan, width)) == 0x7e00


def test_half_constants_and_aggregate_memory_keep_exact_bits_and_layout(tmp_path):
    source = '''target datalayout = "e-p:64:64-i64:64-f16:32:32-n8:16:32:64"
    %Packet = type { i8, [2 x half], half }
    @item = constant %Packet { i8 7, [2 x half] [half 0xH7C01, half 0xH8000], half 0xHFFFF }
    define { i16, i16, i16, i16 } @compute(i16 %bits) {
        %local = alloca %Packet
        %initial = load %Packet, ptr @item
        store %Packet %initial, ptr %local
        %first = getelementptr %Packet, ptr %local, i32 0, i32 1, i32 0
        %second = getelementptr %Packet, ptr %local, i32 0, i32 1, i32 1
        %third = getelementptr %Packet, ptr %local, i32 0, i32 2
        %value = bitcast i16 %bits to half
        store half %value, ptr %second
        %h0 = load half, ptr %first
        %h1 = load half, ptr %second
        %h2 = load half, ptr %third
        %at_eight = getelementptr i8, ptr %local, i32 8
        %raw = load i16, ptr %at_eight
        %b0 = bitcast half %h0 to i16
        %b1 = bitcast half %h1 to i16
        %b2 = bitcast half %h2 to i16
        %r0 = insertvalue { i16, i16, i16, i16 } poison, i16 %b0, 0
        %r1 = insertvalue { i16, i16, i16, i16 } %r0, i16 %b1, 1
        %r2 = insertvalue { i16, i16, i16, i16 } %r1, i16 %b2, 2
        %r3 = insertvalue { i16, i16, i16, i16 } %r2, i16 %raw, 3
        ret { i16, i16, i16, i16 } %r3
    }'''
    with font(tmp_path, bitcode(source)) as machine:
        for bits in (0, 0x8000, 0x3555, 0x8001, 0x7c02):
            assert machine.invoke(bits) == (0x7c01, bits, 0xffff, bits)


def test_fixed_vector_half_cast_and_memory_propagate_poison_per_lane(tmp_path):
    source = '''define i64 @compute(i32 %bits, i2 %lane) {
        %single = bitcast i32 %bits to float
        %vector = insertelement <3 x float> <float 0.0, float poison, float -0.0>, float %single, i32 0
        %half = fptrunc <3 x float> %vector to <3 x half>
        %slot = alloca <3 x half>
        store <3 x half> %half, ptr %slot
        %loaded = load <3 x half>, ptr %slot
        %wide = fpext <3 x half> %loaded to <3 x double>
        %selected = extractelement <3 x double> %wide, i2 %lane
        %result = bitcast double %selected to i64
        ret i64 %result
    }'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0x33800000, 0) == float_bits(2**-24, 64)
        assert machine.invoke(0x33800000, 2) == 1 << 63
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x33800000, 1)


def test_half_bitcast_and_internal_calls_preserve_raw_payloads(tmp_path):
    source = '''define internal half @pick(<2 x half> %values, i1 %right) {
        %selected = extractelement <2 x half> %values, i1 %right
        ret half %selected
    }
    define i16 @compute(i32 %bits, i1 %right) {
        %values = bitcast i32 %bits to <2 x half>
        %selected = call half @pick(<2 x half> %values, i1 %right)
        %result = bitcast half %selected to i16
        ret i16 %result
    }'''
    with font(tmp_path, source, function='compute') as machine:
        assert machine.invoke(0x7c018000, 0) == 0x8000
        assert machine.invoke(0x7c018000, 1) == 0x7c01


def test_half_sign_operations_and_all_classes_match_native(tmp_path):
    source = '''declare half @llvm.fabs.f16(half)
    declare half @llvm.copysign.f16(half, half)
    declare i1 @llvm.is.fpclass.f16(half, i32 immarg)
    define { i16, i16, i16, i16 } @compute(i16 %bits, i16 %donor_bits) {
        %value = bitcast i16 %bits to half
        %donor = bitcast i16 %donor_bits to half
        %absolute = call half @llvm.fabs.f16(half %value)
        %signed = call half @llvm.copysign.f16(half %value, half %donor)
        %negated = fneg half %value
        %abs_bits = bitcast half %absolute to i16
        %sign_bits = bitcast half %signed to i16
        %neg_bits = bitcast half %negated to i16
        %classes0 = or i16 0, 0
    '''
    for i in range(10):
        source += f'''%matches{i} = call i1 @llvm.is.fpclass.f16(half %value, i32 {1 << i})
        %wide{i} = zext i1 %matches{i} to i16
        %class{i} = shl i16 %wide{i}, {i}
        %classes{i+1} = or i16 %classes{i}, %class{i}
        '''
    source += '''%r0 = insertvalue { i16, i16, i16, i16 } poison, i16 %abs_bits, 0
        %r1 = insertvalue { i16, i16, i16, i16 } %r0, i16 %sign_bits, 1
        %r2 = insertvalue { i16, i16, i16, i16 } %r1, i16 %neg_bits, 2
        %r3 = insertvalue { i16, i16, i16, i16 } %r2, i16 %classes10, 3
        ret { i16, i16, i16, i16 } %r3
    }'''
    with native_vector(tmp_path, source, link_flags=('-lm',)) as native, font(
        tmp_path, bitcode(source), optimize=True
    ) as machine:
        for bits in payloads(16):
            for donor in (0x7c01, 0xfe42):
                absolute = bits & 0x7fff
                classification = ieee_class(bits, 16)
                expected = absolute, absolute | (donor & 0x8000), bits ^ 0x8000, classification
                assert machine.invoke(bits, donor) == expected
                native_result = native(bits, donor)
                assert native_result[-1] == classification
                # Targets that promote half sign operations can quiet signaling NaNs.
                if classification != 1:
                    assert native_result == expected


@pytest.mark.parametrize('attributes,flushed', [
    ('"denormal-fp-math-f32"="positive-zero"', 0),
    ('"denormal-fp-math"="positive-zero,ieee"', 0),
    ('"denormal-fp-math"="preserve-sign" "denormal-fp-math-f32"="ieee"', 1),
    ('"denormal-fp-math"="dynamic,positive-zero" "denormal-fp-math-f32"="ieee,dynamic"', 1),
])
def test_half_compare_uses_generic_input_denormal_policy(attributes, flushed, tmp_path):
    source = f'''declare i1 @llvm.is.fpclass.f16(half, i32 immarg)
    define {{ i1, i1 }} @compute(i16 %bits) {attributes} {{
        %value = bitcast i16 %bits to half
        %equal = fcmp oeq half %value, 0.0
        %subnormal = call i1 @llvm.is.fpclass.f16(half %value, i32 144)
        %r0 = insertvalue {{ i1, i1 }} poison, i1 %equal, 0
        %r1 = insertvalue {{ i1, i1 }} %r0, i1 %subnormal, 1
        ret {{ i1, i1 }} %r1
    }}'''
    with font(tmp_path, source) as machine:
        for bits in (0x0001, 0x03ff, 0x8001, 0x83ff):
            assert machine.invoke(bits) == (flushed, 1)
        for bits in (0x0000, 0x8000):
            assert machine.invoke(bits) == (1, 0)
        for bits in (0x0400, 0xfe01):
            assert machine.invoke(bits) == (0, 0)


@pytest.mark.parametrize('direction,mode,f32_mode,bits,expected', [
    ('widen', 'dynamic,preserve-sign', 'ieee,dynamic', 0x8001, 0x80000000),
    ('widen', 'ieee,positive-zero', 'ieee', 0x8001, 0),
    ('widen', 'ieee', 'preserve-sign,positive-zero', 0x8001, 0xb3800000),
    ('narrow', 'preserve-sign,dynamic', 'dynamic,ieee', 0xb3800000, 0x8000),
    ('narrow', 'positive-zero,ieee', 'ieee', 0xb3800000, 0),
])
def test_half_cast_chooses_source_input_and_result_output_modes(direction, mode, f32_mode, bits, expected, tmp_path):
    attributes = f'"denormal-fp-math"="{mode}" "denormal-fp-math-f32"="{f32_mode}"'
    before, after = (16, 32) if direction == 'widen' else (32, 16)
    with font(tmp_path, precision_cast(direction, 32, attributes)) as machine:
        assert machine.invoke(bits) == expected
        assert machine.invoke(1 << (before - 1)) == 1 << (after - 1)


def test_half_cast_and_storage_forward_virtual_pointer_origin(tmp_path):
    source = '''define i32 @compute(i32 %value, i1 %nan) {
        %p = alloca i32
        store i32 %value, ptr %p
        %address = ptrtoint ptr %p to i64
        %high = lshr i64 %address, 32
        %id = trunc i64 %high to i16
        %nan_bits = or i16 %id, 31744
        %bits = select i1 %nan, i16 %nan_bits, i16 %id
        %h = bitcast i16 %bits to half
        %f = fpext half %h to float
        %narrowed = fptrunc float %f to half
        %slot = alloca half
        store half %narrowed, ptr %slot
        %loaded = load half, ptr %slot
        %result = bitcast half %loaded to i16
        %low = and i16 %result, 511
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


@pytest.mark.parametrize('source,message', [
    ('define i16 @compute(half %x) { %r = bitcast half %x to i16\nret i16 %r }', 'unsupported integer type'),
    ('define half @compute() { ret half 0.0 }', 'unsupported integer type'),
    ('define i16 @compute() { %h = fdiv arcp half 1.0, 2.0\n%r = bitcast half %h to i16\nret i16 %r }', 'unsupported fast-math flags'),
])
def test_unsupported_half_entry_and_fast_math_rejected_before_optimization(source, message):
    with pytest.raises(LLVMError, match=message):
        compile_ir(source, optimize=True)
