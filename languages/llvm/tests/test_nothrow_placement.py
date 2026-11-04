# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Nothrow failure, standard tag import, and storage-preserving placement forms."""
import ctypes
import itertools
import json
import shutil
import subprocess

import pytest

from test_llvm import HERE, font
from test_bits_hints import bitcode
from test_vectors import native_vector
from test_new_delete import CPP_LINK
from llvmfont import compile_ir, Limits, LLVMError
from fontcircuit.runtime import WasmTrap
from build_examples import DEMOS, demo_options

TAG='@_ZSt7nothrow=external global i8\n'
OPERATORS=[
 ('_ZnwmRKSt9nothrow_t','_ZdlPv',False,False),
 ('_ZnwmRKSt9nothrow_t','_ZdlPvRKSt9nothrow_t',False,True),
 ('_ZnamRKSt9nothrow_t','_ZdaPv',False,False),
 ('_ZnamRKSt9nothrow_t','_ZdaPvRKSt9nothrow_t',False,True),
 ('_ZnwmSt11align_val_tRKSt9nothrow_t','_ZdlPvSt11align_val_t',True,False),
 ('_ZnwmSt11align_val_tRKSt9nothrow_t','_ZdlPvSt11align_val_tRKSt9nothrow_t',True,True),
 ('_ZnamSt11align_val_tRKSt9nothrow_t','_ZdaPvSt11align_val_t',True,False),
 ('_ZnamSt11align_val_tRKSt9nothrow_t','_ZdaPvSt11align_val_tRKSt9nothrow_t',True,True),
]


@pytest.mark.parametrize('new,delete,aligned,tagged_delete',OPERATORS)
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_nothrow_operator_abi_native(new,delete,aligned,tagged_delete,binary,optimize,pointer_model,tmp_path):
    alignment=',i64 32' if aligned else ''
    source=TAG+f'''declare ptr @{new}(i64{',i64' if aligned else ''},ptr)
declare void @{delete}(ptr{',i64' if aligned else ''}{',ptr' if tagged_delete else ''})
define i32 @compute(i32 %x){{%p=call ptr @{new}(i64 4{alignment},ptr @_ZSt7nothrow)
%null=icmp eq ptr %p,null
br i1 %null,label %failed,label %success
failed: ret i32 7
success: store i32 %x,ptr %p
%r=load i32,ptr %p
call void @{delete}(ptr %p{alignment}{',ptr @_ZSt7nothrow' if tagged_delete else ''})
ret i32 %r}}'''
    with native_vector(tmp_path,source,link_flags=CPP_LINK) as native, font(tmp_path,
            bitcode(source) if binary else source,function='compute',optimize=optimize,pointer_model=pointer_model) as machine:
        for x in [0,42,0xffffffff]: assert machine.invoke(x)==native(x)==x
        if not optimize:
            assert machine.manifest['cxx_nothrow_model']=='bounded-null-failure-v1'
            assert machine.manifest['cxx_nothrow_object']=='module-local-tag-v1'


@pytest.mark.parametrize('aligned',[False,True])
@pytest.mark.parametrize('binary',[False,True])
def test_nothrow_failure_and_zero_requests_are_explicit(aligned,binary,tmp_path):
    name='_ZnwmSt11align_val_tRKSt9nothrow_t' if aligned else '_ZnwmRKSt9nothrow_t'
    source=TAG+f'''declare ptr @{name}(i64{',i64' if aligned else ''},ptr)
declare void @{'_ZdlPvSt11align_val_t' if aligned else '_ZdlPv'}(ptr{',i64' if aligned else ''})
define i1 @compute(i64 %size){{%p=call ptr @{name}(i64 %size{',i64 32' if aligned else ''},ptr @_ZSt7nothrow)
%r=icmp eq ptr %p,null
call void @{'_ZdlPvSt11align_val_t' if aligned else '_ZdlPv'}(ptr %p{',i64 32' if aligned else ''})
ret i1 %r}}'''
    with font(tmp_path,bitcode(source) if binary else source,function='compute',limits=Limits(max_heap_alloc_bytes=8)) as machine:
        for size in [0,1,8]: assert machine.invoke(size)==0
        for size in [9,1<<32,(1<<64)-1]: assert machine.invoke(size)==1
        assert machine.invoke(4)==0
    # SIZE_MAX cannot produce an actual live native object; the smaller
    # profile-only exhaustion cases above deliberately model allocator failure.
    with native_vector(tmp_path,source,link_flags=CPP_LINK) as native: assert native((1<<64)-1)==1


