# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Bounded dynamic stack objects and save/restore, with native references."""
import ctypes
import itertools
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font, evaluate
from test_bits_hints import native, bitcode
from llvmfont import compile_ir, Limits, LLVMError
from fontcircuit.runtime import WasmTrap, ExecutionBoundExceeded
from fontcircuit.gsub.circuit import ResourceLimit


@pytest.mark.parametrize('width',[8,16,32,64])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_dynamic_alloca_scalar_extent_native(width,binary,optimize,tmp_path):
    source = f'''define i{width} @f(i8 %count,i{width} %value){{
 %p=alloca i{width},i8 %count
 %last=sub i8 %count,1
 %q=getelementptr inbounds i{width},ptr %p,i8 %last
 store i{width} %value,ptr %q
 %r=load i{width},ptr %q
 ret i{width} %r}}'''
    cap = 16//(width//8)
    rng = random.Random(width)
    with native(source,width,[8,width]) as reference, font(
            tmp_path,bitcode(source) if binary else source,optimize=optimize) as machine:
        for count in range(1,cap+1):
            for value in [0,(1<<width)-1,rng.getrandbits(width)]:
                assert machine.invoke(count,value)==reference(count,value)&((1<<width)-1)
        if not optimize:
            with pytest.raises(ExecutionBoundExceeded,match='dynamic_alloca_bytes'):
                machine.invoke(cap+1,7)
            with pytest.raises(WasmTrap,match='invalid_memory'):
                machine.invoke(0,7)


@pytest.mark.parametrize('width',[1,8,16,32,64])
def test_count_width_zero_and_capacity_native(width,tmp_path):
    source = f'''define i1 @f(i{width} %count){{
 %p=alloca i8,i{width} %count
 %q=getelementptr inbounds i8,ptr %p,i{width} 0
 %r=icmp eq ptr %p,%q
 ret i1 %r}}'''
    cap = min(16,(1<<width)-1)
    with native(source,1,[width]) as reference, font(tmp_path,source) as machine:
        for count in range(cap+1): assert machine.invoke(count)==reference(count)&1==1
        if width>1:
            with pytest.raises(ExecutionBoundExceeded,match='dynamic_alloca_bytes'): machine.invoke(17)


def test_dynamic_array_aggregate_pointer_and_copy_native(tmp_path):
    source = '''%Row=type {i8,ptr,i16}
@value=global i16 1234
declare void @llvm.memcpy.p0.p0.i64(ptr,ptr,i64,i1)
define i16 @f(i8 %count,i16 %value){
 %a=alloca %Row,i8 %count
 %b=alloca %Row,i8 %count
 %v=getelementptr %Row,ptr %a,i64 0,i32 2
 store i16 %value,ptr %v
 %p=getelementptr %Row,ptr %a,i64 0,i32 1
 store ptr @value,ptr %p
 %wide=zext i8 %count to i64
 %bytes=mul i64 %wide,24
 call void @llvm.memcpy.p0.p0.i64(ptr %b,ptr %a,i64 %bytes,i1 false)
 %q=getelementptr %Row,ptr %b,i64 0,i32 1
 %address=load ptr,ptr %q
 %x=load i16,ptr %address
 %w=getelementptr %Row,ptr %b,i64 0,i32 2
 %y=load i16,ptr %w
 %r=xor i16 %x,%y
 ret i16 %r}'''
    options = Limits(max_memory_bytes=128,max_dynamic_alloca_bytes=48)
    with native(source,16,[8,16]) as reference, font(tmp_path,source,limits=options) as machine:
        for count,value in itertools.product([1,2],[0,1,0xffff,1234]):
            assert machine.invoke(count,value)==reference(count,value)
        with pytest.raises(ExecutionBoundExceeded,match='dynamic_alloca_bytes'): machine.invoke(3,1)


