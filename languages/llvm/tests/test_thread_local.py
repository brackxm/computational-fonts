# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Fresh-per-shape TLS checked against genuine native thread-local instances."""
from contextlib import contextmanager
import ctypes
import random
import re
import shutil
import subprocess
import threading

import pytest

from test_llvm import HERE, font, evaluate
from test_bits_hints import bitcode
from test_vectors import native_vector
from test_masked_memory import encode
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap
from fontcircuit.gsub.circuit import ResourceLimit
from build_examples import DEMOS, demo_options


def in_thread(function,*args):
    result=[];errors=[]
    def run():
        try:result.append(function(*args))
        except BaseException as error:errors.append(error)
    worker=threading.Thread(target=run,daemon=True);worker.start();worker.join(timeout=10)
    assert not worker.is_alive(),'native TLS reference did not finish'
    if errors:raise errors[0]
    return result[0]


@contextmanager
def native_tls(tmp_path,source,function='compute'):
    # Storage models have identical per-thread value semantics. Use the general
    # dynamic model for the native shared object; local-exec is executable-only.
    source=re.sub(r'(?m)^(@(?:"(?:[^"\\]|\\.)*"|[-a-zA-Z$._0-9]+)\s*=\s*(?:\w+\s+)*)thread_local\((?:localdynamic|initialexec|localexec)\)',r'\1thread_local',source)
    with native_vector(tmp_path,source,function=function) as reference:
        yield lambda *args:in_thread(reference,*args)


def tls_source(width=32,model='',intrinsic=True):
    modifier='thread_local'+('('+model+')' if model else '')
    pointer='%p' if intrinsic else '@tls'
    call='%p=call ptr @llvm.threadlocal.address.p0(ptr @tls)\n' if intrinsic else ''
    return f'''@tls={modifier} global i{width} 7,align 16
declare ptr @llvm.threadlocal.address.p0(ptr)
define i{width} @compute(i{width} %x){{
{call}%old=load i{width},ptr {pointer},align 1
%new=add i{width} %old,%x
store i{width} %new,ptr {pointer},align 1
ret i{width} %new}}'''