def placement_symbols(tmp_path):
    compiler=shutil.which('clang++')
    if not compiler: pytest.skip('Clang C++ unavailable')
    source=tmp_path/'placement-symbols.cpp'
    source.write_text('''#include <new>
extern "C" {
void *(*placement_new)(std::size_t,void *)=&::operator new;
void *(*placement_array)(std::size_t,void *)=&::operator new[];
void (*placement_delete)(void *,void *)=&::operator delete;
void (*placement_array_delete)(void *,void *)=&::operator delete[];
}
''')
    obj=tmp_path/'placement-symbols.o'
    subprocess.run([compiler,'-std=c++17','-O0','-fPIC','-c',str(source),'-o',str(obj)],check=True,capture_output=True)
    return (str(obj),*CPP_LINK)


@pytest.mark.parametrize('array',[False,True])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_imported_placement_preserves_storage_native(array,binary,optimize,pointer_model,tmp_path):
    new='_ZnamPv' if array else '_ZnwmPv'
    delete='_ZdaPvS_' if array else '_ZdlPvS_'
    source=f'''declare ptr @{new}(i64,ptr)
declare void @{delete}(ptr,ptr)
define i32 @compute(i32 %x){{%p=alloca i32,align 4
%q=call ptr @{new}(i64 4,ptr %p)
store i32 %x,ptr %q
call void @{delete}(ptr %q,ptr %p)
%r=load i32,ptr %p
ret i32 %r}}'''
    with native_vector(tmp_path,source,link_flags=placement_symbols(tmp_path)) as native, font(tmp_path,
            bitcode(source) if binary else source,function='compute',optimize=optimize,pointer_model=pointer_model) as machine:
        for x in [0,42,0xffffffff]: assert machine.invoke(x)==native(x)==x
        assert 'heap_memory_model' not in machine.manifest
        if not optimize: assert machine.manifest['cxx_placement_model']=='nonallocating-identity-v1'


@pytest.mark.parametrize('declaration',['external global i8','external constant i8','external global %Tag'])
@pytest.mark.parametrize('binary',[False,True])
def test_standard_tag_is_a_readonly_byte(declaration,binary,tmp_path):
    source=f'''%Tag=type {{i8}}
@_ZSt7nothrow={declaration}
define i8 @compute(){{%r=load i8,ptr @_ZSt7nothrow
ret i8 %r}}'''
    with font(tmp_path,bitcode(source) if binary else source,function='compute') as machine:
        assert machine.invoke()==0
        assert machine.manifest['cxx_nothrow_object']=='module-local-tag-v1'
    source=source.replace('%r=load','store i8 1,ptr @_ZSt7nothrow\n%r=load')
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='readonly_memory'): machine.invoke()


@pytest.mark.parametrize('declaration',['external global i64','external global %Bad','external thread_local global i8',
                                       'external addrspace(1) global i8','extern_weak global i8','external externally_initialized global i8'])
@pytest.mark.parametrize('optimize',[False,True])
def test_invalid_tag_imports_are_rejected(declaration,optimize):
    source=f'''%Bad=type {{i32}}
@_ZSt7nothrow={declaration}
define i8 @compute(){{%r=load i8,ptr @_ZSt7nothrow
ret i8 %r}}'''
    if 'addrspace' in declaration: source=source.replace('load i8,ptr ', 'load i8,ptr addrspace(1) ')
    with pytest.raises(LLVMError,match='std::nothrow|address space'):
        compile_ir(source,function='compute',optimize=optimize)


def test_supplied_tag_definition_keeps_its_initializer(tmp_path):
    source='''@_ZSt7nothrow=constant i8 19
define i8 @compute(){%r=load i8,ptr @_ZSt7nothrow
ret i8 %r}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke()==19
        assert 'cxx_nothrow_object' not in machine.manifest


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_nothrow_failure_leaves_prior_storage_alive(pointer_model,tmp_path):
    source=TAG+'''declare ptr @_Znwm(i64)
declare void @_ZdlPv(ptr)
declare ptr @_ZnwmRKSt9nothrow_t(i64,ptr)
define i32 @compute(i32 %x){%p=call ptr @_Znwm(i64 4)
store i32 %x,ptr %p
%failed=call ptr @_ZnwmRKSt9nothrow_t(i64 17,ptr @_ZSt7nothrow)
%null=icmp eq ptr %failed,null
%v=load i32,ptr %p
%r=select i1 %null,i32 %v,i32 7
call void @_ZdlPv(ptr %p)
ret i32 %r}'''
    with font(tmp_path,source,function='compute',pointer_model=pointer_model,limits=Limits(max_memory_bytes=5)) as machine:
        for x in [0,42,0xffffffff]: assert machine.invoke(x)==x


@pytest.mark.parametrize('alignment',[0,3,1<<33])
def test_nothrow_alignment_failure_and_invalid_arguments(alignment,tmp_path):
    source=TAG+f'''declare ptr @_ZnwmSt11align_val_tRKSt9nothrow_t(i64,i64,ptr)
