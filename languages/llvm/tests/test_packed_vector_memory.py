# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Bit-packed fixed vectors in byte-addressed memory."""

import pytest

from test_bits_hints import bitcode
from test_llvm import WasmTrap, font
from test_vectors import native_vector


@pytest.mark.parametrize('width,count', [(1, 8), (2, 4), (3, 3), (9, 3), (15, 5)])
def test_packed_globals_and_stack_storage_match_native(width, count, tmp_path):
    element = f'i{width}'
    vector = f'<{count} x {element}>'
    mask = (1 << width) - 1
    initializer = '<' + ', '.join(f'{element} {(i+1) & mask}' for i in range(count)) + '>'
    source = f'''
    @vectors = global [2 x {vector}] [{vector} zeroinitializer, {vector} {initializer}]
    define {vector} @compute({vector} %input) {{
        %pointer = getelementptr [2 x {vector}], ptr @vectors, i64 0, i64 1
        %old = load {vector}, ptr %pointer
        %local = alloca {vector}
        store {vector} %input, ptr %local
        %reloaded = load {vector}, ptr %local
        %sum = add {vector} %old, %reloaded
        ret {vector} %sum
    }}'''
    with native_vector(tmp_path, source) as native, font(tmp_path, bitcode(source), optimize=True) as machine:
        for values in (tuple(i & mask for i in range(count)), tuple((mask - i) & mask for i in range(count))):
            assert machine.invoke(*values) == native(*values)


@pytest.mark.parametrize('copy', [False, True])
@pytest.mark.parametrize('optimize', [False, True])
def test_poison_lanes_survive_conditional_stores_and_byte_copies(copy, optimize, tmp_path):
    transfer = ('%copy = alloca i16\n'
                'call void @llvm.memmove.p0.p0.i64(ptr %copy, ptr %slot, i64 2, i1 false)') if copy else ''
    address = '%copy' if copy else '%slot'
    source = f'''
    declare void @llvm.memmove.p0.p0.i64(ptr, ptr, i64, i1)
    define i3 @compute(i1 %replace, i2 %lane) {{
        %slot = alloca <4 x i3>
        store <4 x i3> <i3 1, i3 poison, i3 2, i3 3>, ptr %slot
        br i1 %replace, label %update, label %read
    update:
        store <4 x i3> <i3 poison, i3 4, i3 5, i3 poison>, ptr %slot
        br label %read
    read:
        {transfer}
        %value = load <4 x i3>, ptr {address}
        %selected = extractelement <4 x i3> %value, i2 %lane
        ret i3 %selected
    }}'''
    with font(tmp_path, bitcode(source), optimize=optimize) as machine:
        for replace, values in enumerate(((1, None, 2, 3), (None, 4, 5, None))):
            for lane,value in enumerate(values):
                if value is None:
                    with pytest.raises(WasmTrap, match='poison_result'):
                        machine.invoke(replace,lane)
                else:
                    assert machine.invoke(replace,lane) == value


def test_packed_memory_keeps_scalar_subbyte_load_poison_local(tmp_path):
    source = '''
    @packed = constant <2 x i4> <i4 6, i4 poison>
    define i4 @compute() {
        %low = load i4, ptr @packed, align 1
        ret i4 %low
    }'''
    with font(tmp_path, source) as machine:
        assert machine.invoke() == 6


def test_packed_lanes_in_one_byte_keep_separate_virtual_origins(tmp_path):
    source = '''
    @target = global i8 91
    declare void @llvm.memcpy.p0.p0.i64(ptr, ptr, i64, i1)
    define i64 @compute(i1 %measure, i64 %number, i1 %wrong) {
        %address = ptrtoint ptr @target to i64
        br i1 %measure, label %report, label %read
    report:
        ret i64 %address
    read:
        %low = trunc i64 %address to i4
        %vector = insertelement <2 x i4> zeroinitializer, i4 %low, i32 0
        %slot = alloca <2 x i4>
        %copy = alloca i8
        store <2 x i4> %vector, ptr %slot
        call void @llvm.memcpy.p0.p0.i64(ptr %copy, ptr %slot, i64 1, i1 false)
        %loaded = load <2 x i4>, ptr %copy
        %lane = extractelement <2 x i4> %loaded, i1 %wrong
        %part = zext i4 %lane to i64
        %high = and i64 %number, -16
        %bits = or i64 %part, %high
        %pointer = inttoptr i64 %bits to ptr
        %value = load i8, ptr %pointer
        %result = zext i8 %value to i64
        ret i64 %result
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        address = machine.invoke(1, 0, 0)
        assert machine.invoke(0, address, 0) == 91
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(0, address, 1)
