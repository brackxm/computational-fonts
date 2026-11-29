# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Scoped alias declarations, conservative unrolling and metadata validation."""
import ctypes
import json
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font
from test_bits_hints import bitcode
from test_vectors import native_vector
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap, ExecutionBoundExceeded
from fontcircuit.gsub.circuit import ResourceLimit
from build_examples import DEMOS, demo_options


DECL='declare void @llvm.experimental.noalias.scope.decl(metadata)\n'
CALL='call void @llvm.experimental.noalias.scope.decl(metadata !2)'
GRAPH='''!0=distinct !{!0,!"domain"}
!1=distinct !{!1,!0,!"scope"}
!2=!{!1}'''
GRAPHS=[
 GRAPH,
 '!0=!{!"domain"}\n!1=!{!"scope",!0}\n!2=!{!1}',
 '!0=distinct !{!0}\n!1=distinct !{!1,!0}\n!2=distinct !{!1}',
 '!0=!{!"",!"description"}\n!1=!{!"",!0,!"scope description"}\n!2=!{!1}',
 '!0=distinct !{!0,!"volatile@domain"}\n!1=distinct !{!1,!0,!"quote\\22slash\\5C\\FF"}\n!2=!{!1}',
]


@pytest.mark.parametrize('graph',GRAPHS)
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_scope_and_domain_forms_native(graph,binary,optimize,tmp_path):
    text=DECL+'define i32 @compute(i32 %x){'+CALL+'\n%r=add i32 %x,3\nret i32 %r}\n'+graph
    with native_vector(tmp_path,text,optimize=optimize) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for x in [0,42,0xffffffff]:assert machine.invoke(x)==native(x)==(x+3)&0xffffffff
        assert machine.manifest.get('noalias_scope_model')=='conservative-noop-v1' or optimize
        if 'noalias_scope_model' in machine.manifest:
            assert machine.manifest['noalias_scope_declarations']==machine.manifest['noalias_scopes']==machine.manifest['noalias_domains']==1


@pytest.mark.parametrize('name,count',[('scope_shift',1),('scope_branch',2),('scope_callback',2)])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_loop_branch_and_callback_scopes_native(name,count,pointer_model,binary,optimize,tmp_path):
    text=(HERE/'examples/noalias-scopes.ll').read_text();rng=random.Random(881)
    with native_vector(tmp_path,text,function=name,optimize=optimize) as native,font(tmp_path,bitcode(text) if binary else text,function=name,pointer_model=pointer_model,optimize=optimize,limits=Limits(max_steps=4)) as machine:
        for x in [0,42,0xffffffff]+[rng.getrandbits(32) for _ in range(8)]:
            for choose in [0,1] if count==2 else [0]:
                args=(x,choose) if count==2 else (x,)
                expected=(x+2)&0xffffffff if name=='scope_shift' else native(*args)
                assert machine.invoke(*args)==native(*args)==expected


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_module_metadata_slots_and_distinct_helper_domains(binary,optimize,tmp_path):
    text=DECL+'''define i32 @unused(i32 %x){call void @llvm.experimental.noalias.scope.decl(metadata !2)
ret i32 %x}
define i32 @first(i32 %x){call void @llvm.experimental.noalias.scope.decl(metadata !5)
%a=add i32 %x,1
ret i32 %a}
define i32 @second(i32 %x){call void @llvm.experimental.noalias.scope.decl(metadata !8)
%a=add i32 %x,2
ret i32 %a}
define i32 @compute(i32 %x){%a=call i32 @first(i32 %x)
%b=call i32 @second(i32 %a)
ret i32 %b}
'''+GRAPH+'''
!3=distinct !{!3,!"domain"}
!4=distinct !{!4,!3,!"scope"}
!5=!{!4}
!6=distinct !{!6,!"domain"}
!7=distinct !{!7,!6,!"scope"}
!8=!{!7}'''
    with native_vector(tmp_path,text,optimize=optimize) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for x in [0,42,0xffffffff]:assert machine.invoke(x)==native(x)==(x+3)&0xffffffff
        assert machine.manifest.get('noalias_scope_model')=='conservative-noop-v1' or optimize
        if 'noalias_scope_model' in machine.manifest:
            assert machine.manifest['noalias_scope_declarations']==2
            assert machine.manifest['noalias_scopes']==machine.manifest['noalias_domains']==2


