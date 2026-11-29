# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""LLVM address-only conversion in the virtual pointer model."""

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_llvm import LLVMError, WasmTrap, compile_ir, font


pytestmark = pytest.mark.skipif(llvm.llvm_version_info < (22, 0), reason='ptrtoaddr requires LLVM 22')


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
    with font(tmp_path, bitcode(source) if binary else source, optimize=optimize, pointer_model='virtual') as machine:
        assert machine.invoke(1, 0) == 11
        assert machine.invoke(1, 1) == 31
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(0, 1)


@pytest.mark.parametrize('optimize', [False, True])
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


def test_vector_addresses_keep_poison_in_the_original_lane(tmp_path):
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
    with font(tmp_path, source, optimize=True, pointer_model='virtual') as machine:
        assert machine.invoke(0, 0) == 1
        assert machine.invoke(0, 1) == 0
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1, 0)