define i1 @compute(i1 %run){{br i1 %run,label %yes,label %done
yes: %p=call ptr @_ZnwmSt11align_val_tRKSt9nothrow_t(i64 4,i64 {alignment},ptr @_ZSt7nothrow)
%r=icmp eq ptr %p,null
ret i1 %r
done: ret i1 false}}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==0
        if alignment==1<<33: assert machine.invoke(1)==1
        else:
            with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1)


@pytest.mark.parametrize('argument',['size','tag','placement','placement_delete'])
def test_poison_arguments_remain_guarded(argument,tmp_path):
    declarations='''declare ptr @_ZnwmRKSt9nothrow_t(i64,ptr)
declare ptr @_ZnwmPv(i64,ptr)
declare void @_ZdlPvS_(ptr,ptr)
'''
    action={'size':'%p=call ptr @_ZnwmRKSt9nothrow_t(i64 poison,ptr @_ZSt7nothrow)',
            'tag':'%p=call ptr @_ZnwmRKSt9nothrow_t(i64 4,ptr poison)',
            'placement':'%p=call ptr @_ZnwmPv(i64 4,ptr poison)',
            'placement_delete':'call void @_ZdlPvS_(ptr poison,ptr null)'}[argument]
    source=TAG+declarations+f'''define i32 @compute(i1 %run){{br i1 %run,label %yes,label %done
yes: {action}
br label %done
done: ret i32 7}}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1)


@pytest.mark.parametrize('array',[False,True])
def test_nothrow_delete_can_release_a_throwing_allocation(array,tmp_path):
    new='_Znam' if array else '_Znwm'
    delete='_ZdaPvRKSt9nothrow_t' if array else '_ZdlPvRKSt9nothrow_t'
    source=TAG+f'''declare ptr @{new}(i64)
declare void @{delete}(ptr,ptr)
define i8 @compute(){{%p=call ptr @{new}(i64 4)
call void @{delete}(ptr %p,ptr @_ZSt7nothrow)
%bad=load i8,ptr %p
ret i8 %bad}}'''
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke()


def test_nothrow_delete_still_checks_array_family(tmp_path):
    source=TAG+'''declare ptr @_ZnamRKSt9nothrow_t(i64,ptr)
declare void @_ZdlPvRKSt9nothrow_t(ptr,ptr)
define void @compute(){%p=call ptr @_ZnamRKSt9nothrow_t(i64 4,ptr @_ZSt7nothrow)
call void @_ZdlPvRKSt9nothrow_t(ptr %p,ptr @_ZSt7nothrow)
ret void}'''
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='invalid_delete'): machine.invoke()


def test_placement_returns_numeric_bits_without_granting_authority(tmp_path):
    source='''declare ptr @_ZnwmPv(i64,ptr)
