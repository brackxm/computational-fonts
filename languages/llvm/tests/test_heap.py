# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Bounded allocation, byte preservation and lifetime checks against native C/LLVM."""
import ctypes
import itertools
import json
import shutil
import subprocess

import pytest

from test_llvm import HERE, font, evaluate
from test_bits_hints import bitcode
from test_vectors import native_vector
from llvmfont import compile_ir, Limits, LLVMError
from fontcircuit.runtime import WasmTrap, ExecutionBoundExceeded
from fontcircuit.gsub.circuit import ResourceLimit
from build_examples import DEMOS, demo_options


DECLS = '''declare ptr @malloc(i64)
declare ptr @calloc(i64,i64)
declare ptr @realloc(ptr,i64)
declare void @free(ptr)
'''


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_heap_escape_resize_and_release_native(binary,optimize,pointer_model,tmp_path):
    source = DECLS+'''define ptr @make(i32 %x){%p=call ptr @malloc(i64 4)
store i32 %x,ptr %p,align 4
ret ptr %p}
define i32 @compute(i32 %x,i1 %grow){
%p=call ptr @make(i32 %x)
%size=select i1 %grow,i64 8,i64 4
%q=call ptr @realloc(ptr %p,i64 %size)
%v=load i32,ptr %q,align 4
call void @free(ptr %q)
ret i32 %v}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,
            function='compute',optimize=optimize,pointer_model=pointer_model) as machine:
        for x,grow in itertools.product([0,42,0xffffffff],[0,1]): assert machine.invoke(x,grow)==native(x,grow)==x
        assert machine.manifest['heap_memory_model']=='bounded-fresh-identities-v1'


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_realloc_preserves_pointer_bytes_native(binary,optimize,pointer_model,tmp_path):
    source = DECLS+'''define i32 @compute(i32 %x){
%a=alloca i32,align 4
store i32 %x,ptr %a
%p=call ptr @malloc(i64 8)
store ptr %a,ptr %p,align 8
%q=call ptr @realloc(ptr %p,i64 16)
%r=load ptr,ptr %q,align 8
%v=load i32,ptr %r
call void @free(ptr %q)
ret i32 %v}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,
            function='compute',optimize=optimize,pointer_model=pointer_model) as machine:
        for x in [0,42,0xffffffff]: assert machine.invoke(x)==native(x)==x


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_calloc_zeroes_complete_runtime_extent_native(binary,optimize,tmp_path):
    source = DECLS+'''define i32 @compute(i32 %n,i32 %x){
%m=and i32 %n,3
%count=add nuw i32 %m,1
%wide=zext i32 %count to i64
%p=call ptr @calloc(i64 %wide,i64 4)
%last=getelementptr i32,ptr %p,i32 %m
store i32 %x,ptr %last,align 4
%a=load i32,ptr %p,align 4
%r=xor i32 %a,%x
call void @free(ptr %p)
ret i32 %r}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,
            function='compute',optimize=optimize) as machine:
        for n,x in itertools.product(range(4),[0,42,0xffffffff]):
            assert machine.invoke(n,x)==native(n,x)==(0 if n==0 else x)


@pytest.mark.parametrize('binary',[False,True])
def test_calloc_full_width_multiplication_overflow_returns_null(binary):
    source = DECLS+'''define i1 @compute(i64 %n,i64 %size){
%p=call ptr @calloc(i64 %n,i64 %size)
%r=icmp eq ptr %p,null
call void @free(ptr %p)
ret i1 %r}'''
    program = compile_ir(bitcode(source) if binary else source,function='compute')
    for n,size in [(0,0),(0,(1<<64)-1),((1<<64)-1,0),(1,1),(1,16),
                   (1<<63,2),(1<<32,1<<32),((1<<64)-1,2),((1<<64)-1,(1<<64)-1)]:
        expected = int(not n or not size or n*size >= 1<<64)
        assert evaluate(program,[n,size])==((expected,),set())
    assert evaluate(program,[16,16])[1]=={'limit.heap_alloc_bytes'}


@pytest.mark.parametrize('operation',['malloc','calloc','realloc'])
def test_size_limit_is_explicit_guarded_and_configurable(operation,tmp_path):
    args = {'malloc':'i64 %size','calloc':'i64 1,i64 %size','realloc':'ptr null,i64 %size'}[operation]
    source = DECLS+f'''define i1 @compute(i64 %size,i1 %run){{
br i1 %run,label %allocate,label %skip
allocate: %p=call ptr @{operation}({args})
%ok=icmp ne ptr %p,null
call void @free(ptr %p)
ret i1 %ok
skip: ret i1 false}}'''
    with font(tmp_path,source,function='compute',limits=Limits(max_heap_alloc_bytes=8)) as machine:
        assert machine.invoke(8,1)==1
        assert machine.invoke((1<<64)-1,0)==0
        with pytest.raises(ExecutionBoundExceeded,match='heap_alloc_bytes'): machine.invoke(9,1)
        assert machine.invoke(1,1)==1


@pytest.mark.parametrize('operation',['malloc','calloc','realloc'])
def test_zero_size_returns_null_and_realloc_zero_ends_old_lifetime(operation,tmp_path):
    call = {'malloc':'@malloc(i64 0)','calloc':'@calloc(i64 0,i64 7)',
            'realloc':'@realloc(ptr %old,i64 0)'}[operation]
    source = DECLS+f'''define i1 @compute(){{%old=call ptr @malloc(i64 4)
%p=call ptr {call}
%r=icmp eq ptr %p,null
'''+('' if operation=='realloc' else 'call void @free(ptr %old)\n')+'ret i1 %r}'
    with font(tmp_path,source,function='compute') as machine: assert machine.invoke()==1
    if operation=='realloc':
        source = source.replace('ret i1 %r','%bad=load i1,ptr %old\nret i1 %bad')
        with font(tmp_path,source,function='compute') as machine:
            with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke()


@pytest.mark.parametrize('kind',['double','stack','global','interior','function','stale_realloc'])
@pytest.mark.parametrize('operation',['free','realloc'])
def test_invalid_release_requires_a_live_heap_base(kind,operation,tmp_path):
    setup = '%p=call ptr @malloc(i64 8)'
    pointer = '%p'
    if kind=='double': setup += '\ncall void @free(ptr %p)'
    if kind=='stack': setup = '%p=alloca i64'
    if kind=='global': pointer = '@g'
    if kind=='function': pointer = '@helper'
    if kind=='interior':
        setup += '\n%q=getelementptr i8,ptr %p,i64 1';pointer='%q'
    if kind=='stale_realloc': setup += '\n%q=call ptr @realloc(ptr %p,i64 8)'
    call = f'call void @free(ptr {pointer})' if operation=='free' else f'%bad=call ptr @realloc(ptr {pointer},i64 4)'
    source = DECLS+f'''@g=global i64 0
define void @helper(){{ret void}}
define i32 @compute(){{{setup}
{call}
ret i32 7}}'''
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='invalid_free'): machine.invoke()


@pytest.mark.parametrize('access',['load','store','shrink'])
def test_freed_or_shrunk_storage_cannot_be_accessed(access,tmp_path):
    effect = {'load':'call void @free(ptr %p)\n%v=load i8,ptr %p',
              'store':'call void @free(ptr %p)\nstore i8 19,ptr %p',
              'shrink':'%q=call ptr @realloc(ptr %p,i64 4)\n%end=getelementptr i8,ptr %q,i64 4\n%v=load i8,ptr %end'}[access]
    source = DECLS+f'define i32 @compute(){{%p=call ptr @malloc(i64 8)\n{effect}\nret i32 7}}'
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke()


@pytest.mark.parametrize('operation',['malloc','calloc','realloc','free'])
def test_poison_heap_arguments_are_guarded(operation,tmp_path):
    call = {'malloc':'%r=call ptr @malloc(i64 poison)','calloc':'%r=call ptr @calloc(i64 1,i64 poison)',
            'realloc':'%r=call ptr @realloc(ptr poison,i64 4)','free':'call void @free(ptr poison)'}[operation]
    source = DECLS+f'''define i32 @compute(i1 %run){{br i1 %run,label %yes,label %done
yes: {call}
br label %done
done: ret i32 7}}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1)


def test_heap_is_independent_of_stack_restore_and_free_null_is_valid_native(tmp_path):
    source = DECLS+'''declare ptr @llvm.stacksave.p0()
declare void @llvm.stackrestore.p0(ptr)
define i32 @compute(i32 %x){%s=call ptr @llvm.stacksave.p0()
%p=call ptr @realloc(ptr null,i64 4)
store i32 %x,ptr %p
call void @llvm.stackrestore.p0(ptr %s)
%r=load i32,ptr %p
call void @free(ptr null)
call void @free(ptr %p)
ret i32 %r}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute') as machine:
        for x in [0,42,0xffffffff]: assert machine.invoke(x)==native(x)==x


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_reallocation_preserves_poison(pointer_model,tmp_path):
    source = DECLS+'''define i32 @compute(){%p=call ptr @malloc(i64 4)
store i32 poison,ptr %p
%q=call ptr @realloc(ptr %p,i64 8)
%r=load i32,ptr %q
call void @free(ptr %q)
ret i32 %r}'''
    with font(tmp_path,source,function='compute',pointer_model=pointer_model) as machine:
        with pytest.raises(WasmTrap,match='poison_result'): machine.invoke()


@pytest.mark.parametrize('bad',['signature','nobuiltin','no-builtins','fastcc'])
@pytest.mark.parametrize('optimize',[False,True])
def test_heap_library_rejects_wrong_contracts_before_optimization(bad,optimize):
    source = 'declare ptr @malloc(i64)\ndefine i32 @compute(){%p=call ptr @malloc(i64 4)\nret i32 7}'
    if bad=='signature': source=source.replace('i64','i32')
    if bad=='nobuiltin': source=source.replace('declare ptr @malloc(i64)','declare ptr @malloc(i64) nobuiltin')
    if bad=='no-builtins': source=source.replace('@compute(){','@compute() "no-builtins" {')
    if bad=='fastcc': source=source.replace('ptr @malloc','fastcc ptr @malloc')
    with pytest.raises(LLVMError,match='heap'):
        compile_ir(source,function='compute',optimize=optimize)


def test_custom_heap_named_definition_keeps_its_body(tmp_path):
    source = '''@buffer=global i32 42
define ptr @malloc(i64 %n){ret ptr @buffer}
define i32 @compute(){%p=call ptr @malloc(i64 4)
%r=load i32,ptr %p
ret i32 %r}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute',optimize=True) as machine:
        assert machine.invoke()==native()==42
        assert machine.manifest['optimized'] is False
        assert 'heap_memory_model' not in machine.manifest


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_clang_heap_frontend_native(level,binary,optimize,tmp_path):
    compiler=shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    source=HERE/'examples/heap.c'
    base=[compiler,f'-O{level}','-Xclang','-disable-lifetime-markers',str(source)]
    path=tmp_path/('heap.bc' if binary else 'heap.ll')
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'heap.so'
    subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library))
    for name in ['heap_escape','heap_calloc','heap_resize','heap_shrink','heap_indirect','heap_pointer_copy']:
        cases=list(itertools.product([0,3,0xffffffff],range(4))) if name in ('heap_calloc','heap_resize','heap_indirect') else [(x,) for x in [0,3,0xffffffff]]
        reference=getattr(native,name);reference.restype=ctypes.c_uint32
        reference.argtypes=[ctypes.c_uint32]*len(cases[0])
        with font(tmp_path,path,function=name,optimize=optimize,
                  limits=Limits(max_steps=32,max_call_depth=4,max_memory_bytes=256)) as machine:
            for args in cases: assert machine.invoke(*args)==reference(*args),(name,args)


