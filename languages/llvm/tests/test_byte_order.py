# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""LLVM data-layout byte order for bitcasts, RAM operations and byte-based ABIs."""

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_llvm import LLVMError, WasmTrap, compile_ir, evaluate, font


@pytest.mark.parametrize('marker,byte_order', [('e','little'), ('E','big')])
@pytest.mark.parametrize('optimize', [False, True])
def test_scalar_and_aggregate_memory_use_layout_byte_order(tmp_path,marker,byte_order,optimize):
    source = f'target datalayout = "p:64:64-{marker}-i24:32"\n'+r'''
    @g = constant {i16,i16} {i16 4660, i16 22136}
    @bytes = constant [3 x i8] c"\12\34\56"
    define {i16,i8,i32,i24} @compute(i24 %value) {
        %slot = alloca i24
        store i24 %value, ptr %slot
        %head = load i16, ptr %slot, align 1
        %end = getelementptr i8, ptr %slot, i32 2
        %last = load i8, ptr %end
        %record = load i32, ptr @g, align 1
        %loaded = load i24, ptr @bytes, align 1
        %r0 = insertvalue {i16,i8,i32,i24} poison, i16 %head, 0
        %r1 = insertvalue {i16,i8,i32,i24} %r0, i8 %last, 1
        %r2 = insertvalue {i16,i8,i32,i24} %r1, i32 %record, 2
        %r3 = insertvalue {i16,i8,i32,i24} %r2, i24 %loaded, 3
        ret {i16,i8,i32,i24} %r3
    }'''
    with font(tmp_path,bitcode(source) if optimize else source,optimize=optimize) as machine:
        assert machine.manifest.get('byte_order','little')==byte_order
        for value in (0,0xabcdef,0x012345):
            payload = value.to_bytes(3,byte_order)
            pair = b''.join(word.to_bytes(2,byte_order) for word in (0x1234,0x5678))
            assert machine.invoke(value)==(int.from_bytes(payload[:2],byte_order),payload[2],
                                           int.from_bytes(pair,byte_order),int.from_bytes(b'\x12\x34\x56',byte_order))


def test_big_endian_vector_bitcasts_and_packed_memory(tmp_path):
    source = '''target datalayout = "E-p:64:64"
    @pairs = constant i32 bitcast (<2 x i16> <i16 4660,i16 22136> to i32)
    @nibbles = constant <4 x i4> bitcast (i16 22136 to <4 x i4>)
    define {i16,i8,i8,i16,i32,i4} @compute(i32 %word) {
        %lanes = bitcast i32 %word to <2 x i16>
        %lane = extractelement <2 x i16> %lanes, i32 0
        %slot = alloca <4 x i4>
        store <4 x i4> <i4 1,i4 2,i4 3,i4 5>, ptr %slot
        %first = load i8, ptr %slot
        %second_address = getelementptr i8, ptr %slot, i32 1
        %second = load i8, ptr %second_address
        store i8 106, ptr %second_address
        %updated = load <4 x i4>, ptr %slot
        %value = bitcast <4 x i4> %updated to i16
        %constant = load i32, ptr @pairs
        %nibbles = load <4 x i4>, ptr @nibbles
        %last = extractelement <4 x i4> %nibbles, i32 0
        %r0 = insertvalue {i16,i8,i8,i16,i32,i4} poison, i16 %lane, 0
        %r1 = insertvalue {i16,i8,i8,i16,i32,i4} %r0, i8 %first, 1
        %r2 = insertvalue {i16,i8,i8,i16,i32,i4} %r1, i8 %second, 2
        %r3 = insertvalue {i16,i8,i8,i16,i32,i4} %r2, i16 %value, 3
        %r4 = insertvalue {i16,i8,i8,i16,i32,i4} %r3, i32 %constant, 4
        %r5 = insertvalue {i16,i8,i8,i16,i32,i4} %r4, i4 %last, 5
        ret {i16,i8,i8,i16,i32,i4} %r5
    }'''
    with font(tmp_path,bitcode(source),optimize=True) as machine:
        assert machine.invoke(0x723411aa)==(0x7234,0x12,0x35,0x126a,0x12345678,5)