@pytest.mark.parametrize('operation',['load','memset','deref','inbounds'])
def test_logical_extent_guards_reserved_capacity(operation,tmp_path):
    declarations = 'declare void @llvm.memset.p0.i64(ptr,i8,i64,i1)\n'
    if operation=='deref': declarations += 'define i8 @read(ptr dereferenceable(4) %p){ret i8 7}\n'
    body = {
        'load':'%p=getelementptr i8,ptr %a,i64 3\n%r=load i8,ptr %p\nret i8 %r',
        'memset':'call void @llvm.memset.p0.i64(ptr %a,i8 42,i64 4,i1 false)\nret i8 7',
        'deref':'%r=call i8 @read(ptr %a)\nret i8 %r',
        'inbounds':'%p=getelementptr inbounds i8,ptr %a,i64 4\n%r=icmp eq ptr %p,%a\n%v=zext i1 %r to i8\nret i8 %v',
    }[operation]
    source = declarations+'define i8 @f(i8 %count){%a=alloca i8,i8 %count\n'+body+'}'
    with font(tmp_path,source,function='f') as machine:
        assert machine.invoke(4)==({'load':0,'memset':7,'deref':7,'inbounds':0}[operation])
        with pytest.raises(WasmTrap,match={
                'load':'invalid_memory','memset':'invalid_memory',
                'deref':'undefined_behavior','inbounds':'poison_result'}[operation]):
            machine.invoke(3)


def test_dynamic_alloca_and_restore_are_predicated(tmp_path):
    source = '''define i8 @f(i1 %take,i8 %count){
 br i1 %take,label %yes,label %no
yes:
 %a=alloca i8,i8 %count
 store i8 42,ptr %a
 ret i8 42
no: ret i8 7}'''
    with native(source,8,[1,8]) as reference, font(tmp_path,source) as machine:
        assert machine.invoke(0,255)==reference(0,255)==7
        assert machine.invoke(1,1)==reference(1,1)==42
        with pytest.raises(ExecutionBoundExceeded): machine.invoke(1,255)
    source = source.replace('i8 %count\n store','i8 poison\n store')
    with font(tmp_path,source) as machine:
        assert machine.invoke(0,1)==7
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1,1)


@pytest.mark.parametrize('binary',[False,True])
def test_stack_save_pointer_memory_and_nested_restoration_native(binary,tmp_path):
    source = '''declare ptr @llvm.stacksave.p0()
declare void @llvm.stackrestore.p0(ptr)
define i8 @f(i8 %count,i8 %value){
 %slot=alloca ptr
 %outer=call ptr @llvm.stacksave.p0()
 store ptr %outer,ptr %slot
 %a=alloca i8,i8 %count
 store i8 %value,ptr %a
 %inner=call ptr @llvm.stacksave.p0()
 %b=alloca i8,i8 %count
 store i8 5,ptr %b
 %x=load i8,ptr %b
 call void @llvm.stackrestore.p0(ptr %inner)
 %y=load i8,ptr %a
 %r=add i8 %x,%y
 %saved=load ptr,ptr %slot
 call void @llvm.stackrestore.p0(ptr %saved)
 ret i8 %r}'''
    with native(source,8,[8,8]) as reference, font(tmp_path,bitcode(source) if binary else source) as machine:
        for count,value in itertools.product([1,4,16],[0,100,255]):
            assert machine.invoke(count,value)==reference(count,value)


@pytest.mark.parametrize('select',[False,True])
def test_selected_stack_tokens_keep_the_right_objects(select,tmp_path):
    source = '''declare ptr @llvm.stacksave.p0()
declare void @llvm.stackrestore.p0(ptr)
define i8 @f(i1 %keep,i8 %count){
 %outer=call ptr @llvm.stacksave.p0()
 %a=alloca i8,i8 %count
 store i8 42,ptr %a
 %inner=call ptr @llvm.stacksave.p0()
 %s=select i1 %keep,ptr %inner,ptr %outer
 call void @llvm.stackrestore.p0(ptr %s)
 %v=load i8,ptr %a
 ret i8 %v}'''
    if not select:
        source = source.replace('%s=select i1 %keep,ptr %inner,ptr %outer',
            'br i1 %keep,label %yes,label %no\nyes: br label %join\nno: br label %join\njoin: %s=phi ptr [%inner,%yes],[%outer,%no]')
    with native(source,8,[1,8]) as reference, font(tmp_path,source) as machine:
        assert machine.invoke(1,4)==reference(1,4)==42
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(0,4)


