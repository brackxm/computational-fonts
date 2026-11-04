# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Itanium allocation operators, generated C++ cleanup, and bounded diagnostics."""
import ctypes
import itertools
import json
import shutil
import subprocess
import sys

import pytest

from test_llvm import HERE, font
from test_bits_hints import bitcode
from test_vectors import native_vector
from llvmfont import compile_ir, Limits, LLVMError
from fontcircuit.runtime import WasmTrap, ExecutionBoundExceeded
from fontcircuit.gsub.circuit import ResourceLimit
from build_examples import DEMOS, demo_options

CPP_LINK = ('-lc++',) if sys.platform=='darwin' else ('-lstdc++',)
OPERATORS = [
 ('_Znwm','_ZdlPv',False,False),('_Znwm','_ZdlPvm',True,False),
 ('_Znam','_ZdaPv',False,False),('_Znam','_ZdaPvm',True,False),
 ('_ZnwmSt11align_val_t','_ZdlPvSt11align_val_t',False,True),
 ('_ZnwmSt11align_val_t','_ZdlPvmSt11align_val_t',True,True),
 ('_ZnamSt11align_val_t','_ZdaPvSt11align_val_t',False,True),
 ('_ZnamSt11align_val_t','_ZdaPvmSt11align_val_t',True,True),
]


def operator_source(new,delete,sized,aligned,size=4):
    new_types='i64'+(',i64' if aligned else '')
    delete_types='ptr'+(',i64' if sized else '')+(',i64' if aligned else '')
    allocation=f'i64 {size}'+(',i64 32' if aligned else '')
    release='ptr %p'+(f',i64 {size}' if sized else '')+(',i64 32' if aligned else '')
    return f'''declare ptr @{new}({new_types})
declare void @{delete}({delete_types})
define i32 @compute(i32 %x){{%p=call ptr @{new}({allocation})
store i32 %x,ptr %p,align 4
%r=load i32,ptr %p,align 4
call void @{delete}({release})
ret i32 %r}}'''


@pytest.mark.parametrize('new,delete,sized,aligned',OPERATORS)
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_allocation_operator_abi_native(new,delete,sized,aligned,binary,optimize,pointer_model,tmp_path):
    source=operator_source(new,delete,sized,aligned)
    with native_vector(tmp_path,source,link_flags=CPP_LINK) as native, font(tmp_path,
            bitcode(source) if binary else source,function='compute',optimize=optimize,pointer_model=pointer_model) as machine:
        for x in [0,42,0xffffffff]: assert machine.invoke(x)==native(x)==x
        if not optimize: assert machine.manifest['cxx_allocation_model']=='itanium-heap-v1'


@pytest.mark.parametrize('new,delete,sized,aligned',[case for case in OPERATORS if case[2]])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_zero_size_new_is_nonnull_unique_and_deletable_native(new,delete,sized,aligned,pointer_model,tmp_path):
    source=operator_source(new,delete,sized,aligned,size=0)
    prefix=source[:source.index('define')]
    allocation='i64 0'+(',i64 32' if aligned else '')
    release='ptr %p,i64 0'+(',i64 32' if aligned else '')
    source=prefix+f'''define i1 @compute(){{
%p=call ptr @{new}({allocation})
%q=call ptr @{new}({allocation})
%a=icmp ne ptr %p,null
%b=icmp ne ptr %q,null
%d=icmp ne ptr %p,%q
%both=and i1 %a,%b
%r=and i1 %both,%d
call void @{delete}({release})
call void @{delete}({release.replace('%p','%q')})
ret i1 %r}}'''
    with native_vector(tmp_path,source,link_flags=CPP_LINK) as native, font(tmp_path,source,
            function='compute',pointer_model=pointer_model) as machine: assert machine.invoke()==native()==1


DECLS = '''declare ptr @_Znwm(i64)
declare ptr @_Znam(i64)
declare ptr @_ZnwmSt11align_val_t(i64,i64)
declare void @_ZdlPv(ptr)
declare void @_ZdaPv(ptr)
declare void @_ZdlPvm(ptr,i64)
declare void @_ZdlPvSt11align_val_t(ptr,i64)
declare ptr @malloc(i64)
declare ptr @realloc(ptr,i64)
declare void @free(ptr)
'''


@pytest.mark.parametrize('bad',['array','scalar','malloc','free','realloc','size','alignment',
                                'unaligned_delete','aligned_delete','interior','stack','global','function','double'])
