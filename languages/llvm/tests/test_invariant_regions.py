# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Conservative immutable-region markers and actual Clang C++ static constants."""
import random
import shutil
import subprocess

import pytest

from test_llvm import HERE, font
from test_bits_hints import bitcode
from test_vectors import native_vector
from test_masked_memory import encode
from test_checks import driver, invoke_native
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap, ExecutionBoundExceeded
from build_examples import DEMOS, demo_options


START='llvm.invariant.start.p0'
END='llvm.invariant.end.p0'
DECL=f'declare ptr @{START}(i64 immarg,ptr nocapture)\ndeclare void @{END}(ptr,i64 immarg,ptr nocapture)\n'


@pytest.mark.parametrize('width',[1,3,8,33,65,128])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_scalar_regions_and_post_end_writes_native(width,binary,optimize,tmp_path):
    size=(width+7)//8;typ=f'i{width}';result=f'{{{typ},{typ}}}'
    text=DECL+f'''define {result} @compute({typ} %x,{typ} %y){{%p=alloca {typ}
store {typ} %x,ptr %p
%scope=call ptr @{START}(i64 {size},ptr %p)
%before=load {typ},ptr %p
call void @{END}(ptr %scope,i64 {size},ptr %p)
store {typ} %y,ptr %p
%after=load {typ},ptr %p
%a=insertvalue {result} poison,{typ} %before,0
%r=insertvalue {result} %a,{typ} %after,1
ret {result} %r}}'''
    with native_vector(tmp_path,text,optimize=optimize) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for x,y in [(0,1),((1<<width)-1,0),(1<<(width-1),(1<<width)-1)]:
            args=encode([x,y],width)
            assert machine.invoke(*args)==native(*args)==tuple(args)
        assert machine.manifest.get('invariant_model')=='conservative-regions-v1' or optimize


@pytest.mark.parametrize('name,count',[('invariant_local',2),('invariant_branch',2),('invariant_pointer_copy',1)])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_local_branch_and_pointer_regions_native(name,count,pointer_model,binary,optimize,tmp_path):
    text=(HERE/'examples/invariant-regions.ll').read_text();rng=random.Random(921)
    with native_vector(tmp_path,text,function=name,optimize=optimize) as native,font(tmp_path,bitcode(text) if binary else text,function=name,pointer_model=pointer_model,optimize=optimize) as machine:
        for _ in range(10):
            args=tuple(rng.getrandbits(1 if i==1 and name=='invariant_branch' else 32) for i in range(count))
            assert machine.invoke(*args)==native(*args)


