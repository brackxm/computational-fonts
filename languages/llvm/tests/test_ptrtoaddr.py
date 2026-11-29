# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""LLVM address-only conversion in the virtual pointer model."""

import shutil
import struct
import subprocess

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_llvm import LLVMError, WasmTrap, compile_ir, font
from llvmfont.compiler import parse


def address_bitcode(source):
    with parse(source) as module:
        return module.as_bitcode()


def clang_address_bitcode(source):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    result = subprocess.run([clang, '-x', 'ir', '-', '-emit-llvm', '-c', '-o', '-'],
                            input=source.encode(), capture_output=True)
    if result.returncode and b'ptrtoaddr' in result.stderr:
        pytest.skip('Clang LLVM reader lacks ptrtoaddr')
    assert result.returncode == 0, result.stderr.decode()
    return result.stdout


@pytest.mark.parametrize('binary', [False, True])
@pytest.mark.parametrize('optimize', [False, True])
def test_address_bits_match_ptrtoint_without_transferring_authority(binary, optimize, tmp_path):
    source = '''
    @data = global [2 x i32] [i32 11, i32 31]
    define i32 @compute(i1 %authority, i1 %second) {
        %index = zext i1 %second to i64
        %pointer = getelementptr [2 x i32], ptr @data, i64 0, i64 %index
        %raw = ptrtoaddr ptr %pointer to i64
        %provenance = ptrtoint ptr %pointer to i64
        %same = icmp eq i64 %raw, %provenance
        %bits = select i1 %authority, i64 %provenance, i64 %raw
        %restored = inttoptr i64 %bits to ptr
        %value = load i32, ptr %restored
        %result = select i1 %same, i32 %value, i32 0
        ret i32 %result
    }'''
    with font(tmp_path, address_bitcode(source) if binary else source, optimize=optimize,
              pointer_model='virtual') as machine:
        assert machine.invoke(1, 0) == 11
        assert machine.invoke(1, 1) == 31
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(0, 1)


@pytest.mark.parametrize('optimize', [False, True])
@pytest.mark.skipif(llvm.llvm_version_info < (22,), reason='ptrtoaddr constant expressions require LLVM 22')
def test_address_constant_expression_through_global_memory_has_no_provenance(optimize, tmp_path):
    source = '''
    @values = global [2 x i8] [i8 26, i8 42]
    @raw = constant i64 ptrtoaddr (ptr getelementptr (i8, ptr @values, i64 1) to i64)
    @carrying = constant i64 ptrtoint (ptr getelementptr (i8, ptr @values, i64 1) to i64)
    define i8 @compute(i1 %authority) {
        %slot = select i1 %authority, ptr @carrying, ptr @raw
        %bits = load i64, ptr %slot
        %pointer = inttoptr i64 %bits to ptr
        %value = load i8, ptr %pointer
        ret i8 %value
    }'''
    with font(tmp_path, bitcode(source), optimize=optimize, pointer_model='virtual') as machine:
        assert machine.invoke(1) == 42
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(0)


@pytest.mark.parametrize('as_bitcode', [False, True])
def test_vector_addresses_keep_poison_in_the_original_lane(as_bitcode, tmp_path):
    source = '''
    @value = global i32 7
    define i1 @compute(i1 %take_poison, i1 %take_null) {
        %valid = select i1 %take_null, ptr null, ptr @value
        %vector = insertelement <2 x ptr> poison, ptr %valid, i64 0
        %bits = ptrtoaddr <2 x ptr> %vector to <2 x i64>
        %index = zext i1 %take_poison to i32
        %lane = extractelement <2 x i64> %bits, i32 %index
        %nonnull = icmp ne i64 %lane, 0
        ret i1 %nonnull
    }'''
    with pytest.raises(LLVMError, match='use --pointer-model virtual'):
        compile_ir(source)
    with font(tmp_path, address_bitcode(source) if as_bitcode else source, optimize=True,
              pointer_model='virtual') as machine:
        assert machine.invoke(0, 0) == 1
        assert machine.invoke(0, 1) == 0
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1, 0)


@pytest.mark.parametrize('wrapped', [False, True])
def test_clang_address_casts_keep_distinct_provenance(wrapped, tmp_path):
    source = '''
    source_filename = "ptrtoaddr"
    @value = global i8 42
    define i8 @compute(i1 %authority, i1 %nonnull) {
    entry:
      br label %source
    cast:
      %"ptrtoaddr" = ptrtoint ptr %p to i64
      %raw = ptrtoaddr ptr %p to i64
      %bits = select i1 %authority, i64 %"ptrtoaddr", i64 %raw
      %pointer = inttoptr i64 %bits to ptr
      %value = load i8, ptr %pointer
      ret i8 %value
    source:
      %p = select i1 %nonnull, ptr @value, ptr null
      br label %cast
    }'''
    data = clang_address_bitcode(source)
    if wrapped:
        data = struct.pack('<IIIII', 0x0B17C0DE, 0, 20, len(data), 0) + data
    with font(tmp_path, data, optimize=True, pointer_model='virtual') as machine:
        assert machine.invoke(1, 1) == 42
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(0, 1)


@pytest.mark.skipif(llvm.llvm_version_info >= (22,), reason='checks the older reader diagnostic')
@pytest.mark.parametrize('location', ['global', 'instruction'])
def test_older_reader_rejects_llvm22_address_constants_before_they_become_poison(location):
    source = '@value = global i8 42\n'
    if location == 'global':
        source += '''@bits = global i64 ptrtoaddr (ptr @value to i64)
        define i64 @compute() {
            %result = load i64, ptr @bits
            ret i64 %result
        }'''
    else:
        source += 'define i64 @compute() { ret i64 ptrtoaddr (ptr @value to i64) }'
    with pytest.raises(LLVMError, match='ptrtoaddr constant expressions require the LLVM 22 reader'):
        compile_ir(source, pointer_model='virtual')
    with pytest.raises(LLVMError, match='ptrtoaddr constant expressions require the LLVM 22 reader'):
        compile_ir(clang_address_bitcode(source), pointer_model='virtual')


def test_address_cast_rejects_integer_width_different_from_index_width():
    source = '''target datalayout = "e-p:64:64:64:32"
    @value = global i8 42
    define i64 @compute() {
        %bits = ptrtoaddr ptr @value to i64
        ret i64 %bits
    }'''
    with pytest.raises(LLVMError, match='ptrtoaddr'):
        compile_ir(source, pointer_model='virtual')
    with pytest.raises(LLVMError, match='[pP]tr[Tt]o[Aa]ddr'):
        parse(source + '\ndefine i32 @entry() { ret i32 0 }')


def test_address_cast_with_inferred_32bit_layout(tmp_path):
    source = '''
    target triple = "i386-unknown-linux-gnu"
    @value = global i8 42
    define i1 @compute(i1 %nonnull) {
      %p = select i1 %nonnull, ptr @value, ptr null
      %bits = ptrtoaddr ptr %p to i64
      %result = icmp ne i64 %bits, 0
      ret i1 %result
    }'''
    with font(tmp_path, source, optimize=True, pointer_model='virtual') as machine:
        assert machine.invoke(1) == 1
        assert machine.invoke(0) == 0
