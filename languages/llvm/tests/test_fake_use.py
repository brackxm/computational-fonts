# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Single-value LLVM liveness hints, their contracts and frontend output."""
import ctypes
import random
import shutil
import subprocess

import pytest

from test_llvm import HERE, font
from test_bits_hints import bitcode
from test_vectors import native_vector
from test_masked_memory import encode
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap, ExecutionBoundExceeded
from fontcircuit.gsub.circuit import ResourceLimit
from build_examples import DEMOS, demo_options


def source(typ, operand, parameters='', setup='', definitions=''):
    return definitions+f'''\ndeclare void @llvm.fake.use(...)
define i32 @compute({parameters}){{{setup}
call void (...) @llvm.fake.use({typ} {operand})
ret i32 7}}'''


@pytest.mark.parametrize('width',[1,3,8,33,65,128])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_scalar_fake_use_native(width,binary,optimize,tmp_path):
    text=source(f'i{width}','%x',f'i{width} %x')
    with native_vector(tmp_path,text,optimize=optimize) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for x in [0,1,(1<<width)-1,1<<(width-1)]:
            args=encode([x],width)
            assert machine.invoke(*args)==native(*args)==7
        assert machine.manifest['passthrough_intrinsics']==['llvm.fake.use']


@pytest.mark.parametrize('typ,operand,setup,definitions',[
 ('float','1.0','',''),
 ('double','%v','%bits=zext i8 %x to i64\n%v=bitcast i64 %bits to double',''),
 ('i32','poison','',''),
 ('i128','undef','',''),
 ('<3 x i8>','%v','%v=insertelement <3 x i8> poison,i8 %x,i32 1',''),
 ('{i8,i65}','%v','%v=insertvalue {i8,i65} poison,i8 %x,0',''),
 ('[2 x i8]','%v','%v=insertvalue [2 x i8] poison,i8 %x,1',''),
 ('%"has@type"','%v','%v=insertvalue %"has@type" poison,i8 %x,0','%"has@type"=type {i8,ptr}'),
 ('ptr','%p','%p=alloca i8\nstore i8 %x,ptr %p',''),
 ('ptr','poison','',''),
 ('<2 x ptr>','%v','%p=alloca i8\n%v=insertelement <2 x ptr> poison,ptr %p,i32 0',''),
 ('ptr','null','',''),
 ('ptr','@g','','@g=global i8 3'),
 ('ptr','@callback','','define void @callback(){ret void}'),
])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_value_hints_native(typ,operand,setup,definitions,binary,optimize,tmp_path):
    text=source(typ,operand,'i8 %x',setup,definitions)
    with native_vector(tmp_path,text,optimize=optimize) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for x in [0,42,255]:assert machine.invoke(x)==native(x)==7


@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_fake_use_does_not_access_or_mutate_memory(optimize,pointer_model,tmp_path):
    text=(HERE/'examples/fake-use.ll').read_text()
    with native_vector(tmp_path,text,function='fake_use_pointer',optimize=optimize) as native,font(tmp_path,text,function='fake_use_pointer',pointer_model=pointer_model,optimize=optimize) as machine:
        for index in [0,1,2,0xffffffff]:
            for x in [0,42,0xffffffff]:assert machine.invoke(x,index)==native(x,index)==x


@pytest.mark.parametrize('optimize',[False,True])
def test_fake_use_does_not_grant_pointer_authority(optimize,tmp_path):
    text='''declare void @llvm.fake.use(...)
define i32 @compute(i64 %raw,i32 %x){%a=alloca i32,align 4
store i32 %x,ptr %a
call void (...) @llvm.fake.use(ptr %a)
%p=inttoptr i64 %raw to ptr
%r=load i32,ptr %p
ret i32 %r}'''
    with font(tmp_path,text,function='compute',pointer_model='virtual',optimize=optimize) as machine:
        with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(1<<32,42)


def test_fake_use_retains_guarded_noundef_contracts(tmp_path):
    with font(tmp_path,HERE/'examples/fake-use.ll',function='fake_use_guard') as machine:
        assert machine.invoke(42,0)==42
        with pytest.raises(WasmTrap,match='undefined_behavior'):machine.invoke(42,1)
        assert machine.invoke(19,0)==19


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_fake_use_does_not_remove_actual_load_faults(pointer_model,tmp_path):
    text=source('i32','%v',setup='%v=load i32,ptr null')
    with font(tmp_path,text,function='compute',pointer_model=pointer_model) as machine:
        with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke()