@pytest.mark.parametrize('mode',['variable','empty'])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('optimize',[False,True])
def test_variable_and_empty_regions_native(mode,pointer_model,optimize,tmp_path):
    if mode=='variable':
        text=DECL+f'''define i32 @compute(i32 %count,i32 %x){{%p=alloca i32,i32 %count
store i32 %x,ptr %p
%scope=call ptr @{START}(i64 -1,ptr %p)
%r=load i32,ptr %p
call void @{END}(ptr %scope,i64 -1,ptr %p)
ret i32 %r}}'''
    else:text=DECL+f'define i32 @compute(i32 %count,i32 %x){{%scope=call ptr @{START}(i64 0,ptr null)\ncall void @{END}(ptr %scope,i64 0,ptr null)\nret i32 %x}}'
    with native_vector(tmp_path,text,optimize=optimize) as native,font(tmp_path,text,function='compute',pointer_model=pointer_model,optimize=optimize) as machine:
        for count in [1,2,4]:assert machine.invoke(count,42)==native(count,42)==42


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('optimize',[False,True])
def test_nested_regions_and_interior_pointers_native(pointer_model,optimize,tmp_path):
    text=DECL+f'''define i32 @compute(i32 %x){{%p=alloca [2 x i32]
store [2 x i32] zeroinitializer,ptr %p
%q=getelementptr [2 x i32],ptr %p,i32 0,i32 1
store i32 %x,ptr %q
%outer=call ptr @{START}(i64 8,ptr %p)
%inner=call ptr @{START}(i64 4,ptr %q)
%r=load i32,ptr %q
call void @{END}(ptr %inner,i64 4,ptr %q)
call void @{END}(ptr %outer,i64 8,ptr %p)
store i32 7,ptr %q
ret i32 %r}}'''
    with native_vector(tmp_path,text,optimize=optimize) as native,font(tmp_path,text,function='compute',pointer_model=pointer_model,optimize=optimize) as machine:
        for x in [0,42,0xffffffff]:assert machine.invoke(x)==native(x)==x


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('optimize',[False,True])
def test_repeated_loop_regions_native(pointer_model,optimize,tmp_path):
    text=DECL+f'''define i32 @compute(i32 %x,i32 %input){{
entry:%p=alloca i32
%n=and i32 %input,3
%count=add i32 %n,1
br label %loop
loop:%i=phi i32 [0,%entry],[%next,%loop]
%sum=phi i32 [0,%entry],[%total,%loop]
%value=add i32 %x,%i
store i32 %value,ptr %p
%scope=call ptr @{START}(i64 4,ptr %p)
%r=load i32,ptr %p
call void @{END}(ptr %scope,i64 4,ptr %p)
%total=add i32 %sum,%r
%next=add i32 %i,1
%more=icmp ult i32 %next,%count
br i1 %more,label %loop,label %done
done:ret i32 %total}}'''
    with native_vector(tmp_path,text,optimize=optimize) as native,font(tmp_path,text,function='compute',pointer_model=pointer_model,optimize=optimize,limits=Limits(max_steps=6)) as machine:
        for n in range(4):
            for x in [0,42,0xffffffff]:
                expected=((n+1)*x+n*(n+1)//2)&0xffffffff
                assert machine.invoke(x,n)==native(x,n)==expected


def test_permanent_region_and_poison_support_diagnostic(tmp_path):
    text=DECL+f'''define i32 @compute(i32 %x,i1 %run){{br i1 %run,label %yes,label %done
yes:%scope=call ptr @{START}(i64 4,ptr poison)
br label %done
done:ret i32 %x}}'''
    with font(tmp_path,text,function='compute') as machine:
        assert machine.invoke(42,0)==42
        with pytest.raises(WasmTrap,match='unsupported_poison_invariant'):machine.invoke(42,1)
        assert machine.invoke(19,0)==19
    text=text.replace('ptr poison','ptr noundef poison')
    with font(tmp_path,text,function='compute') as machine:
        with pytest.raises(WasmTrap,match='undefined_behavior'):machine.invoke(42,1)


@pytest.mark.parametrize('optimize',[False,True])
def test_invariant_markers_preserve_selected_infinite_path_bounds(optimize,tmp_path):
    text=DECL+f'''define i32 @compute(i1 %run){{%p=alloca i32
store i32 7,ptr %p
br i1 %run,label %loop,label %done
loop:%scope=call ptr @{START}(i64 4,ptr %p)
call void @{END}(ptr %scope,i64 4,ptr %p)
br label %loop
done:ret i32 7}}'''
    with font(tmp_path,text,function='compute',optimize=optimize,limits=Limits(max_steps=4)) as machine:
        assert machine.invoke(0)==7
        with pytest.raises(ExecutionBoundExceeded,match='steps'):machine.invoke(1)
        assert machine.invoke(0)==7


def test_actual_memory_faults_are_not_suppressed_by_invariant_markers(tmp_path):
    text=DECL+f'''define i32 @compute(i1 %run){{br i1 %run,label %yes,label %done
yes:%scope=call ptr @{START}(i64 4,ptr null)
%r=load i32,ptr null
call void @{END}(ptr %scope,i64 4,ptr null)
ret i32 %r
done:ret i32 7}}'''
    with font(tmp_path,text,function='compute') as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(1)
        assert machine.invoke(0)==7


@pytest.mark.parametrize('invalid',['size','pointer','alias_pointer','unknown','integer','load','store','return','select','helper','result_contract','token_contract','external','dynamic_size','address_space','abi'])
@pytest.mark.parametrize('optimize',[False,True])
def test_invalid_invariant_descriptor_profiles(invalid,optimize):
    setup='%p=alloca i32\n%q=alloca i32\n'
    start=f'%scope=call ptr @{START}(i64 4,ptr %p)\n'
    end=f'call void @{END}(ptr %scope,i64 4,ptr %p)\n'
    result='ret i32 7';extra='';parameters=''
    if invalid=='size':end=end.replace('i64 4','i64 8')
    elif invalid=='pointer':end=end.replace('ptr %p','ptr %q')
    elif invalid=='alias_pointer':setup+='%z=getelementptr i32,ptr %p,i32 0\n';end=end.replace('ptr %p','ptr %z')
    elif invalid=='unknown':end=end.replace('ptr %scope','ptr null')
    elif invalid=='integer':end='%bits=ptrtoint ptr %scope to i64\n'
    elif invalid=='load':end='%value=load i8,ptr %scope\n'
    elif invalid=='store':end='store ptr %scope,ptr %q\n'
    elif invalid=='return':end='';result='ret ptr %scope'
    elif invalid=='select':end='%s=select i1 true,ptr %scope,ptr null\n'+end.replace('ptr %scope','ptr %s')
    elif invalid=='helper':end='call void @helper(ptr %scope)\n';extra='define void @helper(ptr %x){ret void}\n'
    elif invalid=='result_contract':start=start.replace('call ptr','call nonnull ptr')
    elif invalid=='token_contract':end=end.replace('ptr %scope','ptr nonnull %scope')
    elif invalid=='external':setup='';start=start.replace('ptr %p','ptr @g');end=end.replace('ptr %p','ptr @g');extra='@g=external global i32\n'
    elif invalid=='dynamic_size':parameters='i64 %size';start=start.replace('i64 4','i64 %size')
    elif invalid=='address_space':start=start.replace(START,'llvm.invariant.start.p1').replace('ptr %p','ptr addrspace(1) null');extra='declare ptr @llvm.invariant.start.p1(i64,ptr addrspace(1))\n'
    else:start=start.replace('ptr %p','ptr byval(i32) %p')
    text=DECL+extra+('define ptr' if invalid=='return' else 'define i32')+' @compute('+parameters+'){'+setup+start+end+result+'}'
    with pytest.raises(LLVMError):compile_ir(text,function='compute',optimize=optimize,pointer_model='virtual')


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_actual_clang_cpp_const_statics_in_fresh_processes(level,binary,optimize,tmp_path):
    compiler=shutil.which('clang++');c_compiler=shutil.which('clang')
    if not compiler or not c_compiler:pytest.skip('Clang C/C++ unavailable')
    base=[compiler,'-std=c++17',f'-O{level}','-fno-exceptions','-fno-rtti',str(HERE/'examples/invariant-regions.cpp')]
    path=tmp_path/('source.bc' if binary else 'source.ll')
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    for name in ['invariant_static','invariant_record']:
        main=tmp_path/(name+'.c');main.write_text(driver(name,2))
        obj=tmp_path/(name+'.o');subprocess.run([c_compiler,'-c',str(main),'-o',str(obj)],check=True,capture_output=True)
        executable=tmp_path/name;subprocess.run(base+[str(obj),'-o',str(executable)],check=True,capture_output=True)
        with font(tmp_path,path,function=name,optimize=optimize,limits=Limits(max_steps=12)) as machine:
            for x,y in [(0,0),(42,19),(0xffffffff,0xffffffff),(123,456)]:
                expected=(((x+7)&0xffffffff)*101 if name=='invariant_static' else x*100+y)&0xffffffff
                assert machine.invoke(x,y)==invoke_native(executable,[x,y])==expected
            if level==1:assert machine.manifest.get('invariant_model')=='conservative-regions-v1' or optimize


INVARIANT_DEMOS=[d for d in DEMOS if 'invariant-regions' in d[1]]
@pytest.mark.parametrize('name,path,function,args,expected',INVARIANT_DEMOS)
def test_invariant_bitcode_reproduces_bundled_fonts(name,path,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/path.replace('.ll','.bc'),function=function,**demo_options(path)) as machine:
        assert machine.invoke(*args)==expected
        assert (tmp_path/'test.ttf').read_bytes()==(HERE/'fonts'/(name+'.ttf')).read_bytes()
        assert (tmp_path/'test.json').read_bytes()==(HERE/'fonts'/(name+'.json')).read_bytes()
