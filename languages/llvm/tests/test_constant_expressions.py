# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Symbolic constant expressions that survive LLVM's reader."""

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_llvm import WasmTrap, font


@pytest.mark.parametrize('endian,lane',[('e',0),('E',1)])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_symbolic_vector_extract_and_shuffle_preserve_pointer_origins(tmp_path,endian,lane,binary,optimize):
    bits='''<2 x i64> bitcast (i128 ptrtoint (
        ptr getelementptr ([2 x i32], ptr @data, i32 0, i32 1) to i128) to <2 x i64>)'''
    source=f'''target datalayout = "{endian}-p:64:64"
    @data = global [2 x i32] [i32 17, i32 91]
    @vector = constant <2 x i64> shufflevector ({bits}, <2 x i64> <i64 13, i64 17>,
                                               <2 x i32> <i32 {lane}, i32 2>)
    @pointer = constant ptr extractelement (<2 x ptr> inttoptr ({bits} to <2 x ptr>), i32 {lane})

    define {{ i32, i32, i64 }} @compute(i32 %x) {{
      %cell = getelementptr [2 x i32], ptr @data, i32 0, i32 1
      store i32 %x, ptr %cell
      %vector = load <2 x i64>, ptr @vector
      %encoded = extractelement <2 x i64> %vector, i32 0
      %decoded = inttoptr i64 %encoded to ptr
      %left = load i32, ptr %decoded
      %pointer = load ptr, ptr @pointer
      %right = load i32, ptr %pointer
      %last = extractelement <2 x i64> %vector, i32 1
      %r0 = insertvalue {{ i32, i32, i64 }} poison, i32 %left, 0
      %r1 = insertvalue {{ i32, i32, i64 }} %r0, i32 %right, 1
      %r2 = insertvalue {{ i32, i32, i64 }} %r1, i64 %last, 2
      ret {{ i32, i32, i64 }} %r2
    }}'''
    with llvm.parse_assembly(source) as module:
        assert 'extractelement' in str(module.get_global_variable('vector'))
    with font(tmp_path,bitcode(source) if binary else source,optimize=optimize,pointer_model='virtual') as machine:
        for value in (0,42,0xffffffff):
            assert machine.invoke(value)==(value,value,13)


def test_symbolic_vector_indices_choose_lanes_and_produce_poison(tmp_path):
    source='''@selector = global [2 x i8] zeroinitializer
    @data = global i32 91
    @table = constant <2 x ptr> insertelement (<2 x ptr> zeroinitializer, ptr @data,
        i8 ptrtoint (ptr getelementptr ([2 x i8], ptr @selector, i32 0, i32 1) to i8))
    @outside = constant ptr extractelement (<2 x ptr> <ptr @data, ptr null>,
        i8 add (i8 ptrtoint (ptr @selector to i8), i8 2))

    define i32 @compute(i1 %use_outside) {
      br i1 %use_outside, label %outside, label %inside
    inside:
      %table = load <2 x ptr>, ptr @table
      %cell = extractelement <2 x ptr> %table, i32 1
      %value = load i32, ptr %cell
      ret i32 %value
    outside:
      %pointer = load ptr, ptr @outside
      %null = icmp eq ptr %pointer, null
      %converted = zext i1 %null to i32
      ret i32 %converted
    }'''
    with llvm.parse_assembly(source) as module:
        assert 'insertelement' in str(module.get_global_variable('table'))
        assert 'extractelement' in str(module.get_global_variable('outside'))
    with font(tmp_path,bitcode(source),pointer_model='virtual') as machine:
        assert machine.invoke(0)==91
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(1)


@pytest.mark.parametrize('overflow',[
    'add nuw (i64 ptrtoint (ptr @data to i64), i64 -1)',
    'add nsw (i64 ptrtoint (ptr @data to i64), i64 9223372036854775807)',
    'sub nuw (i64 0, i64 ptrtoint (ptr @data to i64))',
])
def test_symbolic_constant_arithmetic_honors_no_wrap(tmp_path,overflow):
    source=f'''@data = global [2 x i32] [i32 17, i32 91]
    @valid = constant i64 add nuw nsw (i64 ptrtoint (ptr @data to i64), i64 4)
    @overflow = constant i64 {overflow}
    define i32 @compute(i1 %use_overflow) {{
      %bits = load i64, ptr @valid
      %pointer = inttoptr i64 %bits to ptr
      %value = load i32, ptr %pointer
      %overflow = load i64, ptr @overflow
      %truncated = trunc i64 %overflow to i32
      %chosen = select i1 %use_overflow, i32 %truncated, i32 %value
      ret i32 %chosen
    }}'''
    with font(tmp_path,source,pointer_model='virtual') as machine:
        assert machine.invoke(0)==91
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(1)


def test_legacy_symbolic_multiply_constant(tmp_path):
    source='''@data = global i8 7
    @double = constant i64 mul nsw (i64 ptrtoint (ptr @data to i64), i64 2)
    define i64 @compute() {
      %expected = ptrtoint ptr @data to i64
      %double = load i64, ptr @double
      %first = sub i64 %double, %expected
      %difference = sub i64 %first, %expected
      ret i64 %difference
    }'''
    try:
        source=bitcode(source)
    except RuntimeError as error:
        if 'mul constexprs are no longer supported' not in str(error): raise
        pytest.skip('LLVM reader removed the mul constant expression')
    with font(tmp_path,source,pointer_model='virtual') as machine:
        assert machine.invoke()==0


def test_nested_constant_flags_apply_only_to_their_own_operation(tmp_path):
    source='''@data = global i32 91
    define { i64, i32 } @compute() {
      %base = ptrtoint ptr @data to i64
      %wrapped = add i64 -1, add nuw (i64 ptrtoint (ptr @data to i64), i64 1)
      %difference = sub i64 %wrapped, %base
      %advanced = trunc i64 add nuw nsw (i64 ptrtoint (ptr @data to i64), i64 4) to i32
      %low = trunc i64 %base to i32
      %delta = sub i32 %advanced, %low
      %r0 = insertvalue { i64, i32 } poison, i64 %difference, 0
      %r1 = insertvalue { i64, i32 } %r0, i32 %delta, 1
      ret { i64, i32 } %r1
    }'''
    with font(tmp_path,bitcode(source),pointer_model='virtual') as machine:
        assert machine.invoke()==(0,4)