HEAP_DEMOS=[demo for demo in DEMOS if demo[1] in ('clang-heap.ll','heap.ll')]
@pytest.mark.parametrize('name,source,function,args,expected',HEAP_DEMOS)
def test_bundled_heap_bitcode_reproduces_fonts(name,source,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/source.replace('.ll','.bc'),function=function,**demo_options(source)) as machine:
        assert machine.invoke(*args)==expected
        bundled=HERE/'fonts'/(name+'.ttf')
        assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()
        assert machine.manifest==json.loads(bundled.with_suffix('.json').read_text())


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('optimize',[False,True])
def test_realloc_selected_allocation_keeps_other_allocation_alive_native(pointer_model,optimize,tmp_path):
    source = DECLS+'''define i32 @compute(i32 %x,i32 %y,i1 %which){
%a=call ptr @malloc(i64 4)
%b=call ptr @malloc(i64 4)
store i32 %x,ptr %a
store i32 %y,ptr %b
%p=select i1 %which,ptr %a,ptr %b
%other=select i1 %which,ptr %b,ptr %a
%q=call ptr @realloc(ptr %p,i64 8)
%copied=load i32,ptr %q
%untouched=load i32,ptr %other
%r=xor i32 %copied,%untouched
call void @free(ptr %q)
call void @free(ptr %other)
ret i32 %r}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute',
            pointer_model=pointer_model,optimize=optimize) as machine:
        for x,y,which in itertools.product([0,42,0xffffffff],[7,0x80000000],[0,1]):
            assert machine.invoke(x,y,which)==native(x,y,which)==x^y


def test_realloc_discards_poison_beyond_the_new_extent(tmp_path):
    source = DECLS+'''define i32 @compute(i32 %x){%p=call ptr @malloc(i64 8)
store i64 poison,ptr %p
store i32 %x,ptr %p
%q=call ptr @realloc(ptr %p,i64 4)
%r=load i32,ptr %q
call void @free(ptr %q)
ret i32 %r}'''
    with font(tmp_path,source,function='compute') as machine:
        for x in [0,42,0xffffffff]: assert machine.invoke(x)==x


def test_freed_banks_still_count_toward_compile_time_capacity():
    source = DECLS+'''define void @compute(){%a=call ptr @malloc(i64 8)
call void @free(ptr %a)
%b=call ptr @malloc(i64 8)
call void @free(ptr %b)
ret void}'''
    with pytest.raises(ResourceLimit,match='max_memory_bytes'):
        compile_ir(source,function='compute',limits=Limits(max_memory_bytes=8))


@pytest.mark.parametrize('size',[0,4097,True])
def test_heap_capacity_option_requires_a_bounded_positive_integer(size):
    with pytest.raises(LLVMError,match='max_heap_alloc_bytes'): Limits(max_heap_alloc_bytes=size)


def test_raw_numeric_address_cannot_free_a_real_allocation(tmp_path):
    source = DECLS+'''define void @compute(){%p=call ptr @malloc(i64 4)
%forged=inttoptr i64 4294967296 to ptr
call void @free(ptr %forged)
ret void}'''
    with font(tmp_path,source,function='compute',pointer_model='virtual') as machine:
        with pytest.raises(WasmTrap,match='invalid_free'): machine.invoke()


def test_heap_constructor_storage_survives_until_module_cleanup(tmp_path):
    source = DECLS+'''@saved=global ptr null