@pytest.mark.parametrize('sized,diagnostic', [(True,'invalid_memory'), (False,'poison_result')])
def test_stack_restore_does_not_restore_lifetime_ended_contents(sized,diagnostic,tmp_path):
    source = '''declare ptr @llvm.stacksave.p0()
declare void @llvm.stackrestore.p0(ptr)
declare void @llvm.lifetime.start.p0(i64,ptr)
declare void @llvm.lifetime.end.p0(i64,ptr)
define i8 @f(){
 %a=alloca i8
 call void @llvm.lifetime.start.p0(i64 1,ptr %a)
 store i8 42,ptr %a
 %s=call ptr @llvm.stacksave.p0()
 call void @llvm.lifetime.end.p0(i64 1,ptr %a)
 call void @llvm.stackrestore.p0(ptr %s)
 %v=load i8,ptr %a
 ret i8 %v}'''
    if not sized:
        source = source.replace('(i64,ptr)','(ptr)').replace('(i64 1,ptr','(ptr')
    with font(tmp_path,source) as machine:
        with pytest.raises(WasmTrap,match=diagnostic): machine.invoke()


@pytest.mark.parametrize('target',['null','poison','foreign','popped'])
def test_invalid_stack_restore_states(target,tmp_path):
    prefix = '''declare ptr @llvm.stacksave.p0()
declare void @llvm.stackrestore.p0(ptr)
define ptr @foreign(){%s=call ptr @llvm.stacksave.p0()
ret ptr %s}
'''
    body = {
        'null':'call void @llvm.stackrestore.p0(ptr null)',
        'poison':'call void @llvm.stackrestore.p0(ptr poison)',
        'foreign':'%s=call ptr @foreign()\ncall void @llvm.stackrestore.p0(ptr %s)',
        'popped':'''%outer=call ptr @llvm.stacksave.p0()
%a=alloca i8,i8 %count
%inner=call ptr @llvm.stacksave.p0()
call void @llvm.stackrestore.p0(ptr %outer)
call void @llvm.stackrestore.p0(ptr %inner)''',
    }[target]
    with font(tmp_path,prefix+'define i8 @f(i8 %count){'+body+'\nret i8 7}',function='f') as machine:
        with pytest.raises(WasmTrap,match='invalid_stack_restore'): machine.invoke(1)


def test_stack_tokens_are_not_numeric_pointer_values(tmp_path):
    source = '''declare ptr @llvm.stacksave.p0()
define i1 @f(){%s=call ptr @llvm.stacksave.p0()
%r=icmp eq ptr %s,null
ret i1 %r}'''
    with font(tmp_path,source) as machine:
        with pytest.raises(WasmTrap,match='stack_token_as_pointer'): machine.invoke()


def test_dynamic_alloca_loop_with_restoration_native(tmp_path):
    source = '''declare ptr @llvm.stacksave.p0()
declare void @llvm.stackrestore.p0(ptr)
define i8 @f(i8 %iterations,i8 %count){
 br label %loop
loop:
 %i=phi i8 [0,%0],[%next,%loop]
 %sum=phi i8 [0,%0],[%total,%loop]
 %s=call ptr @llvm.stacksave.p0()
 %a=alloca i8,i8 %count
 store i8 %i,ptr %a
 %v=load i8,ptr %a
 %total=add i8 %sum,%v
 call void @llvm.stackrestore.p0(ptr %s)
 %next=add i8 %i,1
 %more=icmp ult i8 %next,%iterations
 br i1 %more,label %loop,label %exit
exit: ret i8 %total}'''
    options = Limits(max_steps=8,max_memory_bytes=128,max_dynamic_alloca_bytes=4)
    with native(source,8,[8,8]) as reference, font(tmp_path,source,limits=options) as machine:
        for iterations,count in itertools.product([1,2,3,4],[1,4]):
            assert machine.invoke(iterations,count)==reference(iterations,count)


@pytest.mark.parametrize('value',[0,-1,4097,True])
def test_dynamic_allocation_limit_validation(value):
    with pytest.raises(LLVMError,match='max_dynamic_alloca_bytes'):
        Limits(max_dynamic_alloca_bytes=value)


def test_dynamic_allocation_compile_time_bank_and_lifetime_limits():
    source = 'define i8 @f(i8 %count){%a=alloca i8,i8 %count\nret i8 7}'
    with pytest.raises(ResourceLimit): compile_ir(source,limits=Limits(max_memory_bytes=8,max_dynamic_alloca_bytes=16))
    source = '''declare void @llvm.lifetime.start.p0(i64,ptr)
define i8 @f(i8 %count){%a=alloca i8,i8 %count
call void @llvm.lifetime.start.p0(i64 -1,ptr %a)
ret i8 7}'''
    program = compile_ir(source)
    assert evaluate(program,[1])==((7,),set())
    assert program.metadata['dynamic_lifetime_model']=='whole-object-bounded-stack-v1'