def test_invalid_allocation_and_deallocation_pairs_are_diagnosed(bad,tmp_path):
    setup='%p=call ptr @_Znwm(i64 4)'
    release='call void @_ZdlPv(ptr %p)'
    expected='invalid_delete'
    if bad=='array': release='call void @_ZdaPv(ptr %p)'
    if bad=='scalar': setup='%p=call ptr @_Znam(i64 4)'
    if bad=='malloc': setup='%p=call ptr @malloc(i64 4)'
    if bad=='free': release='call void @free(ptr %p)';expected='invalid_free'
    if bad=='realloc': release='%q=call ptr @realloc(ptr %p,i64 8)';expected='invalid_free'
    if bad=='size': release='call void @_ZdlPvm(ptr %p,i64 8)'
    if bad in ('alignment','unaligned_delete'): setup='%p=call ptr @_ZnwmSt11align_val_t(i64 4,i64 64)'
    if bad=='alignment': release='call void @_ZdlPvSt11align_val_t(ptr %p,i64 32)'
    if bad=='aligned_delete': release='call void @_ZdlPvSt11align_val_t(ptr %p,i64 32)'
    if bad=='interior': setup+='\n%q=getelementptr i8,ptr %p,i64 1';release='call void @_ZdlPv(ptr %q)'
    if bad=='stack': setup='%p=alloca i32'
    if bad=='global': release='call void @_ZdlPv(ptr @g)'
    if bad=='function': release='call void @_ZdlPv(ptr @helper)'
    if bad=='double': setup+='\ncall void @_ZdlPv(ptr %p)'
    source=DECLS+f'''@g=global i32 0
define void @helper(){{ret void}}
define i32 @compute(){{{setup}
{release}
ret i32 7}}'''
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match=expected): machine.invoke()


@pytest.mark.parametrize('alignment',[0,3,1<<33])
def test_invalid_or_excessive_alignment_is_guarded(alignment,tmp_path):
    source=DECLS+f'''define i32 @compute(i1 %run){{br i1 %run,label %yes,label %done
yes: %p=call ptr @_ZnwmSt11align_val_t(i64 4,i64 {alignment})
call void @_ZdlPvSt11align_val_t(ptr %p,i64 {alignment})
br label %done
done: ret i32 7}}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==7
        if alignment==1<<33:
            with pytest.raises(ExecutionBoundExceeded,match='heap_alignment'): machine.invoke(1)
        else:
            with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1)


@pytest.mark.parametrize('aligned',[False,True])
def test_allocation_size_uses_the_existing_heap_budget(aligned,tmp_path):
    name='_ZnwmSt11align_val_t' if aligned else '_Znwm'
    extra=',i64 32' if aligned else ''
    source=DECLS+f'''define i32 @compute(i64 %size){{%p=call ptr @{name}(i64 %size{extra})
ret i32 7}}'''
    with font(tmp_path,source,function='compute',limits=Limits(max_heap_alloc_bytes=8)) as machine:
        assert machine.invoke(0)==machine.invoke(8)==7
        with pytest.raises(ExecutionBoundExceeded,match='heap_alloc_bytes'): machine.invoke(9)


@pytest.mark.parametrize('argument',['new','alignment','delete','size'])
def test_poison_allocation_arguments_are_guarded(argument,tmp_path):
    effect={
        'new':'%p=call ptr @_Znwm(i64 poison)',
        'alignment':'%p=call ptr @_ZnwmSt11align_val_t(i64 4,i64 poison)',
        'delete':'call void @_ZdlPv(ptr poison)',
        'size':'%p=call ptr @_Znwm(i64 4)\ncall void @_ZdlPvm(ptr %p,i64 poison)',
    }[argument]
    source=DECLS+f'''define i32 @compute(i1 %run){{br i1 %run,label %yes,label %done
yes: {effect}
br label %done
done: ret i32 7}}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1)


def test_null_delete_ignores_size_and_alignment_hints_native(tmp_path):
    source='''declare void @_ZdlPvmSt11align_val_t(ptr,i64,i64)
define i32 @compute(){call void @_ZdlPvmSt11align_val_t(ptr null,i64 19,i64 64)
ret i32 7}'''
    with native_vector(tmp_path,source,link_flags=CPP_LINK) as native, font(tmp_path,source,function='compute') as machine:
        assert machine.invoke()==native()==7


def test_zero_size_allocation_has_no_accessible_bytes(tmp_path):
    source=DECLS+'''define i8 @compute(){%p=call ptr @_Znwm(i64 0)
%r=load i8,ptr %p
ret i8 %r}'''
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke()


def test_zero_size_identities_still_reserve_circuit_capacity():
    source=DECLS+'''define void @compute(){%p=call ptr @_Znwm(i64 0)
%q=call ptr @_Znwm(i64 0)
ret void}'''
    with pytest.raises(ResourceLimit,match='max_memory_bytes'):
        compile_ir(source,function='compute',limits=Limits(max_memory_bytes=1))


def test_raw_numeric_pointer_cannot_delete_an_allocation(tmp_path):
    source=DECLS+'''define void @compute(){%p=call ptr @_Znwm(i64 4)
%q=inttoptr i64 4294967296 to ptr
call void @_ZdlPv(ptr %q)
ret void}'''
    with font(tmp_path,source,function='compute',pointer_model='virtual') as machine:
        with pytest.raises(WasmTrap,match='invalid_delete'): machine.invoke()


