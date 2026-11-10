# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Integer, pointer and local annotations preserve data and isolate provenance."""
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
from fontcircuit.runtime import WasmTrap
from fontcircuit.gsub.circuit import ResourceLimit
from build_examples import DEMOS, demo_options


PTR='llvm.ptr.annotation.p0.p0'
VAR='llvm.var.annotation.p0.p0'
MARKERS=f'declare ptr @{PTR}(ptr,ptr,ptr,i32,ptr)\ndeclare void @{VAR}(ptr,ptr,ptr,i32,ptr)\n'


def integer_source(width=32,value='%x',aux='ptr poison,ptr undef,i32 poison',setup='',result=None):
    return f'''declare i{width} @llvm.annotation.i{width}.p0(i{width},ptr,ptr,i32)
define i{width} @compute(i{width} %x){{{setup}
%r=call i{width} @llvm.annotation.i{width}.p0(i{width} {value},{aux})
ret i{width} {result or '%r'}}}'''


@pytest.mark.parametrize('width',[1,3,8,33,65,128])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_integer_annotations_preserve_only_value_native(width,binary,optimize,tmp_path):
    text=integer_source(width)
    with native_vector(tmp_path,text,optimize=optimize) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for x in [0,1,(1<<width)-1,1<<(width-1)]:
            args=encode([x],width)
            assert machine.invoke(*args)==native(*args)==(args[0] if len(args)==1 else tuple(args))
        assert machine.manifest.get('annotation_model')=='identity-and-local-marker-v1' or optimize


@pytest.mark.parametrize('mode',['literal','overflow','unused','freeze'])
def test_first_operand_poison_and_unused_results(mode,tmp_path):
    setup='%v=add nsw i8 127,1' if mode=='overflow' else ''
    value='%v' if mode=='overflow' else 'poison'
    text=integer_source(8,value=value,setup=setup,result='7' if mode=='unused' else None)
    if mode=='freeze':text=text.replace('ret i8 %r','%f=freeze i8 %r\nret i8 %f')
    with font(tmp_path,text,function='compute') as machine:
        if mode in ('literal','overflow'):
            with pytest.raises(WasmTrap,match='poison_result'):machine.invoke(42)
        else:assert machine.invoke(42)==(7 if mode=='unused' else 0)


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_annotations_preserve_callback_and_pointer_byte_payload_native(pointer_model,binary,optimize,tmp_path):
    text=(HERE/'examples/annotations.ll').read_text()
    for name,count in [('annotation_callback',2),('annotation_pointer_bytes',1)]:
        path=tmp_path/name;path.mkdir()
        with native_vector(path,text,function=name,optimize=optimize) as native,font(path,bitcode(text) if binary else text,function=name,pointer_model=pointer_model,optimize=optimize) as machine:
            for x in [0,42,0xffffffff]:
                for choose in [0,1] if count==2 else [0]:
                    args=(x,choose) if count==2 else (x,)
                    assert machine.invoke(*args)==native(*args)
            if optimize and name=='annotation_pointer_bytes' and pointer_model=='opaque':
                assert machine.manifest['optimization_skipped']['reason']=='annotation-pointer-payloads'
            elif optimize:assert machine.manifest['optimized']


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_pointer_annotations_ignore_auxiliary_poison_native(pointer_model,tmp_path):
    text=MARKERS+f'''define i32 @compute(i32 %x){{%p=alloca i32
store i32 %x,ptr %p
%q=call ptr @{PTR}(ptr %p,ptr poison,ptr poison,i32 poison,ptr poison)
%r=load i32,ptr %q
ret i32 %r}}'''
    with native_vector(tmp_path,text) as native,font(tmp_path,text,function='compute',pointer_model=pointer_model) as machine:
        for x in [0,42,0xffffffff]:assert machine.invoke(x)==native(x)==x


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_variable_annotations_do_not_access_poison_or_null_pointers_native(pointer_model,tmp_path):
    text=MARKERS+f'''define i32 @compute(i32 %x){{
call void @{VAR}(ptr poison,ptr poison,ptr poison,i32 poison,ptr poison)
call void @{VAR}(ptr null,ptr null,ptr null,i32 0,ptr null)
ret i32 %x}}'''
    with native_vector(tmp_path,text) as native,font(tmp_path,text,function='compute',pointer_model=pointer_model) as machine:
        assert machine.invoke(42)==native(42)==42


