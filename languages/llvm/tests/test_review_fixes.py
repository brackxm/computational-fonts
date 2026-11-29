# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Native regressions for compiler review findings."""
import random

import pytest
from llvmlite import binding as llvm

from test_llvm import font
from test_bits_hints import bitcode
from test_vectors import native_vector
from test_masked_memory import encode
from llvmfont import compile_ir, LLVMError


def vector_allocation_bytes(width):
    with llvm.parse_assembly(f'@g=global <2 x i{width}> zeroinitializer') as module:
        with llvm.create_target_data('e-p:64:64-i64:64-n8:16:32:64') as layout:
            return layout.get_abi_size(module.get_global_variable('g').global_value_type)


@pytest.mark.parametrize('width',[24,40,48,56,72,120])
@pytest.mark.parametrize('store',[False,True])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_packed_vector_lane_gep_native(width,store,binary,optimize,tmp_path):
    typ = f'<2 x i{width}>';element = f'i{width}';returned = typ if store else element
    # Clearing all allocation bytes makes even the buggy, padding-stride load
    # defined, so the original mismatch can be compared with native execution.
    source = f'''declare void @llvm.memset.p0.i64(ptr,i8,i64,i1)
define {returned} @compute({element} %a,{element} %b,{element} %value,i32 %index) {{
 %p=alloca {typ},align 16
 call void @llvm.memset.p0.i64(ptr %p,i8 0,i64 {vector_allocation_bytes(width)},i1 false)
 %v0=insertelement {typ} poison,{element} %a,i32 0
 %v1=insertelement {typ} %v0,{element} %b,i32 1
 store {typ} %v1,ptr %p,align 1
 %lane=and i32 %index,1
 %q=getelementptr inbounds {typ},ptr %p,i64 0,i32 %lane
'''
    if store: source += f'store {element} %value,ptr %q,align 1\n%r=load {typ},ptr %p,align 1\n'
    else: source += f'%r=load {element},ptr %q,align 1\n'
    source += f'ret {returned} %r\n}}'
    rng = random.Random(771)
    if optimize:
        program = compile_ir(source,optimize=True)
        assert program.metadata['optimized'] is False
        assert program.metadata['optimization_skipped']=={'reason':'overaligned-vector-gep'}
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for index in (0,1,2,0xffffffff):
            for _ in range(4):
                a,b,value = [rng.getrandbits(width) for _ in range(3)]
                expected = [value,b] if store and index&1==0 else [a,value] if store else [b if index&1 else a]
                packed = encode(expected,width);expected_result = packed[0] if len(packed)==1 else tuple(packed)
                args = encode([a,b,value],width)+[index]
                assert machine.invoke(*args)==native(*args)==expected_result


@pytest.mark.parametrize('binary,optimize',[(False,False),(False,True),(True,False),(True,True)])
def test_nested_array_vector_gep_and_constant_relocations_native(binary,optimize,tmp_path):
    source = '''%S=type {i8,[2 x <3 x i24>]}
@data=constant %S {i8 99,[2 x <3 x i24>] [<3 x i24> <i24 1,i24 2,i24 3>,<3 x i24> <i24 4,i24 5,i24 6>]},align 16
@last=constant ptr getelementptr (%S,ptr @data,i64 0,i32 1,i32 1,i32 2)
define {i24,i24} @compute(i32 %row,i32 %lane) {
 %r=and i32 %row,1
 %l=urem i32 %lane,3
 %p=getelementptr inbounds %S,ptr @data,i64 0,i32 1,i32 %r,i32 %l
 %value=load i24,ptr %p,align 1
 %q=load ptr,ptr @last
 %last=load i24,ptr %q,align 1
 %a=insertvalue {i24,i24} poison,i24 %value,0
 %b=insertvalue {i24,i24} %a,i24 %last,1
 ret {i24,i24} %b}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for row in range(4):
            for lane in range(7): assert machine.invoke(row,lane)==native(row,lane)==(1+(row&1)*3+lane%3,6)


@pytest.mark.parametrize('pointer',[False,True])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_overaligned_vector_lanes_still_use_store_stride_native(pointer,binary,optimize,tmp_path):
    layout = 'e-p:64:128-i16:32-i64:64-n8:16:32:64'
    element = 'ptr' if pointer else 'i16'
    returned = 'i8' if pointer else 'i16'
    typ = '<2 x '+element+'>'
    source = f'target datalayout = "{layout}"\n@a=constant i8 7\n@b=constant i8 11\n'
    source += f'''define {returned} @compute(i32 %index) {{
 %p=alloca {typ},align 16
 store {typ} {'<ptr @a,ptr @b>' if pointer else '<i16 7,i16 11>'},ptr %p,align 1
 %lane=and i32 %index,1
 %q=getelementptr {typ},ptr %p,i64 0,i32 %lane
 %v=load {element},ptr %q,align 1
'''
    if pointer: source += '%r=load i8,ptr %v,align 1\n'
    source += f'ret {returned} '+('%r' if pointer else '%v')+'\n}'
    if optimize:
        assert compile_ir(source,optimize=True).metadata['optimization_skipped']=={'reason':'overaligned-vector-gep'}
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for index in range(4): assert machine.invoke(index)==native(index)==(11 if index&1 else 7)


@pytest.mark.parametrize('width',[1,3,33,65])
@pytest.mark.parametrize('optimize',[False,True])
def test_nonbyte_vector_gep_rejects_before_llvm_optimization(width,optimize):
    source = f'''define i8 @compute(i32 %index) {{
 %p=alloca <4 x i{width}>
 %q=getelementptr <4 x i{width}>,ptr %p,i64 0,i32 %index
 %r=load i8,ptr %q,align 1
 ret i8 %r}}'''
    with pytest.raises(LLVMError,match='vector element GEP requires byte-aligned lanes'):
        compile_ir(source,optimize=optimize)