def test_big_endian_packed_poison_survives_byte_copy(tmp_path):
    source = '''target datalayout = "E-p:64:64"
    declare void @llvm.memcpy.p0.p0.i64(ptr, ptr, i64, i1)
    define i4 @compute(i1 %lane) {
        %slot = alloca <2 x i4>
        %copy = alloca i8
        store <2 x i4> <i4 3,i4 poison>, ptr %slot
        call void @llvm.memcpy.p0.p0.i64(ptr %copy, ptr %slot, i64 1, i1 false)
        %v = load <2 x i4>, ptr %copy
        %result = extractelement <2 x i4> %v, i1 %lane
        ret i4 %result
    }'''
    with font(tmp_path,source,optimize=True) as machine:
        assert machine.invoke(0)==3
        with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(1)


@pytest.mark.parametrize('pointer_width',[32,64])
def test_big_endian_virtual_pointer_bytes_and_provenance(tmp_path,pointer_width):
    width = f'i{pointer_width}'
    source = f'''target datalayout = "E-p:{pointer_width}:{pointer_width}"
    declare void @llvm.memcpy.p0.p0.i64(ptr, ptr, i64, i1)
    define {{{width},i32,i8}} @compute(i32 %value) {{
        %buffer = alloca [4 x i32]
        %target = getelementptr [4 x i32], ptr %buffer, i32 0, i32 3
        store i32 %value, ptr %target
        %cell = alloca ptr
        %copy = alloca ptr
        store ptr %target, ptr %cell
        call void @llvm.memcpy.p0.p0.i64(ptr %copy, ptr %cell, i64 {pointer_width//8}, i1 false)
        %numeric = load {width}, ptr %copy
        %address = ptrtoint ptr %target to {width}
        %difference = xor {width} %address, %numeric
        %restored = inttoptr {width} %numeric to ptr
        %read = load i32, ptr %restored
        %last_address = getelementptr i8, ptr %copy, i32 {pointer_width//8-1}
        %last = load i8, ptr %last_address
        %r0 = insertvalue {{{width},i32,i8}} poison, {width} %difference, 0
        %r1 = insertvalue {{{width},i32,i8}} %r0, i32 %read, 1
        %r2 = insertvalue {{{width},i32,i8}} %r1, i8 %last, 2
        ret {{{width},i32,i8}} %r2
    }}'''
    with font(tmp_path,source,pointer_model='virtual') as machine:
        assert machine.invoke(0x12345678)==(0,0x12345678,12)


def test_big_endian_opaque_pointer_copy_checks_byte_tags(tmp_path):
    source = '''target datalayout = "E-p:64:64"
    declare void @llvm.memcpy.p0.p0.i64(ptr, ptr, i64, i1)
    define i32 @compute(i32 %value, i1 %edit) {
        %target = alloca i32
        store i32 %value, ptr %target
        %source = alloca ptr
        %copy = alloca ptr
        store ptr %target, ptr %source
        call void @llvm.memcpy.p0.p0.i64(ptr %copy, ptr %source, i64 8, i1 false)
        br i1 %edit, label %overwrite, label %read
    overwrite:
        store i8 0, ptr %copy
        br label %read
    read:
        %restored = load ptr, ptr %copy
        %same = icmp eq ptr %restored, %target
        %result = select i1 %same, i32 %value, i32 0
        ret i32 %result
    }'''
    with font(tmp_path,source) as machine:
        assert machine.invoke(31,0)==31
        with pytest.raises(WasmTrap,match='pointer_representation'): machine.invoke(31,1)


