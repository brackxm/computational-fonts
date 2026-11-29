# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Zero-byte globals and stack objects retain bounds, alignment and lifetime."""

import pytest

from test_bits_hints import bitcode, native
from test_llvm import font
from fontcircuit.runtime import ExecutionBoundExceeded, WasmTrap
from llvmfont import Limits


OBJECTSIZE = 'declare i64 @llvm.objectsize.i64.p0(ptr, i1, i1, i1)\n'


@pytest.mark.parametrize('optimize', [False, True])
def test_empty_globals_and_static_allocas_use_no_byte_budget(optimize, tmp_path):
    source = OBJECTSIZE + '''
    %Empty = type { [0 x i64], {} }
    @empty = global %Empty zeroinitializer
    @base = alias %Empty, ptr @empty
    define i64 @f(i64 %index, i8 %input) {
      %byte = alloca i8
      store i8 %input, ptr %byte
      %empty = alloca %Empty
      %count_zero = alloca i64, i64 0
      %global_element = getelementptr inbounds %Empty, ptr @base, i64 %index
      %local_element = getelementptr inbounds %Empty, ptr %empty, i64 %index
      %value = load %Empty, ptr %global_element
      store %Empty %value, ptr %local_element
      store [0 x i64] zeroinitializer, ptr %count_zero
      %global_size = call i64 @llvm.objectsize.i64.p0(ptr %global_element, i1 false, i1 true, i1 true)
      %local_size = call i64 @llvm.objectsize.i64.p0(ptr %local_element, i1 false, i1 true, i1 true)
      %count_size = call i64 @llvm.objectsize.i64.p0(ptr %count_zero, i1 false, i1 true, i1 false)
      %r = load i8, ptr %byte
      %wide = zext i8 %r to i64
      %a = or i64 %wide, %global_size
      %b = or i64 %a, %local_size
      %result = or i64 %b, %count_size
      ret i64 %result
    }'''
    with native(source,64,[64,8]) as reference, font(
            tmp_path,bitcode(source) if optimize else source,optimize=optimize,
            limits=Limits(max_memory_bytes=1)) as machine:
        for index in (0, 17, 1<<63, (1<<64)-1):
            assert machine.invoke(index,213)==reference(index,213)==213


@pytest.mark.parametrize('pointer_model', ['opaque', 'virtual'])
def test_zero_stride_alloca_accepts_wide_unsigned_counts(pointer_model, tmp_path):
    source = OBJECTSIZE + '''
    define i64 @f(i64 %count, i1 %poison) {
      %byte = alloca i8
      %elements = select i1 %poison, i64 poison, i64 %count
      %p = alloca [0 x i8], i64 %elements
      %q = getelementptr inbounds [0 x i8], ptr %p, i64 %count
      %size = call i64 @llvm.objectsize.i64.p0(ptr %q, i1 false, i1 true, i1 true)
      %same = icmp eq ptr %p, %q
      %result = select i1 %same, i64 %size, i64 -1
      ret i64 %result
    }'''
    with font(tmp_path,bitcode(source),pointer_model=pointer_model,
              limits=Limits(max_memory_bytes=1,max_dynamic_alloca_bytes=1)) as machine:
        for count in (0, 1, 1<<63, (1<<64)-1):
            assert machine.invoke(count,0)==0
        with pytest.raises(WasmTrap,match='undefined_behavior'):
            machine.invoke(0,1)


@pytest.mark.parametrize('storage', ['@empty', '%local'])
def test_zero_byte_extent_allows_only_empty_accesses_at_the_base(storage, tmp_path):
    source = '''
    @empty = global {} zeroinitializer
    define i8 @f(i2 %action) {
    entry:
      %local = alloca i8, i32 0
      switch i2 %action, label %valid [i2 1, label %read i2 2, label %outside]
    valid:
      store {} zeroinitializer, ptr STORAGE
      ret i8 13
    read:
      %v = load i8, ptr STORAGE
      ret i8 %v
    outside:
      %p = getelementptr inbounds i8, ptr STORAGE, i64 1
      %same = icmp eq ptr %p, STORAGE
      %r = zext i1 %same to i8
      ret i8 %r
    }'''.replace('STORAGE',storage)
    with font(tmp_path,source) as machine:
        assert machine.invoke(0)==13
        with pytest.raises(WasmTrap,match='invalid_memory'):
            machine.invoke(1)
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(2)


def test_empty_stack_object_lifetime_and_restore(tmp_path):
    source = '''
    declare ptr @llvm.stacksave.p0()
    declare void @llvm.stackrestore.p0(ptr)
    declare void @llvm.lifetime.start.p0(i64, ptr)
    define i8 @f(i64 %count, i1 %keep) {
      %before = call ptr @llvm.stacksave.p0()
      %p = alloca [0 x i8], i64 %count
      call void @llvm.lifetime.start.p0(i64 0, ptr %p)
      %after = call ptr @llvm.stacksave.p0()
      %token = select i1 %keep, ptr %after, ptr %before
      call void @llvm.stackrestore.p0(ptr %token)
      store [0 x i8] zeroinitializer, ptr %p
      ret i8 13
    }'''
    with font(tmp_path,source) as machine:
        assert machine.invoke((1<<64)-1,1)==13
        with pytest.raises(WasmTrap,match='invalid_memory'):
            machine.invoke(7,0)


def test_dynamic_alloca_with_one_bit_pointer_index_can_have_zero_extent(tmp_path):
    source = 'target datalayout = "e-p:64:64:64:1"\n' + OBJECTSIZE + '''
    define i64 @f(i1 %count) {
      %p = alloca i8, i1 %count
      %size = call i64 @llvm.objectsize.i64.p0(ptr %p, i1 false, i1 true, i1 true)
      ret i64 %size
    }'''
    with font(tmp_path,source) as machine:
        assert machine.invoke(0)==0
        with pytest.raises(ExecutionBoundExceeded,match='dynamic_alloca_bytes'):
            machine.invoke(1)