@pytest.mark.parametrize('shape',['same_block','successor','loop','distinct_lists','reordered','switch','indirect','unreachable'])
@pytest.mark.parametrize('optimize',[False,True])
def test_dominating_redeclarations_rejected_before_normalization(shape,optimize):
    if shape=='same_block':body=CALL+'\n'+CALL+'\nret i32 7'
    elif shape=='successor':body=CALL+'\nbr label %next\nnext:'+CALL+'\nret i32 7'
    elif shape=='loop':body=CALL+'\nbr label %loop\nloop:'+CALL+'\nbr i1 %choose,label %loop,label %done\ndone:ret i32 7'
    elif shape=='distinct_lists':body=CALL+'\n'+CALL.replace('!2','!3')+'\nret i32 7'
    elif shape=='reordered':body='br label %b\na:'+CALL+'\nret i32 7\nb:'+CALL+'\nbr label %a'
    elif shape=='switch':body=CALL+'\nswitch i1 %choose,label %done [i1 1,label %use]\nuse:'+CALL+'\nbr label %done\ndone:ret i32 7'
    elif shape=='indirect':body=CALL+'\n%p=select i1 %choose,ptr blockaddress(@compute,%use),ptr blockaddress(@compute,%done)\nindirectbr ptr %p,[label %use,label %done]\nuse:'+CALL+'\nbr label %done\ndone:ret i32 7'
    else:body='ret i32 7\ndead:'+CALL+'\n'+CALL+'\nret i32 9'
    text=DECL+'define i32 @compute(i1 %choose){'+body+'}\n'+GRAPH
    if shape=='distinct_lists':text+='\n!3=distinct !{!1}'
    with pytest.raises(LLVMError,match='dominates another'):compile_ir(text,function='compute',optimize=optimize)


@pytest.mark.parametrize('optimize',[False,True])
def test_nondominating_diamond_and_join_declarations_native(optimize,tmp_path):
    text=DECL+'define i32 @compute(i32 %x,i1 %choose){br i1 %choose,label %a,label %b\na:'+CALL+'\nbr label %done\nb:'+CALL+'\nbr label %done\ndone:'+CALL+'\nret i32 %x}\n'+GRAPH
    with native_vector(tmp_path,text,optimize=optimize) as native,font(tmp_path,text,function='compute',optimize=optimize) as machine:
        for choose in [0,1]:assert machine.invoke(42,choose)==native(42,choose)==42


@pytest.mark.parametrize('invalid',['empty','two','string','value','scope_arity','scope_identity','domain_arity','domain_identity','domain_reference','description','signature','bundle','indirect'])
@pytest.mark.parametrize('optimize',[False,True])
def test_invalid_scope_metadata_profiles(invalid,optimize):
    call=CALL;graph=GRAPH;declaration=DECL
    if invalid=='empty':graph=graph.replace('!2=!{!1}','!2=!{}')
    elif invalid=='two':graph=graph.replace('!2=!{!1}','!2=!{!1,!1}')
    elif invalid=='string':call=CALL.replace('!2','!"scope"')
    elif invalid=='value':call=CALL.replace('!2','i32 %x')
    elif invalid=='scope_arity':graph=graph.replace('!1=distinct !{!1,!0,!"scope"}','!1=distinct !{!1}')
    elif invalid=='scope_identity':graph=graph.replace('!1=distinct !{!1,!0','!1=distinct !{i32 0,!0')
    elif invalid=='domain_arity':graph=graph.replace('!0=distinct !{!0,!"domain"}','!0=distinct !{}')
    elif invalid=='domain_identity':graph=graph.replace('!0=distinct !{!0,','!0=distinct !{i32 0,')
    elif invalid=='domain_reference':graph=graph.replace('!1=distinct !{!1,!0','!1=distinct !{!1,!"domain"')
    elif invalid=='description':graph=graph.replace('!1,!0,!"scope"','!1,!0,i32 0')
    elif invalid=='signature':declaration=DECL.replace('(metadata)','(i32)');call=CALL.replace('metadata !2','i32 0')
    elif invalid=='bundle':call=CALL+' ["deopt"(i32 0)]'
    else:
        call='%p=select i1 true,ptr @llvm.experimental.noalias.scope.decl,ptr null\ncall void %p(metadata !2)'
    text=declaration+'define i32 @compute(i32 %x){'+call+'\nret i32 %x}\n'+graph
    with pytest.raises(LLVMError):compile_ir(text,function='compute',optimize=optimize)


