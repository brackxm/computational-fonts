# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Typed repeating fills in bounded byte-addressed memory."""

import random

import pytest

from test_bits_hints import bitcode, native
from test_llvm import WasmTrap, font
from llvmfont import LLVMError, compile_ir


@pytest.mark.parametrize('as_bitcode,optimize', [(False, False), (True, True)])
@pytest.mark.parametrize('volatile', [False, True])
def test_pattern_scalar_stride_and_short_final_span_match_native(as_bitcode, optimize, volatile, tmp_path):
    source = r'''
    declare void @llvm.experimental.memset.pattern.p0.i24.i64(ptr, i24, i64, i1)
    define i64 @f(i64 %count, i32 %bits) {
      %buf = alloca [7 x i8], align 4
      store [7 x i8] c"\A5\A5\A5\A5\A5\A5\A5", ptr %buf, align 4
      %value = trunc i32 %bits to i24
      call void @llvm.experimental.memset.pattern.p0.i24.i64(ptr align 4 %buf, i24 %value, i64 %count, i1 false)
      %mem = load i56, ptr %buf, align 4
      %result = zext i56 %mem to i64
      ret i64 %result
    }'''
    if volatile:
        source = source.replace('i1 false)', 'i1 true)')
    rng = random.Random(24)
    with native(source, 64, [64, 32]) as reference, font(
            tmp_path, bitcode(source) if as_bitcode else source, optimize=optimize) as machine:
        for count in range(3):
            for bits in (0, 0x392817, 0xffffffff, rng.getrandbits(32)):
                pattern = (bits & 0xffffff).to_bytes(3, 'little')
                stored = bytearray(b'\xa5' * 7)
                for index in range(count):
                    stored[4*index:4*index+3] = pattern
                assert machine.invoke(count, bits) == reference(count, bits) == int.from_bytes(stored, 'little')
        if not optimize:
            with pytest.raises(WasmTrap, match='invalid_memory'):
                machine.invoke(3, 17)


@pytest.mark.parametrize('pointer_model', ['opaque', 'virtual'])
@pytest.mark.parametrize('optimize', [False, True])
def test_pattern_named_aggregate_preserves_pointer_payload(pointer_model, optimize, tmp_path):
    source = '''
    %Record = type { ptr, i16 }
    @a = global i16 43
    @b = global i16 61
    declare void @llvm.experimental.memset.pattern.p0.s_Records.i3(ptr, %Record, i3, i1)
    define i32 @f(i1 %choose, i16 %bits, i3 %count) {
      %slots = alloca [2 x %Record]
      %second = getelementptr %Record, ptr %slots, i64 1
      store %Record { ptr @a, i16 13 }, ptr %second
      %address = select i1 %choose, ptr @a, ptr @b
      %partial = insertvalue %Record poison, ptr %address, 0
      %value = insertvalue %Record %partial, i16 %bits, 1
      call void @llvm.experimental.memset.pattern.p0.s_Records.i3(ptr %slots, %Record %value, i3 %count, i1 false)
      %record = load %Record, ptr %second
      %destination = extractvalue %Record %record, 0
      %target = load i16, ptr %destination
      %field = extractvalue %Record %record, 1
      %target_bits = zext i16 %target to i32
      %field_bits = zext i16 %field to i32
      %high = shl i32 %field_bits, 16
      %result = or i32 %high, %target_bits
      ret i32 %result
    }'''
    with font(tmp_path, bitcode(source) if optimize else source,
              optimize=optimize, pointer_model=pointer_model) as machine:
        assert machine.invoke(0, 719, 0) == (13<<16) | 43
        assert machine.invoke(0, 719, 1) == (13<<16) | 43
        assert machine.invoke(0, 719, 2) == (719<<16) | 61
        assert machine.invoke(1, 730, 2) == (730<<16) | 43


@pytest.mark.parametrize('optimize', [False, True])
def test_pattern_packed_vectors_keep_poison_local_to_each_lane(optimize, tmp_path):
    source = '''
    declare void @llvm.experimental.memset.pattern.p0.v3i3.i8(ptr, <3 x i3>, i8, i1)
    define i3 @f(i2 %lane) {
      %buf = alloca [2 x <3 x i3>]
      call void @llvm.experimental.memset.pattern.p0.v3i3.i8(
          ptr %buf, <3 x i3> <i3 4, i3 poison, i3 6>, i8 2, i1 false)
      %p = getelementptr <3 x i3>, ptr %buf, i64 1
      %v = load <3 x i3>, ptr %p
      %result = extractelement <3 x i3> %v, i2 %lane
      ret i3 %result
    }'''
    with font(tmp_path, source, optimize=optimize) as machine:
        assert machine.invoke(0) == 4
        assert machine.invoke(2) == 6
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


