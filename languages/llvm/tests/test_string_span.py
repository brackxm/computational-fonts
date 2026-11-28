# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Bounded libc string spans and set searches in HarfBuzz."""
import random

import pytest

from test_llvm import font
from test_bits_hints import bitcode
from test_vectors import native_vector
from llvmfont import compile_ir, Limits, LLVMError
from fontcircuit.gsub.circuit import ResourceLimit
from fontcircuit.runtime import WasmTrap


OPERATIONS = ('strspn','strcspn','strpbrk')


def string_set_source(name):
    returned = 'ptr' if name=='strpbrk' else 'i64'
    source = f'''declare {returned} @{name}(ptr,ptr)
define i64 @compute(i32 %data,i32 %members) {{
 %source=alloca [5 x i8],align 1
 %set=alloca [5 x i8],align 1
 store [5 x i8] zeroinitializer,ptr %source,align 1
 store [5 x i8] zeroinitializer,ptr %set,align 1
 store i32 %data,ptr %source,align 1
 store i32 %members,ptr %set,align 1
 %result=call {returned} @{name}(ptr %source,ptr %set)
'''
    if returned=='i64': return source+'ret i64 %result\n}'
    return source+''' %found=icmp ne ptr %result,null
 br i1 %found,label %hit,label %miss
miss:
 ret i64 -1
hit:
 %value=load i8,ptr %result
 %byte=zext i8 %value to i64
 %p0=icmp eq ptr %result,%source
 %at1=getelementptr i8,ptr %source,i64 1
 %at2=getelementptr i8,ptr %source,i64 2
 %at3=getelementptr i8,ptr %source,i64 3
 %p1=icmp eq ptr %result,%at1
 %p2=icmp eq ptr %result,%at2
 %p3=icmp eq ptr %result,%at3
 %i0=select i1 %p0,i64 0,i64 -2
 %i1=select i1 %p1,i64 1,i64 %i0
 %i2=select i1 %p2,i64 2,i64 %i1
 %index=select i1 %p3,i64 3,i64 %i2
 %shifted=shl i64 %index,8
 %encoded=or i64 %shifted,%byte
 ret i64 %encoded
}'''


@pytest.mark.parametrize('name',OPERATIONS)
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_string_sets_against_native(name,binary,optimize,tmp_path):
    source = string_set_source(name)
    rng = random.Random(137)
    pairs = [(0,0),(0,0xff),(0x4141,0),(0xff804142,0xff80),
             (0x80008041,0x8080),(0x80804180,0xff0080),(0x80,0x8000),
             (0xffffffff,0xff),(0x804141ff,0xff804141)]
    for _ in range(24):
        data = rng.getrandbits(32)
        pairs.extend([(data,rng.getrandbits(32)),(data,data>>rng.choice((0,8,16,24)))])
    with native_vector(tmp_path,source) as native, font(
            tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for data,members in pairs:
            assert machine.invoke(data,members)==native(data,members)


@pytest.mark.parametrize('name',OPERATIONS)
@pytest.mark.parametrize('tail',['missing','poison'])
def test_source_reads_stop_on_first_result(name,tail,tmp_path):
    returned = 'ptr' if name=='strpbrk' else 'i64'
    allocation = '%source=alloca i8' if tail=='missing' else '''
 %source=alloca [2 x i8]
 %next=getelementptr i8,ptr %source,i64 1
 store i8 poison,ptr %next'''
    result = 'ret i64 %result' if returned=='i64' else '''
 %is_start=icmp eq ptr %result,%source
 %offset=zext i1 %is_start to i64
 ret i64 %offset'''
    source = f'''@set=private constant [3 x i8] [i8 65,i8 0,i8 poison]
declare {returned} @{name}(ptr,ptr)
define i64 @compute(i8 %first) {{
 {allocation}
 store i8 %first,ptr %source
 %result=call {returned} @{name}(ptr %source,ptr @set)
 {result}
}}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==0
        assert machine.invoke(66 if name=='strspn' else 65)==(name=='strpbrk')
        diagnostic = 'invalid_memory' if tail=='missing' else 'unsupported_poison_bytes'
        with pytest.raises(WasmTrap,match=diagnostic): machine.invoke(65 if name=='strspn' else 66)


@pytest.mark.parametrize('members,diagnostic',[('ptr null','invalid_memory'),
                                               ('ptr @unterminated','invalid_memory'),
                                               ('ptr @poisoned','unsupported_poison_bytes')])
def test_invalid_member_strings_trap_only_on_active_call(members,diagnostic,tmp_path):
    source = rf'''@source=private constant [2 x i8] c"A\00"
@unterminated=private constant i8 65
@poisoned=private constant i8 poison
declare i64 @strspn(ptr,ptr)
define i64 @compute(i1 %run) {{
 br i1 %run,label %call,label %skip
call:
 %result=call i64 @strspn(ptr @source,{members})
 ret i64 %result
skip:
 ret i64 42
}}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==42
        with pytest.raises(WasmTrap,match=diagnostic): machine.invoke(1)


def test_indirect_spans_with_interior_pointers(tmp_path):
    source = r'''@source=private constant [6 x i8] c"ABBBZ\00"
@set=private constant [3 x i8] c"AB\00"
declare i64 @strspn(ptr,ptr)
declare i64 @strcspn(ptr,ptr)
define i64 @compute(i1 %select_span) {
 %function=select i1 %select_span,ptr @strspn,ptr @strcspn
 %source=getelementptr i8,ptr @source,i64 1
 %members=getelementptr i8,ptr @set,i64 1
 %result=call i64 %function(ptr %source,ptr %members)
 ret i64 %result
}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==native(0)==0
        assert machine.invoke(1)==native(1)==3


def test_strpbrk_preserves_virtual_pointer_round_trip(tmp_path):
    source = r'''@first=private constant [4 x i8] c"pAX\00"
@second=private constant [4 x i8] c"pBX\00"
@set=private constant [3 x i8] c"AB\00"
declare ptr @strpbrk(ptr,ptr)
define i8 @compute(i1 %first_object,i1 %skip_prefix) {
 %object=select i1 %first_object,ptr @first,ptr @second
 %offset=zext i1 %skip_prefix to i64
 %source=getelementptr i8,ptr %object,i64 %offset
 %result=call ptr @strpbrk(ptr %source,ptr @set)
 %address=ptrtoint ptr %result to i64
 %restored=inttoptr i64 %address to ptr
 %value=load i8,ptr %restored
 ret i8 %value
}'''
    with native_vector(tmp_path,source) as native, font(
            tmp_path,source,function='compute',pointer_model='virtual') as machine:
        for first_object in (0,1):
            for skip_prefix in (0,1):
                assert machine.invoke(first_object,skip_prefix)==native(first_object,skip_prefix)


def test_string_set_scan_budget_counts_membership_probes():
    with pytest.raises(ResourceLimit,match='max_lowered_instructions'):
        compile_ir(string_set_source('strspn'),function='compute',limits=Limits(max_lowered_instructions=25))


def test_string_set_library_uses_standard_signature_and_builtin_contract():
    source = string_set_source('strcspn')
    with pytest.raises(LLVMError,match='standard ccc signature'):
        compile_ir(source.replace('i64','i32'),function='compute')
    with pytest.raises(LLVMError,match='nobuiltin'):
        compile_ir(source.replace('ptr %set)\n','ptr %set) nobuiltin\n'),function='compute')
