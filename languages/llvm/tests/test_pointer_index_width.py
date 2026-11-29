# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""64-bit pointer representations with narrower LLVM address indices."""

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_llvm import Limits, WasmTrap, compile_ir, evaluate, font, signed
from test_vectors import native_vector
from fontcircuit.gsub.circuit import ResourceLimit


def indexed_layout(width):
    return f'target datalayout = "e-p0:64:64:64:{width}"\n'


def test_later_default_pointer_layout_overrides_the_first():
    source = '''
    target datalayout = "e-p:64:64:64:16-p00:064:64:64:032"
    define i64 @compute(i64 %bits) {
      %base = inttoptr i64 %bits to ptr
      %p = getelementptr i8, ptr %base, i64 1
      %result = ptrtoint ptr %p to i64
      ret i64 %result
    }'''
    program = compile_ir(source, pointer_model='virtual', optimize=True)
    assert program.metadata['pointer_index_width'] == 32
    assert evaluate(program, [(1 << 32) - 1]) == ((0,), set())


@pytest.mark.parametrize('width', [1, 7, 8, 16, 24, 32, 33, 48, 63])
def test_gep_changes_only_low_index_bits(width, tmp_path):
    source = indexed_layout(width) + '''
    define i64 @compute(i64 %bits, i128 %outer, i8 %inner) {
      %base = inttoptr i64 %bits to ptr
      %p = getelementptr [3 x i8], ptr %base, i128 %outer, i8 %inner
      %result = ptrtoint ptr %p to i64
      ret i64 %result
    }'''
    mask = (1 << width) - 1
    # Use explicit arithmetic for the native reference. The x86 backend uses
    # its own default layout if given a GEP with this synthetic layout.
    reference = f'''
    define i64 @compute(i64 %bits, i128 %outer, i8 %inner) {{
      %outer64 = trunc i128 %outer to i64
      %scale = mul i64 %outer64, 3
      %inner64 = sext i8 %inner to i64
      %offset = add i64 %scale, %inner64
      %sum = add i64 %bits, %offset
      %upper = and i64 %bits, {~mask}
      %lower = and i64 %sum, {mask}
      %result = or i64 %upper, %lower
      ret i64 %result
    }}'''
    cases = [
        (0xfedcba9812345678 | mask, 0, 0, 1),
        (0x76543210abcdef00 & ~mask, 0, 0, 255),
        (0x12345678123456ff, (1 << width) - 1, 0xdeadbeef, 127),
        (0x87654321aaaa5555, 4, 0, 128),
    ]
    with native_vector(tmp_path, reference) as native, font(
            tmp_path, bitcode(source), optimize=True, pointer_model='virtual') as machine:
        assert machine.manifest['pointer_index_width'] == width
        if llvm.llvm_version_info < (22,):
            assert machine.manifest['optimization_skipped'] == {'reason': 'narrow-pointer-indices'}
        for address, outer, high, inner in cases:
            expected = (address & ~mask) | ((address + 3 * outer + signed(inner, 8)) & mask)
            args = address, outer, high, inner
            assert machine.invoke(*args) == native(*args) == expected


@pytest.mark.parametrize('flags,invalid,valid,expected', [
    ('nuw', (0xff, 1), (0, 127), 127),
    ('nusw', (0, 0xffff), (1, 0xffff), 0),
    ('nusw nuw', (0, 256), (3, 5), 8),
])
def test_no_wrap_uses_narrow_index_width(flags, invalid, valid, expected, tmp_path):
    source = indexed_layout(8) + f'''
    define i64 @compute(i64 %bits, i16 %index) {{
      %base = inttoptr i64 %bits to ptr
      %p = getelementptr {flags} i8, ptr %base, i16 %index
      %result = ptrtoint ptr %p to i64
      ret i64 %result
    }}'''
    upper = 0x12345678abcdef00
    with font(tmp_path, source, optimize=True, pointer_model='virtual') as machine:
        assert machine.invoke(upper | valid[0], valid[1]) == upper | expected
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(upper | invalid[0], invalid[1])