def test_pattern_floating_payload_retains_nan_bits(tmp_path):
    source = '''
    declare void @llvm.experimental.memset.pattern.p0.f16.i1(ptr, half, i1, i1)
    define i16 @f(i16 %bits, i1 %count) {
      %buf = alloca [4 x half]
      %pattern = bitcast i16 %bits to half
      call void @llvm.experimental.memset.pattern.p0.f16.i1(ptr %buf, half %pattern, i1 %count, i1 false)
      %loaded = load half, ptr %buf
      %result = bitcast half %loaded to i16
      ret i16 %result
    }'''
    with font(tmp_path, source) as machine:
        for bits in (0x8000, 0x7c01, 0xfe31):
            assert machine.invoke(bits, 0) == 0
            assert machine.invoke(bits, 1) == bits


def test_pattern_wide_count_and_poison_flags(tmp_path):
    source = '''
    declare void @llvm.experimental.memset.pattern.p0.a3i8.i128(ptr, [3 x i8], i128, i1)
    define i8 @f(i128 %raw_count, i1 %bad_dest, i1 %bad_count) {
      %buf = alloca [3 x i8]
      %dest = select i1 %bad_dest, ptr poison, ptr %buf
      %count = select i1 %bad_count, i128 poison, i128 %raw_count
      call void @llvm.experimental.memset.pattern.p0.a3i8.i128(
          ptr %dest, [3 x i8] c"abc", i128 %count, i1 false)
      %result = load i8, ptr %buf
      ret i8 %result
    }'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0, 0, 1, 0) == 0
        assert machine.invoke(1, 0, 0, 0) == ord('a')
        for args in ((1, 1, 0, 0), (2, 0, 0, 0), (1, 0, 1, 0)):
            with pytest.raises(WasmTrap, match='invalid_memory'):
                machine.invoke(*args)
        with pytest.raises(WasmTrap, match='undefined_behavior'):
            machine.invoke(0, 0, 0, 1)


@pytest.mark.parametrize('readonly', [False, True])
def test_pattern_checks_remaining_extent_and_alignment(readonly, tmp_path):
    storage = 'constant' if readonly else 'global'
    source = '''
    @bytes = STORAGE [8 x i8] zeroinitializer, align 4
    declare void @llvm.experimental.memset.pattern.p0.i16.i8(ptr, i16, i8, i1)
    define i16 @f(i8 %offset, i8 %count) {
      %p = getelementptr i8, ptr @bytes, i8 %offset
      call void @llvm.experimental.memset.pattern.p0.i16.i8(ptr align 4 %p, i16 43981, i8 %count, i1 false)
      %result = load i16, ptr @bytes
      ret i16 %result
    }'''.replace('STORAGE', storage)
    with font(tmp_path, source) as machine:
        assert machine.invoke(1, 0) == 0
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(1, 1)
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(4, 3)
        if readonly:
            with pytest.raises(WasmTrap, match='readonly_memory'):
                machine.invoke(4, 2)
        else:
            assert machine.invoke(4, 2) == 0
            assert machine.invoke(0, 4) == 43981


def test_pattern_supports_zero_byte_types(tmp_path):
    source = '''
    declare void @llvm.experimental.memset.pattern.p0.a0i8.i64(ptr, [0 x i8], i64, i1)
    define i8 @f(i64 %count, i1 %bad) {
      %buf = alloca [0 x i8]
      %p = select i1 %bad, ptr null, ptr %buf
      call void @llvm.experimental.memset.pattern.p0.a0i8.i64(ptr %p, [0 x i8] zeroinitializer, i64 %count, i1 false)
      ret i8 7
    }'''
    with font(tmp_path, source) as machine:
        assert machine.invoke((1<<64)-1, 0) == 7
        assert machine.invoke(0, 1) == 7
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(1, 1)


def test_pattern_rejects_a_nonconstant_volatile_flag_before_optimization():
    source = '''
    declare void @llvm.experimental.memset.pattern.p0.f16.i64(ptr, half, i64, i1)
    define void @f(i1 %volatile) {
      %buf = alloca half
      call void @llvm.experimental.memset.pattern.p0.f16.i64(ptr %buf, half 0xH0000, i64 1, i1 %volatile)
      ret void
    }'''
    with pytest.raises(LLVMError, match='immarg|constant i1 volatile flag'):
        compile_ir(source, optimize=True)