@llvm.global_ctors=appending global [1 x {i32,ptr,ptr}] [{i32,ptr,ptr} {i32 101,ptr @start,ptr null}]
@llvm.global_dtors=appending global [1 x {i32,ptr,ptr}] [{i32,ptr,ptr} {i32 101,ptr @finish,ptr null}]
define void @start(){%p=call ptr @malloc(i64 4)
store i32 17,ptr %p
store ptr %p,ptr @saved
ret void}
define void @finish(){%p=load ptr,ptr @saved
%v=load i32,ptr %p
call void @free(ptr %p)
ret void}
define i32 @compute(i32 %x){%p=load ptr,ptr @saved
%v=load i32,ptr %p
%r=add i32 %x,%v
ret i32 %r}'''
    from test_destructors import native_module
    from test_checks import invoke_native
    reference=native_module(tmp_path,source)
    with font(tmp_path,source,function='compute') as machine:
        for x in [0,42,0xffffffff]: assert machine.invoke(x)==invoke_native(reference,[x])==(x+17)&0xffffffff


@pytest.mark.parametrize('binary',[False,True])
def test_calloc_overflow_matches_native_without_wrapping_to_a_small_block(binary,tmp_path):
    source=(HERE/'examples/heap.ll').read_text()
    with native_vector(tmp_path,source,function='heap_overflow') as native, font(tmp_path,
            bitcode(source) if binary else source,function='heap_overflow') as machine:
        assert machine.invoke(1)==native(1)==0
        for count in [1<<60,1<<63,(1<<64)-1]: assert machine.invoke(count)==native(count)==1