@pytest.mark.parametrize('optimize',[False,True])
def test_marked_loops_keep_execution_budget(optimize,tmp_path):
    text='''declare void @llvm.fake.use(...)
define i32 @compute(i1 %run){br i1 %run,label %loop,label %done
loop:%v=phi i32 [0,%0],[%next,%loop]
%next=add i32 %v,1
call void (...) @llvm.fake.use(i32 %next)
br label %loop
done:ret i32 7}'''
    with font(tmp_path,text,function='compute',optimize=optimize,limits=Limits(max_steps=4)) as machine:
        assert machine.invoke(0)==7
        with pytest.raises(ExecutionBoundExceeded,match='steps'):machine.invoke(1)
        assert machine.invoke(0)==7


@pytest.mark.parametrize('invalid',['zero','two','fixed','bfloat','wide','lanes','address_space','external','bundle','varargs','indirect'])
@pytest.mark.parametrize('optimize',[False,True])
def test_invalid_fake_use_profiles(invalid,optimize):
    if invalid in ('zero','two'):
        operand='' if invalid=='zero' else 'i32 %x,i32 %x'
        text='declare void @llvm.fake.use(...)\ndefine i32 @compute(i32 %x){call void (...) @llvm.fake.use('+operand+')\nret i32 %x}'
    elif invalid=='fixed':text='declare void @llvm.fake.use(i32)\ndefine i32 @compute(i32 %x){call void @llvm.fake.use(i32 %x)\nret i32 %x}'
    elif invalid=='bfloat':text=source('bfloat','1.0')
    elif invalid=='wide':text=source('i129','0')
    elif invalid=='lanes':text=source('<17 x i8>','zeroinitializer')
    elif invalid=='address_space':text=source('ptr addrspace(1)','null')
    elif invalid=='external':text=source('ptr','@g',definitions='@g=external global i8')
    elif invalid=='bundle':text=source('i32','7').replace('i32 7)','i32 7) ["deopt"(i32 0)]')
    elif invalid=='varargs':text='declare void @other(...)\ndefine i32 @compute(){call void (...) @other(i32 7)\nret i32 7}'
    else:text='declare void @llvm.fake.use(...)\ndefine i32 @compute(){%p=select i1 true,ptr @llvm.fake.use,ptr @llvm.fake.use\ncall void (...) %p(i32 7)\nret i32 7}'
    with pytest.raises((LLVMError,ResourceLimit)):compile_ir(text,function='compute',optimize=optimize)


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_actual_clang_variable_liveness(level,binary,optimize,tmp_path):
    compiler=shutil.which('clang')
    if not compiler:pytest.skip('Clang unavailable')
    base=[compiler,'-std=c11',f'-O{level}','-fextend-variable-liveness',str(HERE/'examples/fake-use.c')]
    path=tmp_path/('source.bc' if binary else 'source.ll')
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'native.so';subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library));rng=random.Random(718)
    for name,count in [('live_scalar',1),('live_pointer',2)]:
        reference=getattr(native,name);reference.argtypes=[ctypes.c_uint32]*count;reference.restype=ctypes.c_uint32
        with font(tmp_path,path,function=name,optimize=optimize) as machine:
            assert 'llvm.fake.use' in machine.manifest['passthrough_intrinsics']
            for x in [0,42,0xffffffff]+[rng.getrandbits(32) for _ in range(8)]:
                for choose in [0,1,0xffffffff] if count==2 else [0]:
                    args=(x,choose) if count==2 else (x,)
                    assert machine.invoke(*args)==reference(*args)


FAKE_USE_DEMOS=[d for d in DEMOS if 'fake-use' in d[1]]
@pytest.mark.parametrize('name,path,function,args,expected',FAKE_USE_DEMOS)
def test_fake_use_bitcode_reproduces_bundled_fonts(name,path,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/path.replace('.ll','.bc'),function=function,**demo_options(path)) as machine:
        assert machine.invoke(*args)==expected
        assert (tmp_path/'test.ttf').read_bytes()==(HERE/'fonts'/(name+'.ttf')).read_bytes()
        assert (tmp_path/'test.json').read_bytes()==(HERE/'fonts'/(name+'.json')).read_bytes()