define i32 @compute(i64 %bits){%a=alloca i32
store i32 19,ptr %a
%p=inttoptr i64 %bits to ptr
%q=call ptr @_ZnwmPv(i64 4,ptr %p)
%r=load i32,ptr %q
ret i32 %r}'''
    with font(tmp_path,source,function='compute',pointer_model='virtual') as machine:
        for bits in [0,1<<32]:
            with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(bits)


@pytest.mark.parametrize('operator',['_ZnwmRKSt9nothrow_t','_ZnwmPv'])
@pytest.mark.parametrize('bad',['signature','nobuiltin','fastcc'])
@pytest.mark.parametrize('optimize',[False,True])
def test_operator_contracts_are_checked_before_optimization(operator,bad,optimize):
    source=f'declare ptr @{operator}(i64,ptr)\ndefine i32 @compute(){{%p=call ptr @{operator}(i64 4,ptr null)\nret i32 7}}'
    if bad=='signature': source=source.replace('i64','i32')
    if bad=='nobuiltin': source=source.replace(f'declare ptr @{operator}(i64,ptr)',f'declare ptr @{operator}(i64,ptr) nobuiltin')
    if bad=='fastcc': source=source.replace(f'ptr @{operator}',f'fastcc ptr @{operator}')
    with pytest.raises(LLVMError,match=r'C\+\+|placement'):
        compile_ir(source,function='compute',optimize=optimize)


@pytest.mark.parametrize('level',[0,1],ids=['O0','O1'])
@pytest.mark.parametrize('binary',[False,True],ids=['text','bitcode'])
@pytest.mark.parametrize('optimize',[False,True],ids=['plain','optimized'])
def test_clang_nothrow_placement_frontend_native(level,binary,optimize,tmp_path):
    compiler=shutil.which('clang++')
    if not compiler: pytest.skip('Clang C++ unavailable')
    base=[compiler,'-std=c++17',f'-O{level}','-fno-exceptions','-fno-rtti','-fsized-deallocation',
          '-Xclang','-disable-lifetime-markers',str(HERE/'examples/nothrow-placement.cpp')]
    path=tmp_path/('operators.bc' if binary else 'operators.ll')
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'operators.so'
    subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library))
    for name in ['nothrow_scalar','nothrow_array','nothrow_aligned','nothrow_request','placement_local','placement_reuse']:
        values=[0,1,16,128,(1<<64)-1] if name=='nothrow_request' else [0,3,0xffffffff]
        integer=ctypes.c_uint64 if name=='nothrow_request' else ctypes.c_uint32
        reference=getattr(native,name);reference.restype=ctypes.c_uint32;reference.argtypes=[integer]
        with font(tmp_path,path,function=name,optimize=optimize,
                  limits=Limits(max_steps=48,max_call_depth=6,max_heap_alloc_bytes=128,max_memory_bytes=512)) as machine:
            for value in values: assert machine.invoke(value)==reference(value),(name,value)


DEMOS_NOTHROW=[demo for demo in DEMOS if demo[1] in ('clang-nothrow-placement.ll','nothrow-placement.ll')]
@pytest.mark.parametrize('name,source,function,args,expected',DEMOS_NOTHROW)
def test_bundled_nothrow_bitcode_reproduces_fonts(name,source,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/source.replace('.ll','.bc'),function=function,**demo_options(source)) as machine:
        assert machine.invoke(*args)==expected
        bundled=HERE/'fonts'/(name+'.ttf')
        assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()
        assert machine.manifest==json.loads(bundled.with_suffix('.json').read_text())


def test_imported_placement_callbacks_native(tmp_path):
    source=(HERE/'examples/nothrow-placement.ll').read_text()
    with native_vector(tmp_path,source,function='placement_callback',link_flags=placement_symbols(tmp_path)) as native, font(
            tmp_path,source,function='placement_callback') as machine:
        for x,which in itertools.product([0,42,0xffffffff],[0,1]): assert machine.invoke(x,which)==native(x,which)==x


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_placement_delete_keeps_heap_storage_live_native(pointer_model,tmp_path):
    source='''declare ptr @_Znwm(i64)
declare void @_ZdlPv(ptr)
declare void @_ZdlPvS_(ptr,ptr)
define i32 @compute(i32 %x){%p=call ptr @_Znwm(i64 4)
store i32 %x,ptr %p
call void @_ZdlPvS_(ptr %p,ptr null)
%r=load i32,ptr %p
call void @_ZdlPv(ptr %p)
ret i32 %r}'''
    with native_vector(tmp_path,source,link_flags=placement_symbols(tmp_path)) as native, font(tmp_path,
            source,function='compute',pointer_model=pointer_model) as machine:
        for x in [0,42,0xffffffff]: assert machine.invoke(x)==native(x)==x


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_placement_preserves_interior_storage_offset_native(pointer_model,tmp_path):
    source='''declare ptr @_ZnwmPv(i64,ptr)
declare void @_ZdlPvS_(ptr,ptr)
define i32 @compute(i32 %x){%p=alloca [2 x i32],align 8
store i64 0,ptr %p,align 8
%second=getelementptr i8,ptr %p,i64 4
%q=call ptr @_ZnwmPv(i64 4,ptr %second)
store i32 %x,ptr %q
call void @_ZdlPvS_(ptr %q,ptr %p)
%r=load i32,ptr %second
%first=load i32,ptr %p
%v=xor i32 %r,%first
ret i32 %v}'''
    with native_vector(tmp_path,source,link_flags=placement_symbols(tmp_path)) as native, font(tmp_path,
            source,function='compute',pointer_model=pointer_model) as machine:
        for x in [0,42,0xffffffff]: assert machine.invoke(x)==native(x)==x


@pytest.mark.parametrize('layout',['e-a:16:16','e-a:64:64'])
def test_nothrow_tag_import_requires_one_byte_of_abi_storage(layout):
    source=f'''target datalayout="{layout}"
%Tag=type {{i8}}
@_ZSt7nothrow=external global %Tag
define i8 @compute(){{%r=load i8,ptr @_ZSt7nothrow
ret i8 %r}}'''
    with pytest.raises(LLVMError,match='std::nothrow'):
        compile_ir(source,function='compute')