@pytest.mark.parametrize('target,pointer_width', [
    ('s390x-unknown-linux-gnu',64), ('armebv7-unknown-linux-gnueabi',32),
])
def test_big_endian_target_default_layout_controls_atomic_memory(tmp_path,target,pointer_width):
    llvm.initialize_all_targets()
    try: llvm.Target.from_triple(target)
    except RuntimeError: pytest.skip(f'LLVM {target} backend unavailable')
    source = f'target triple = "{target}"\n'+r'''
    @bytes = global [4 x i8] c"\01\23\45\67", align 4
    define {i1,i8} @compute(i32 %new) {
        %swap = cmpxchg ptr @bytes, i32 19088743, i32 %new seq_cst seq_cst, align 4
        %success = extractvalue {i32,i1} %swap, 1
        %first = load i8, ptr @bytes
        %r0 = insertvalue {i1,i8} poison, i1 %success, 0
        %r1 = insertvalue {i1,i8} %r0, i8 %first, 1
        ret {i1,i8} %r1
    }'''
    with font(tmp_path,source,optimize=True) as machine:
        assert machine.manifest['byte_order']=='big'
        assert machine.manifest.get('pointer_width',64)==pointer_width
        assert machine.invoke(0x8a102030)==(1,0x8a)


def test_big_endian_guard_uses_completion_and_pending_bytes(tmp_path):
    source = '''target datalayout = "E-p:64:64"
    @guard = global i64 0, align 8
    declare i32 @__cxa_guard_acquire(ptr)
    declare void @__cxa_guard_release(ptr)
    define {i32,i8,i8,i8,i32} @compute() {
        %first = call i32 @__cxa_guard_acquire(ptr @guard)
        %during = load i8, ptr @guard
        %pending_ptr = getelementptr i8, ptr @guard, i32 1
        %pending = load i8, ptr %pending_ptr
        call void @__cxa_guard_release(ptr @guard)
        %done = load i8, ptr @guard
        %second = call i32 @__cxa_guard_acquire(ptr @guard)
        %r0 = insertvalue {i32,i8,i8,i8,i32} poison, i32 %first, 0
        %r1 = insertvalue {i32,i8,i8,i8,i32} %r0, i8 %during, 1
        %r2 = insertvalue {i32,i8,i8,i8,i32} %r1, i8 %pending, 2
        %r3 = insertvalue {i32,i8,i8,i8,i32} %r2, i8 %done, 3
        %r4 = insertvalue {i32,i8,i8,i8,i32} %r3, i32 %second, 4
        ret {i32,i8,i8,i8,i32} %r4
    }'''
    with font(tmp_path,source,optimize=True) as machine:
        assert machine.invoke()==(1,0,1,1,0)


def test_big_endian_libstdcxx_hash_groups_full_words_and_tail():
    source = '''target datalayout = "E-p:64:64"
    @bytes = constant [10 x i8] c"abcdefghij"
    declare i64 @_ZSt11_Hash_bytesPKvmm(ptr, i64, i64)
    define i64 @compute(i64 %length, i64 %seed) {
        %r = call i64 @_ZSt11_Hash_bytesPKvmm(ptr @bytes, i64 %length, i64 %seed)
        ret i64 %r
    }'''
    program = compile_ir(source)
    multiplier = 0xc6a4a7935bd1e995
    mask = (1<<64)-1

    def mix(value): return value^(value>>47)

    for length in (0,3,7,8,9,10):
        seed = 3
        expected = seed^((length*multiplier)&mask)
        if length>=8:
            word = int.from_bytes(b'abcdefgh','big')
            expected ^= (mix((word*multiplier)&mask)*multiplier)&mask
            expected = (expected*multiplier)&mask
        tail = b'abcdefghij'[length&-8:length]
        if tail: expected = ((expected^int.from_bytes(tail,'little'))*multiplier)&mask
        expected = mix((mix(expected)*multiplier)&mask)
        assert evaluate(program,(length,seed))==((expected,),set())


def test_big_endian_native_variadic_profiles_require_explicit_support():
    source = '''target triple = "powerpc64-unknown-linux-gnu"
    target datalayout = "E-p:64:64"
    declare void @llvm.va_start.p0(ptr)
    define void @take(i32 %fixed, ...) {
        %ap = alloca ptr
        call void @llvm.va_start.p0(ptr %ap)
        ret void
    }
    define i32 @compute() {
        call void (i32, ...) @take(i32 0, i64 1)
        ret i32 0
    }'''
    with pytest.raises(LLVMError,match='target-specific va_list'):
        compile_ir(source,function='compute')