@pytest.mark.parametrize('optimize',[False,True])
def test_auxiliary_addresses_do_not_grant_integer_pointer_authority(optimize,tmp_path):
    text='''declare i64 @llvm.annotation.i64.p0(i64,ptr,ptr,i32)
define i32 @compute(i64 %raw,i32 %x){%p=alloca i32
store i32 %x,ptr %p
%a=call i64 @llvm.annotation.i64.p0(i64 %raw,ptr %p,ptr %p,i32 0)
%q=inttoptr i64 %a to ptr
%r=load i32,ptr %q
ret i32 %r}'''
    with font(tmp_path,text,function='compute',pointer_model='virtual',optimize=optimize) as machine:
        with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(1<<32,42)


@pytest.mark.parametrize('optimize',[False,True])
def test_first_operand_integer_pointer_authority_is_preserved(optimize,tmp_path):
    text='''declare i64 @llvm.annotation.i64.p0(i64,ptr,ptr,i32)
define i32 @compute(i32 %x){%p=alloca i32
store i32 %x,ptr %p
%a=ptrtoint ptr %p to i64
%b=call i64 @llvm.annotation.i64.p0(i64 %a,ptr null,ptr null,i32 0)
%q=inttoptr i64 %b to ptr
%r=load i32,ptr %q
ret i32 %r}'''
    with font(tmp_path,text,function='compute',pointer_model='virtual',optimize=optimize) as machine:
        assert machine.invoke(42)==42


@pytest.mark.parametrize('site',['first','auxiliary','variable'])
@pytest.mark.parametrize('contract',['call','declaration'])
def test_guarded_noundef_contracts_and_declaration_refinement(site,contract,tmp_path):
    declaration='declare i32 @llvm.annotation.i32.p0(i32,ptr,ptr,i32)\n'
    if site=='variable':declaration=MARKERS;call=f'call void @{VAR}(ptr noundef poison,ptr null,ptr null,i32 0,ptr null)'
    else:
        first='i32 noundef poison' if site=='first' else 'i32 %x'
        auxiliary='ptr noundef poison' if site=='auxiliary' else 'ptr null'
        call=f'%q=call i32 @llvm.annotation.i32.p0({first},{auxiliary},ptr null,i32 0)'
    text=declaration+'define i32 @compute(i32 %x,i1 %run){br i1 %run,label %use,label %done\nuse:'+call+'\nbr label %done\ndone:ret i32 %x}'
    if contract=='declaration':
        text=text.replace('noundef poison','poison')
        if site=='first':text=text.replace('.p0(i32,ptr,ptr,i32)','.p0(i32 noundef,ptr,ptr,i32)')
        elif site=='auxiliary':text=text.replace('.p0(i32,ptr,ptr,i32)','.p0(i32,ptr noundef,ptr,i32)')
        else:text=text.replace('.p0.p0(ptr,ptr,ptr,i32,ptr)','.p0.p0(ptr noundef,ptr,ptr,i32,ptr)')
    with font(tmp_path,text,function='compute') as machine:
        assert machine.invoke(42,0)==42
        if contract=='call':
            with pytest.raises(WasmTrap,match='undefined_behavior'):machine.invoke(42,1)
        else:
            # LLVM 20's intrinsic upgrader resets declaration attributes,
            # refining the source's undefined behavior even without passes.
            assert machine.invoke(42,1)==42
        assert machine.invoke(19,0)==19


@pytest.mark.parametrize('contract',['call','declaration'])
def test_annotation_result_range_follows_retained_contracts(contract,tmp_path):
    text=integer_source(8,aux='ptr null,ptr null,i32 0').replace(('call' if contract=='call' else 'declare')+' i8 @',('call' if contract=='call' else 'declare')+' range(i8 0,2) i8 @')
    with font(tmp_path,text,function='compute') as machine:
        assert machine.invoke(1)==1
        if contract=='call':
            with pytest.raises(WasmTrap,match='poison_result'):machine.invoke(2)
        else:assert machine.invoke(2)==2