@pytest.mark.parametrize('level',['0','1'])
@pytest.mark.parametrize('binary',[False,True])
def test_clang_vla_programs_against_native(level,binary,tmp_path):
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    src = HERE/'examples/vla.c'
    base = [compiler,'-O'+level,'-fno-vectorize','-fno-slp-vectorize',str(src)]
    library_path=tmp_path/'vla.dylib'
    subprocess.run(base+['-shared','-fPIC','-o',str(library_path)],check=True,capture_output=True)
    path=tmp_path/('vla.bc' if binary else 'vla.ll')
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    with (llvm.parse_bitcode(path.read_bytes()) if binary else llvm.parse_assembly(path.read_text())) as module:
        spelling=str(module)
    assert 'alloca i32, i64 %' in spelling
    if level=='0': assert 'llvm.stacksave.p0' in spelling and 'llvm.stackrestore.p0' in spelling
    library=ctypes.CDLL(str(library_path))
    rng=random.Random(41)
    cases=list(itertools.product(range(4),[0,100,0xffffffff]))
    cases += [tuple(rng.getrandbits(32) for _ in range(2)) for _ in range(30)]
    for function in ['vla_last','vla_scoped']:
        reference=getattr(library,function)
        reference.argtypes=[ctypes.c_uint32]*2; reference.restype=ctypes.c_uint32
        with font(tmp_path,path,function=function,limits=Limits(max_memory_bytes=128)) as machine:
            for count,value in cases: assert machine.invoke(count,value)==reference(count,value)


def test_nonentry_constant_alloca_uses_stack_restore(tmp_path):
    source = '''declare ptr @llvm.stacksave.p0()
declare void @llvm.stackrestore.p0(ptr)
define i8 @f(i1 %take,i1 %restore){
 %s=call ptr @llvm.stacksave.p0()
 br i1 %take,label %yes,label %no
yes:
 %p=alloca i8
 store i8 42,ptr %p
 br i1 %restore,label %pop,label %keep
pop:
 call void @llvm.stackrestore.p0(ptr %s)
 br label %join
keep: br label %join
join:
 %r=load i8,ptr %p
 ret i8 %r
no: ret i8 7}'''
    with native(source,8,[1,1]) as reference, font(tmp_path,source) as machine:
        for take,restore in [(0,0),(0,1),(1,0)]:
            assert machine.invoke(take,restore)==reference(take,restore)
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(1,1)


def test_restore_preserves_writes_to_earlier_objects_native(tmp_path):
    source = '''declare ptr @llvm.stacksave.p0()
declare void @llvm.stackrestore.p0(ptr)
define i8 @f(i8 %count){
 %a=alloca i8
 store i8 1,ptr %a
 %s=call ptr @llvm.stacksave.p0()
 %b=alloca i8,i8 %count
 store i8 42,ptr %a
 call void @llvm.stackrestore.p0(ptr %s)
 %r=load i8,ptr %a
 ret i8 %r}'''
    with native(source,8,[8]) as reference, font(tmp_path,source) as machine:
        for count in range(17): assert machine.invoke(count)==reference(count)==42


def test_invalid_restore_in_an_untaken_branch_native(tmp_path):
    source = '''declare void @llvm.stackrestore.p0(ptr)
define i8 @f(i1 %take){
 br i1 %take,label %bad,label %good
bad: call void @llvm.stackrestore.p0(ptr null)
 ret i8 8
good: ret i8 7}'''
    with native(source,8,[1]) as reference, font(tmp_path,source) as machine:
        assert machine.invoke(0)==reference(0)==7
        with pytest.raises(WasmTrap,match='invalid_stack_restore'): machine.invoke(1)


def test_wide_count_multiplication_cannot_bypass_the_cap(tmp_path):
    source = 'define i8 @f(i64 %count){%p=alloca i64,i64 %count\nret i8 7}'
    with native(source,8,[64]) as reference, font(tmp_path,source) as machine:
        for count in [0,1,2]: assert machine.invoke(count)==reference(count)==7
        for count in [3,1<<61,1<<63,(1<<64)-1]:
            with pytest.raises(ExecutionBoundExceeded,match='dynamic_alloca_bytes'): machine.invoke(count)