def test_narrow_gep_inbounds_and_constant_vector_table(tmp_path):
    source = indexed_layout(8) + '''
    @data = constant [4 x i8] c"abcd"
    @table = constant <2 x ptr> getelementptr (i8, ptr @data, <2 x i16> <i16 256, i16 258>)
    define i8 @compute(i1 %lane, i16 %index) {
      %vector = load <2 x ptr>, ptr @table
      %base = extractelement <2 x ptr> %vector, i1 %lane
      %p = getelementptr inbounds i8, ptr %base, i16 %index
      %result = load i8, ptr %p
      ret i8 %result
    }'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0, 0) == ord('a')
        assert machine.invoke(1, 0) == ord('c')
        assert machine.invoke(1, 0xffff) == ord('b')
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(1, 256)


@pytest.mark.parametrize('vector', [False, True])
def test_ptrmask_clears_only_index_bits(vector, tmp_path):
    if vector:
        body = '''
        declare <2 x ptr> @llvm.ptrmask.v2p0.v2i16(<2 x ptr>, <2 x i16>)
        define i64 @compute(i64 %bits, i16 %mask) {
          %p = inttoptr i64 %bits to ptr
          %pointers = insertelement <2 x ptr> poison, ptr %p, i32 1
          %masks = insertelement <2 x i16> poison, i16 %mask, i32 1
          %masked = call <2 x ptr> @llvm.ptrmask.v2p0.v2i16(<2 x ptr> %pointers, <2 x i16> %masks)
          %selected = extractelement <2 x ptr> %masked, i32 1
          %result = ptrtoint ptr %selected to i64
          ret i64 %result
        }'''
    else:
        body = '''
        declare ptr @llvm.ptrmask.p0.i16(ptr, i16)
        define i64 @compute(i64 %bits, i16 %mask) {
          %p = inttoptr i64 %bits to ptr
          %masked = call ptr @llvm.ptrmask.p0.i16(ptr %p, i16 %mask)
          %result = ptrtoint ptr %masked to i64
          ret i64 %result
        }'''
    with font(tmp_path, indexed_layout(16) + body, optimize=True, pointer_model='virtual') as machine:
        assert machine.invoke(0x12345678abcdef37, 0x3ff0) == 0x12345678abcd2f30
        assert machine.invoke(0xfedcba981234ffff, 0) == 0xfedcba9812340000


def test_narrow_ptrmask_preserves_allocation_authority(tmp_path):
    source = indexed_layout(8) + '''
    @data = constant [2 x i8] c"AB"
    declare ptr @llvm.ptrmask.p0.i8(ptr, i8)
    define i8 @compute(i8 %mask) {
      %tagged = getelementptr i8, ptr @data, i8 1
      %p = call ptr @llvm.ptrmask.p0.i8(ptr %tagged, i8 %mask)
      %result = load i8, ptr %p
      ret i8 %result
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(254) == ord('A')
        assert machine.invoke(255) == ord('B')


@pytest.mark.skipif(llvm.llvm_version_info < (22,), reason='ptrtoaddr requires LLVM 22')
def test_ptrtoaddr_uses_index_width_and_drops_authority(tmp_path):
    source = indexed_layout(32) + '''
    @data = global [2 x i8] c"AB"
    define i64 @compute(i2 %mode, i64 %high) {
      %p = getelementptr i8, ptr @data, i32 1
      %low = ptrtoaddr ptr %p to i32
      %low64 = zext i32 %low to i64
      switch i2 %mode, label %attempt [i2 0, label %measure i2 1, label %extract]
    attempt:
      %upper = and i64 %high, -4294967296
      %bits = or i64 %upper, %low64
      %raw = inttoptr i64 %bits to ptr
      %value = load i8, ptr %raw
      %result = zext i8 %value to i64
      ret i64 %result
    measure:
      %address = ptrtoint ptr %p to i64
      ret i64 %address
    extract:
      ret i64 %low64
    }'''
    with font(tmp_path, source, optimize=True, pointer_model='virtual') as machine:
        address = machine.invoke(0, 0)
        assert machine.invoke(1, 0) == address & 0xffffffff == 1
        assert address >> 32
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(2, address)


@pytest.mark.parametrize('operation', ['matrix', 'vp', 'relative', 'masked'])
def test_intrinsic_pointer_arithmetic_uses_narrow_indices(operation, tmp_path):
    source = indexed_layout(8) + {
        'matrix': '''
            @data = constant [8 x i8] c"ABCDEFGH"
            declare <4 x i8> @llvm.matrix.column.major.load.v4i8.i64(ptr, i64, i1 immarg, i32 immarg, i32 immarg)
            define <4 x i8> @compute(i64 %stride) {
              %value = call <4 x i8> @llvm.matrix.column.major.load.v4i8.i64(ptr @data, i64 %stride,
                  i1 false, i32 2, i32 2)
              ret <4 x i8> %value
            }''',
        'vp': '''
            @data = constant [8 x i8] c"ABCDEFGH"
            declare <4 x i8> @llvm.experimental.vp.strided.load.v4i8.p0.i64(ptr, i64, <4 x i1>, i32)
            define <4 x i8> @compute(i64 %stride) {
              %value = call <4 x i8> @llvm.experimental.vp.strided.load.v4i8.p0.i64(ptr @data, i64 %stride,
                  <4 x i1> <i1 true, i1 true, i1 true, i1 true>, i32 4)
              ret <4 x i8> %value
            }''',
        'relative': r'''
            @data = constant [8 x i8] c"ABCD\01\01\00\00", align 4
            declare ptr @llvm.load.relative.i64(ptr, i64)
            define i8 @compute(i64 %offset) {
              %p = call ptr @llvm.load.relative.i64(ptr @data, i64 %offset)
              %value = load i8, ptr %p
              ret i8 %value
            }''',
        'masked': '''
            @data = constant [8 x i8] c"ABCDEFGH"
            declare <2 x i8> @llvm.masked.load.v2i8.p0(ptr, i32 immarg, <2 x i1>, <2 x i8>)
            define <2 x i8> @compute(i64 %offset) {
              %p = getelementptr i8, ptr @data, i64 %offset
              %value = call <2 x i8> @llvm.masked.load.v2i8.p0(ptr %p, i32 1,
                  <2 x i1> <i1 false, i1 true>, <2 x i8> zeroinitializer)
              ret <2 x i8> %value
            }''',
    }[operation]
    args, expected = {
        'matrix': (258, tuple(b'ABCD')),
        'vp': (258, tuple(b'ACEG')),
        'relative': (260, ord('B')),
        'masked': (255, (0, ord('A'))),
    }[operation]
    with font(tmp_path, source) as machine:
        assert machine.invoke(args) == expected


def test_allocations_respect_the_signed_index_extent():
    limits = Limits(max_memory_bytes=128, max_dynamic_alloca_bytes=128, max_heap_alloc_bytes=128)
    source = indexed_layout(8) + '''
    define i8 @compute() {
      %p = alloca [128 x i8]
      store i8 7, ptr %p
      ret i8 7
    }'''
    with pytest.raises(ResourceLimit, match='signed pointer index range'):
        compile_ir(source, limits=limits)
    source = indexed_layout(8) + '''
    define i8 @compute(i8 %n) {
      %p = alloca i8, i8 %n
      store i8 7, ptr %p
      %value = load i8, ptr %p
      ret i8 %value
    }'''
    program = compile_ir(source, limits=limits)
    assert evaluate(program, [127]) == ((7,), set())
    assert 'limit.dynamic_alloca_bytes' in evaluate(program, [128])[1]
    source = indexed_layout(8) + '''
    declare ptr @malloc(i64)
    define i1 @compute(i8 %n) {
      %size = zext i8 %n to i64
      %p = call ptr @malloc(i64 %size)
      %result = icmp ne ptr %p, null
      ret i1 %result
    }'''
    program = compile_ir(source, limits=limits)
    assert evaluate(program, [127]) == ((1,), set())
    assert 'limit.heap_alloc_bytes' in evaluate(program, [128])[1]
