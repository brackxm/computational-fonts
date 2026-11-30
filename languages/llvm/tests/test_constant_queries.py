# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Manifest IR constants and side-effect markers against actual native LLVM."""
import ctypes
import json
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, assert_font_matches_bundle, font
from test_bits_hints import bitcode
from test_vectors import native_vector
from test_masked_memory import encode
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap, ExecutionBoundExceeded
from fontcircuit.gsub.circuit import ResourceLimit
from build_examples import DEMOS, demo_options


def query_source(typ,operand,parameters='',setup='',definitions=''):
    return definitions+f'''\ndeclare i1 @llvm.is.constant.test({typ})
define i1 @compute({parameters}){{{setup}%r=call i1 @llvm.is.constant.test({typ} {operand})
ret i1 %r}}'''


@pytest.mark.parametrize('width',[1,3,8,33,65,128])
@pytest.mark.parametrize('kind',['literal','runtime','poison','undef'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_scalar_manifest_queries_native(width,kind,binary,optimize,tmp_path):
    mask=(1<<width)-1
    operand=str(mask) if kind=='literal' else '%x' if kind=='runtime' else kind
    text=query_source(f'i{width}',operand,f'i{width} %x')
    expected=int(kind=='literal' or (kind in ('undef','poison') and llvm.llvm_version_info<(21,)))
    with native_vector(tmp_path,text,optimize=optimize) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for x in [0,1,mask,1<<(width-1)]:
            args=encode([x],width)
            assert machine.invoke(*args)==native(*args)==expected
        assert machine.manifest.get('constant_query_model')=='manifest-ir-constants' or optimize


CONSTANTS=[
 ('bfloat','1.0','',1),
 ('float','1.0','',1),
 ('double','-0.0','',1),
 ('ptr','null','',1),
 ('ptr','@g','@g=global i32 7',0),
 ('ptr','@alias','@g=global i32 7\n@alias=alias i32,ptr @g',0),
 ('ptr','@cb','define void @cb(){ret void}',0),
 ('ptr','getelementptr (i8,ptr null,i64 7)','',1),
 ('ptr','getelementptr (i8,ptr @g,i64 1)','@g=global i32 7',0),
 ('<3 x i8>','<i8 7,i8 poison,i8 undef>','',int(llvm.llvm_version_info<(21,))),
 ('<2 x ptr>','<ptr null,ptr @g>','@g=global i32 7',0),
 ('{i32,ptr}','{i32 7,ptr null}','',1),
 ('{i32,ptr}','{i32 poison,ptr @g}','@g=global i32 7',0),
 ('[4 x i8]','c"@g\\00x"','',1),
 ('[6 x i8]','c"poison"','',1),
 ('%undef','{i32 7,ptr null}','%undef=type {i32,ptr}',1),
 ('%"type@data"','{i32 7,ptr null}','%"type@data"=type {i32,ptr}',1),
 ('ptr','@"has@sign"','@"has@sign"=private global i32 7',0),
 ('[2 x i65]','[i65 18446744073709551616,i65 poison]','',int(llvm.llvm_version_info<(21,))),
]
@pytest.mark.parametrize('typ,operand,definitions,expected',CONSTANTS)
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_manifest_constant_queries_native(typ,operand,definitions,expected,binary,optimize,tmp_path):
    text=query_source(typ,operand,definitions=definitions)
    with native_vector(tmp_path,text,optimize=optimize) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        assert machine.invoke()==native()==expected


@pytest.mark.parametrize('typ,operand,definitions,expected',[
 ('ptr','inttoptr (i64 7 to ptr)','',1),
 ('i64','ptrtoint (ptr @g to i64)','@g=global i32 7',0),
 ('i64','sub (i64 ptrtoint (ptr @g to i64),i64 ptrtoint (ptr @g to i64))','@g=global i32 7',0),
 ('i64','extractelement (<2 x i64> bitcast (i128 ptrtoint (ptr @g to i128) to <2 x i64>), i32 0)',
  '@g=global i32 7',0),
])
def test_virtual_pointer_expressions_do_not_make_relocations_manifest(typ,operand,definitions,expected,tmp_path):
    text=query_source(typ,operand,definitions=definitions)
    with native_vector(tmp_path,text) as native,font(tmp_path,text,function='compute',pointer_model='virtual') as machine:
        assert machine.invoke()==native()==expected


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_queries_follow_ir_normalization_not_known_runtime_bits(binary,optimize,tmp_path):
    text=(HERE/'examples/constant-queries.ll').read_text()
    with native_vector(tmp_path,text,function='constant_folded',optimize=optimize) as native,font(tmp_path,bitcode(text) if binary else text,function='constant_folded',optimize=optimize) as machine:
        for x in [0,5,0xffffffff]:assert machine.invoke(x)==native(x)==(x+int(optimize))&0xffffffff


def test_constant_internal_arguments_do_not_specialize_parameter_queries(tmp_path):
    text='''declare i1 @llvm.is.constant.i32(i32)
define i1 @helper(i32 %x) noinline {%r=call i1 @llvm.is.constant.i32(i32 %x)
ret i1 %r}
define i1 @compute(){%r=call i1 @helper(i32 7)
ret i1 %r}'''
    with native_vector(tmp_path,text) as native,font(tmp_path,text,function='compute') as machine:
        assert machine.invoke()==native()==0


@pytest.mark.parametrize('optimize',[False,True])
def test_query_result_does_not_borrow_pointer_authority(optimize,tmp_path):
    text='''declare i1 @llvm.is.constant.p0(ptr)
define i32 @compute(i64 %raw,i32 %x){%a=alloca i32,align 4
store i32 %x,ptr %a
%q=call i1 @llvm.is.constant.p0(ptr %a)
%delta=zext i1 %q to i64
%bits=add i64 %raw,%delta
%p=inttoptr i64 %bits to ptr
%r=load i32,ptr %p
ret i32 %r}'''
    with font(tmp_path,text,function='compute',pointer_model='virtual',optimize=optimize) as machine:
        for raw in [0,1<<32,(1<<32)-1]:
            with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(raw,42)


@pytest.mark.parametrize('optimize',[False,True])
def test_queries_do_not_propagate_operand_poison_but_honor_noundef(optimize,tmp_path):
    text=query_source('i32','range(i32 0,1) 7')
    with font(tmp_path,text,function='compute',optimize=optimize) as machine:assert machine.invoke()==1
    text=query_source('i32','noundef poison')
    with font(tmp_path,text,function='compute',optimize=optimize) as machine:
        if machine.manifest.get('constant_query_intrinsics'):
            with pytest.raises(WasmTrap,match='undefined_behavior'):machine.invoke()
        else:
            # LLVM may fold the query before the call contract is lowered.
            assert machine.invoke()==int(llvm.llvm_version_info<(21,))


@pytest.mark.parametrize('optimize',[False,True])
def test_retained_query_noundef_promises_are_guarded_across_calls(optimize,tmp_path):
    text='''declare i1 @llvm.is.constant.i32(i32)
define i1 @inner(i32 %x){%r=call i1 @llvm.is.constant.i32(i32 noundef %x)
ret i1 %r}
define i32 @compute(i1 %run){br i1 %run,label %use,label %done
use:%r=call i1 @inner(i32 poison)
br label %done
done:ret i32 7}'''
    with font(tmp_path,text,function='compute',optimize=optimize) as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='undefined_behavior'):machine.invoke(1)
        assert machine.invoke(0)==7


@pytest.mark.parametrize('optimize',[False,True])
def test_sideeffect_finite_and_infinite_loops_keep_execution_bounds(optimize,tmp_path):
    text=(HERE/'examples/constant-queries.ll').read_text()
    with native_vector(tmp_path,text,function='sideeffect_count',optimize=optimize) as native,font(tmp_path,text,function='sideeffect_count',optimize=optimize,limits=Limits(max_steps=10)) as machine:
        for count in range(16):assert machine.invoke(count)==native(count)==7
        assert 'llvm.sideeffect' in machine.manifest['passthrough_intrinsics']
    with font(tmp_path,text,function='sideeffect_count',optimize=optimize,limits=Limits(max_steps=4)) as machine:
        assert machine.invoke(1)==7
        with pytest.raises(ExecutionBoundExceeded,match='steps'):machine.invoke(7)
    with font(tmp_path,text,function='sideeffect_spin',optimize=optimize,limits=Limits(max_steps=4)) as machine:
        assert machine.invoke(0)==7
        # The native infinite path is intentionally never executed.
        with pytest.raises(ExecutionBoundExceeded,match='steps'):machine.invoke(1)
        assert machine.invoke(0)==7


@pytest.mark.parametrize('invalid',['wide','lanes','external','address_space'])
@pytest.mark.parametrize('optimize',[False,True])
def test_constant_query_operands_keep_existing_profile_validation(invalid,optimize):
    if invalid=='wide':text=query_source('i129','0')
    elif invalid=='lanes':text=query_source('<17 x i8>','zeroinitializer')
    elif invalid=='external':text=query_source('ptr','@g',definitions='@g=external global i32')
    else:text=query_source('ptr addrspace(1)','null')
    with pytest.raises((LLVMError,ResourceLimit)):compile_ir(text,function='compute',optimize=optimize)


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_actual_clang_builtin_constant_p(level,binary,optimize,tmp_path):
    compiler=shutil.which('clang')
    if not compiler:pytest.skip('Clang unavailable')
    source=HERE/'examples/constant-queries.c'
    base=[compiler,'-std=c11',f'-O{level}',str(source)]
    path=tmp_path/('source.bc' if binary else 'source.ll')
    subprocess.run(base+['-Xclang','-disable-llvm-passes','-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'native.so';subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library));rng=random.Random(486)
    for name in ['constant_dispatch','constant_literal','constant_pointer']:
        reference=getattr(native,name);reference.argtypes=[ctypes.c_uint32];reference.restype=ctypes.c_uint32
        with font(tmp_path,path,function=name,optimize=optimize) as machine:
            for x in [0,5,0xffffffff]+[rng.getrandbits(32) for _ in range(8)]:assert machine.invoke(x)==reference(x)


QUERY_DEMOS=[d for d in DEMOS if 'constant-queries' in d[1]]
@pytest.mark.parametrize('name,path,function,args,expected',QUERY_DEMOS)
def test_query_bitcode_reproduces_bundled_fonts(name,path,function,args,expected,tmp_path):
    bundled = HERE/'fonts'/(name+'.ttf')
    manifest = json.loads(bundled.with_suffix('.json').read_text())
    legacy_query = llvm.llvm_version_info<(21,)
    version_sensitive = name=='constant_flags' and legacy_query!=(tuple(manifest['llvm_version'])<(21,))
    if name=='constant_flags':
        # LLVM 21 stopped counting undef and poison as manifest constants.
        expected = args[0]^(0x11|(0x24 if legacy_query else 0))
    with font(tmp_path,HERE/'examples'/path.replace('.ll','.bc'),function=function,**demo_options(path)) as machine:
        assert machine.invoke(*args)==expected
        if not version_sensitive:
            assert_font_matches_bundle(tmp_path/'test.ttf',bundled)