@pytest.mark.parametrize('optimize',[False,True])
def test_annotation_globals_keep_closed_memory_and_resource_profile(optimize,tmp_path):
    text='@s=private constant [80 x i8] zeroinitializer\n'+integer_source(aux='ptr @s,ptr @s,i32 0')
    with pytest.raises(ResourceLimit):compile_ir(text,function='compute',optimize=optimize)
    with font(tmp_path,text,function='compute',optimize=optimize,limits=Limits(max_memory_bytes=128)) as machine:
        assert machine.invoke(42)==42


@pytest.mark.parametrize('invalid',['wide','vector','float','first_space','auxiliary_space','line_width','arity','external','byval'])
@pytest.mark.parametrize('optimize',[False,True])
def test_invalid_annotation_profiles(invalid,optimize):
    if invalid=='wide':text=integer_source(129)
    elif invalid in ('vector','float'):
        typ='<2 x i8>' if invalid=='vector' else 'float'
        suffix='v2i8' if invalid=='vector' else 'f32'
        value='zeroinitializer' if invalid=='vector' else '1.0'
        text=f'declare {typ} @llvm.annotation.{suffix}.p0({typ},ptr,ptr,i32)\ndefine i32 @compute(){{%a=call {typ} @llvm.annotation.{suffix}.p0({typ} {value},ptr null,ptr null,i32 0)\nret i32 7}}'
    elif invalid=='first_space':text=MARKERS.replace('ptr @'+PTR,'ptr addrspace(1) @'+PTR).replace('(ptr,ptr','(ptr addrspace(1),ptr')+f'define void @compute(){{%p=call ptr addrspace(1) @{PTR}(ptr addrspace(1) null,ptr null,ptr null,i32 0,ptr null)\nret void}}'
    elif invalid=='auxiliary_space':text=integer_source().replace('i32.p0','i32.p1').replace(',ptr,ptr,i32',',ptr addrspace(1),ptr addrspace(1),i32').replace('ptr poison,ptr undef','ptr addrspace(1) poison,ptr addrspace(1) undef')
    elif invalid=='line_width':text=integer_source(aux='ptr null,ptr null,i64 0').replace('ptr,i32)','ptr,i64)')
    elif invalid=='arity':text=MARKERS+f'define void @compute(){{call void @{VAR}(ptr null,ptr null,ptr null,i32 0)\nret void}}'
    elif invalid=='external':text='@s=external constant i8\n'+integer_source(aux='ptr @s,ptr null,i32 0')
    else:text=MARKERS+f'define void @compute(){{%p=alloca i8\ncall void @{VAR}(ptr byval(i8) %p,ptr null,ptr null,i32 0,ptr null)\nret void}}'
    with pytest.raises((LLVMError,ResourceLimit)):compile_ir(text,function='compute',optimize=optimize)


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_actual_clang_builtin_and_local_field_annotations(level,binary,optimize,tmp_path):
    compiler=shutil.which('clang')
    if not compiler:pytest.skip('Clang unavailable')
    base=[compiler,'-std=c11',f'-O{level}',str(HERE/'examples/annotations.c')]
    path=tmp_path/('source.bc' if binary else 'source.ll')
    subprocess.run(base+['-Xclang','-disable-llvm-passes','-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'native.so';subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library));rng=random.Random(813)
    for name in ['annotated_value','annotated_variable','annotated_field']:
        reference=getattr(native,name);reference.argtypes=[ctypes.c_uint32];reference.restype=ctypes.c_uint32
        with font(tmp_path,path,function=name,optimize=optimize,limits=Limits(max_steps=8,max_memory_bytes=128)) as machine:
            for x in [0,42,0xffffffff]+[rng.getrandbits(32) for _ in range(8)]:assert machine.invoke(x)==reference(x)


ANNOTATION_DEMOS=[d for d in DEMOS if d[1] in ('annotations.ll','clang-annotations.ll')]
@pytest.mark.parametrize('name,path,function,args,expected',ANNOTATION_DEMOS)
def test_annotation_bitcode_reproduces_bundled_fonts(name,path,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/path.replace('.ll','.bc'),function=function,**demo_options(path)) as machine:
        assert machine.invoke(*args)==expected
        assert (tmp_path/'test.ttf').read_bytes()==(HERE/'fonts'/(name+'.ttf')).read_bytes()
        assert (tmp_path/'test.json').read_bytes()==(HERE/'fonts'/(name+'.json')).read_bytes()