@pytest.mark.parametrize('model',['','localdynamic','initialexec','localexec'])
@pytest.mark.parametrize('intrinsic',[False,True])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_tls_models_fresh_native_threads_and_fonts(model,intrinsic,binary,optimize,tmp_path):
    source=tls_source(model=model,intrinsic=intrinsic)
    with native_tls(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for value in [0,5,0xffffffff,5,0]:assert machine.invoke(value)==native(value)==((7+value)&0xffffffff)
        assert machine.manifest['thread_local_storage']=='fresh-per-shape'
        assert machine.manifest['thread_local_globals']=={'tls':model or 'generaldynamic'}


@pytest.mark.parametrize('width',[1,3,8,33,65,128])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_tls_scalar_widths_native(width,binary,optimize,tmp_path):
    source=tls_source(width);mask=(1<<width)-1
    with native_tls(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for value in [0,mask,1<<(width-1)]:
            expected=tuple(encode([((7&mask)+value)&mask],width))
            assert machine.invoke(*encode([value],width))==native(*encode([value],width))==(expected if width>64 else expected[0])


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_tls_shared_calls_bounds_and_fresh_results(pointer_model,binary,optimize,tmp_path):
    source=(HERE/'examples/thread-local.ll').read_text()
    data=bitcode(source) if binary else source
    # Distinct subdirectories keep independent shared-library loader identities.
    chain=tmp_path/'chain';chain.mkdir()
    with native_tls(chain,source,function='tls_chain') as native,font(chain,data,function='tls_chain',pointer_model=pointer_model,optimize=optimize) as machine:
        for x in [0,5,0xffffffff,5]:assert machine.invoke(x)==native(x)==((7+x)*101+3)&0xffffffff
    offset=tmp_path/'offset';offset.mkdir()
    with native_tls(offset,source,function='tls_offset') as native,font(offset,data,function='tls_offset',pointer_model=pointer_model,optimize=optimize) as machine:
        for index in [0,1]:assert machine.invoke(index,5)==native(index,5)==(1116 if index==0 else 1924)
        for index in [2,0xffffffff]:
            with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(index,5)
        assert machine.invoke(1,5)==1924


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
@pytest.mark.parametrize('invalid',['ordinary','argument','null','poison','alias','tls_alias','external','initializer','tls_initializer','externally_initialized','address_space'])
def test_tls_invalid_storage_and_address_contracts_reject(invalid,binary,optimize):
    source=tls_source()
    if invalid=='ordinary':source=source.replace('@tls=thread_local global','@tls=global')
    if invalid in ('argument','null','poison'):
        if invalid=='argument':source=source.replace('i32 %x){','i32 %x,ptr %arg){')
        source=source.replace('ptr @tls)','ptr '+{'argument':'%arg','null':'null','poison':'poison'}[invalid]+')')
    if invalid in ('alias','tls_alias'):
        source=source.replace('ptr @tls)','ptr @alias)')
        source+='\n@alias='+('thread_local ' if invalid=='tls_alias' else '')+'alias i32,ptr @tls\n'
    if invalid=='external':source=source.replace('@tls=thread_local global i32 7','@tls=external thread_local global i32')
    if invalid in ('initializer','tls_initializer'):
        source+='\n@p='+('thread_local ' if invalid=='tls_initializer' else '')+'global ptr @tls\n'
        source=source.replace('%old=load','%q=load ptr,ptr @p\n%old=load')
    if invalid=='externally_initialized':source=source.replace('thread_local global','thread_local externally_initialized global')
    if invalid=='address_space':source='''@tls=thread_local addrspace(1) global i32 7
define i32 @compute(){%r=load i32,ptr addrspace(1) @tls
ret i32 %r}'''
    with pytest.raises(LLVMError):compile_ir(bitcode(source) if binary else source,function='compute',optimize=optimize)


def test_tls_readonly_and_memory_budget(tmp_path):
    source=tls_source().replace('thread_local global','thread_local constant')
    program=compile_ir(source,function='compute')
    assert evaluate(program,[5])==((12,),{'trap.readonly_memory'})
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='readonly_memory'):machine.invoke(5)
    with pytest.raises(ResourceLimit,match='max_memory_bytes'):
        compile_ir(tls_source(128),function='compute',limits=Limits(max_memory_bytes=8))


def test_tls_keyword_names_and_character_initializers(tmp_path):
    source='''@"thread_local"=global i32 7,!thread_local !0
@tls=thread_local global [4 x i8] c"@tls",align 4
define i8 @compute(){%ordinary=load i32,ptr @"thread_local"
%r=load i8,ptr @tls
ret i8 %r}
!0=!{i32 7}'''
    with native_tls(tmp_path,source) as native,font(tmp_path,source,function='compute') as machine:
        assert machine.invoke()==native()==64
        assert machine.manifest['thread_local_globals']=={'tls':'generaldynamic'}


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_module_constructor_initializes_the_current_tls_instance(binary,optimize,tmp_path):
    source='''@tls=thread_local global i32 7,align 4
@llvm.global_ctors=appending global [1 x {i32,ptr,ptr}] [{i32,ptr,ptr} {i32 65535,ptr @initialize,ptr null}]
declare ptr @llvm.threadlocal.address.p0(ptr)
define internal void @initialize(){
%p=call ptr @llvm.threadlocal.address.p0(ptr @tls)
%old=load i32,ptr %p
%new=add i32 %old,10
store i32 %new,ptr %p
ret void}
define i32 @compute(){%p=call ptr @llvm.threadlocal.address.p0(ptr @tls)
%r=load i32,ptr %p
ret i32 %r}
define i32 @native_entry(){call void @initialize()
%r=call i32 @compute()
ret i32 %r}'''
    # dlopen runs the module constructor on the loading thread. Explicitly run
    # it once on each fresh native worker to match a shape's fresh module.
    with native_tls(tmp_path,source,function='native_entry') as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for _ in range(3):assert machine.invoke()==native()==17


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_clang_tls_storage_pointers_and_callbacks(level,binary,optimize,tmp_path):
    clang=shutil.which('clang')
    if not clang:pytest.skip('Clang unavailable')
    base=[clang,'-std=c11',f'-O{level}','-Xclang','-disable-lifetime-markers',str(HERE/'examples/thread-local.c')]
    path=tmp_path/('tls.bc' if binary else 'tls.ll')
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'tls.so'
    subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library));rng=random.Random(688)
    for name,arity in [('tls_accumulate',1),('tls_pointer',2),('tls_callback',2)]:
        reference=getattr(native,name);reference.argtypes=[ctypes.c_uint32]*arity;reference.restype=ctypes.c_uint32
        with font(tmp_path,path,function=name,optimize=optimize,limits=Limits(max_memory_bytes=128,max_call_depth=5)) as machine:
            assert machine.manifest.get('thread_local_globals')
            for values in [[0]*arity,[0xffffffff]*arity,[5]*arity]+[[rng.getrandbits(32) for _ in range(arity)] for _ in range(4)]:
                assert machine.invoke(*values)==in_thread(reference,*values),(name,values)


TLS_DEMOS=[d for d in DEMOS if d[1] in ('thread-local.ll','clang-thread-local.ll')]
@pytest.mark.parametrize('name,source,function,args,expected',TLS_DEMOS)
def test_tls_bitcode_reproduces_fonts(name,source,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/source.replace('.ll','.bc'),function=function,**demo_options(source)) as machine:
        assert machine.invoke(*args)==expected
        bundled=HERE/'fonts'/(name+'.ttf')
        assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()
        assert (tmp_path/'test.json').read_bytes()==bundled.with_suffix('.json').read_bytes()