@pytest.mark.parametrize('bad',['signature','nobuiltin','no-builtins','fastcc'])
@pytest.mark.parametrize('optimize',[False,True])
def test_operator_contracts_are_validated_before_optimization(bad,optimize):
    source='declare ptr @_Znwm(i64)\ndefine i32 @compute(){%p=call ptr @_Znwm(i64 4)\nret i32 7}'
    if bad=='signature': source=source.replace('i64','i32')
    if bad=='nobuiltin': source=source.replace('declare ptr @_Znwm(i64)','declare ptr @_Znwm(i64) nobuiltin')
    if bad=='no-builtins': source=source.replace('@compute(){','@compute() "no-builtins" {')
    if bad=='fastcc': source=source.replace('ptr @_Znwm','fastcc ptr @_Znwm')
    with pytest.raises(LLVMError,match=r'C\+\+ allocation'):
        compile_ir(source,function='compute',optimize=optimize)


def test_replacement_operator_bodies_execute_normally_native(tmp_path):
    source='''declare ptr @malloc(i64)
declare void @free(ptr)
define ptr @_Znwm(i64 %size){%p=call ptr @malloc(i64 %size)
ret ptr %p}
define void @_ZdlPv(ptr %p){call void @free(ptr %p)
ret void}
define i32 @compute(i32 %x){%p=call ptr @_Znwm(i64 4)
store i32 %x,ptr %p
%r=load i32,ptr %p
call void @_ZdlPv(ptr %p)
ret i32 %r}'''
    with native_vector(tmp_path,source,link_flags=CPP_LINK) as native, font(tmp_path,source,function='compute',optimize=True) as machine:
        for x in [0,42,0xffffffff]: assert machine.invoke(x)==native(x)==x
        assert machine.manifest['optimized'] is False
        assert 'cxx_allocation_model' not in machine.manifest


@pytest.mark.parametrize('level',[0,1],ids=['O0','O1'])
@pytest.mark.parametrize('sized',[False,True],ids=['unsized','sized'])
@pytest.mark.parametrize('binary',[False,True],ids=['text','bitcode'])
@pytest.mark.parametrize('optimize',[False,True],ids=['plain','optimized'])
def test_clang_new_delete_frontend_native(level,sized,binary,optimize,tmp_path):
    compiler=shutil.which('clang++')
    if not compiler: pytest.skip('Clang C++ unavailable')
    base=[compiler,'-std=c++17',f'-O{level}','-fno-exceptions','-fno-rtti',
          '-fsized-deallocation' if sized else '-fno-sized-deallocation',
          '-Xclang','-disable-lifetime-markers',str(HERE/'examples/new-delete.cpp')]
    path=tmp_path/('operators.bc' if binary else 'operators.ll')
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'operators.so'
    subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library))
    for name in ['new_scalar','new_array','new_values','new_aligned','new_aligned_array','new_virtual_delete']:
        args=list(itertools.product([0,3,0xffffffff],range(4))) if name in ('new_values','new_virtual_delete') else [(x,) for x in [0,2,3,0xffffffff]]
        reference=getattr(native,name);reference.restype=ctypes.c_uint32
        reference.argtypes=[ctypes.c_uint32]*len(args[0])
        with font(tmp_path,path,function=name,optimize=optimize,
                  limits=Limits(max_steps=64,max_call_depth=6,max_heap_alloc_bytes=128,max_memory_bytes=512)) as machine:
            for values in args: assert machine.invoke(*values)==reference(*values),(name,values)


CPP_DEMOS=[demo for demo in DEMOS if demo[1] in ('clang-new-delete.ll','new-delete.ll')]
@pytest.mark.parametrize('name,source,function,args,expected',CPP_DEMOS)
def test_bundled_new_delete_bitcode_reproduces_fonts(name,source,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/source.replace('.ll','.bc'),function=function,**demo_options(source)) as machine:
        assert machine.invoke(*args)==expected
        bundled=HERE/'fonts'/(name+'.ttf')
        assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()
        assert machine.manifest==json.loads(bundled.with_suffix('.json').read_text())


@pytest.mark.parametrize('binary',[False,True])
def test_clang_dynamic_array_cookie_and_reverse_destruction_native(binary,tmp_path):
    compiler=shutil.which('clang++')
    if not compiler: pytest.skip('Clang C++ unavailable')
    source=tmp_path/'dynamic.cpp'
    source.write_text((HERE/'examples/new-delete.cpp').read_text()+'''
extern "C" U new_dynamic_array(U value){
 state=0;U count=(value&1)+1;Item *p=new Item[count];
 p[0].value=value;if(count==2)p[1].value=value+1;
 delete[] p;return state;
}
''')
    base=[compiler,'-std=c++17','-O1','-fno-exceptions','-fno-rtti','-fsized-deallocation',
          '-Xclang','-disable-lifetime-markers',str(source)]
    path=tmp_path/('dynamic.bc' if binary else 'dynamic.ll')
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'dynamic.so'
    subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library)).new_dynamic_array
    native.argtypes=[ctypes.c_uint32];native.restype=ctypes.c_uint32
    with font(tmp_path,path,function='new_dynamic_array',limits=Limits(max_steps=12)) as machine:
        for value in [0,2,3,0xffffffff]: assert machine.invoke(value)==native(value)