@pytest.mark.parametrize('optimize',[False,True])
def test_scope_metadata_preserves_memory_faults_and_limits(optimize,tmp_path):
    text=DECL+'define i32 @compute(i1 %run){br i1 %run,label %loop,label %done\nloop:'+CALL+'\nbr label %loop\ndone:ret i32 7}\n'+GRAPH
    with font(tmp_path,text,function='compute',optimize=optimize,limits=Limits(max_steps=4,max_memory_bytes=1)) as machine:
        assert machine.invoke(0)==7
        with pytest.raises(ExecutionBoundExceeded,match='steps'):machine.invoke(1)
        assert machine.invoke(0)==7
    text=DECL+'define i32 @compute(){'+CALL+'\n%v=load i32,ptr null\nret i32 %v}\n'+GRAPH
    with font(tmp_path,text,function='compute') as machine:
        with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke()
    text=(HERE/'examples/noalias-scopes.ll').read_text()
    with pytest.raises(ResourceLimit):compile_ir(text,function='scope_shift',limits=Limits(max_memory_bytes=8))


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_actual_clang_inline_restrict_scopes(level,binary,optimize,tmp_path):
    compiler=shutil.which('clang')
    if not compiler:pytest.skip('Clang unavailable')
    base=[compiler,'-std=c11',f'-O{level}',str(HERE/'examples/noalias-scopes.c')]
    path=tmp_path/('source.bc' if binary else 'source.ll')
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'native.so';subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library));rng=random.Random(884)
    for name,count in [('scoped_inline',1),('scoped_pair',2)]:
        reference=getattr(native,name);reference.argtypes=[ctypes.c_uint32]*count;reference.restype=ctypes.c_uint32
        with font(tmp_path,path,function=name,optimize=optimize,limits=Limits(max_steps=10,max_memory_bytes=128)) as machine:
            if level==0:assert machine.manifest['noalias_scopes']==(2 if count==1 else 4)
            for _ in range(10):
                args=tuple(rng.getrandbits(32) for _ in range(count))
                assert machine.invoke(*args)==reference(*args)


SCOPE_DEMOS=[d for d in DEMOS if 'noalias-scopes' in d[1]]
@pytest.mark.parametrize('name,path,function,args,expected',SCOPE_DEMOS)
def test_scope_bitcode_reproduces_bundled_fonts(name,path,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/path.replace('.ll','.bc'),function=function,**demo_options(path)) as machine:
        assert machine.invoke(*args)==expected
        assert (tmp_path/'test.ttf').read_bytes()==(HERE/'fonts'/(name+'.ttf')).read_bytes()
        manifest = (HERE/'fonts'/(name+'.json')).read_bytes()
        expected_manifest = json.loads(manifest)
        version = list(llvm.llvm_version_info)
        if expected_manifest['llvm_version']==version:
            assert (tmp_path/'test.json').read_bytes()==manifest
        else:
            assert machine.manifest == {**expected_manifest, 'llvm_version': version}
