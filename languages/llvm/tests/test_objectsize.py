# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""LLVM object-size queries and fortified memory, compared with native code."""
import ctypes
import itertools
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font
from test_bits_hints import native, bitcode
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap


def declaration(width):
    return f'declare i{width} @llvm.objectsize.i{width}.p0(ptr,i1,i1,i1)\n'


def query(width,pointer,minimum,null_unknown,dynamic):
    flags = ','.join('i1 '+str(int(x)) for x in (minimum,null_unknown,dynamic))
    return f'%r=call i{width} @llvm.objectsize.i{width}.p0(ptr {pointer},{flags})\nret i{width} %r'


@pytest.mark.parametrize('width',[32,64])
@pytest.mark.parametrize('minimum',[False,True])
@pytest.mark.parametrize('null_unknown',[False,True])
@pytest.mark.parametrize('dynamic',[False,True])
@pytest.mark.parametrize('offset',[0,3,8,10])
def test_constant_object_size_and_offsets_native(width,minimum,null_unknown,dynamic,offset,tmp_path):
    source = declaration(width)+f'''@data=internal global [8 x i8] zeroinitializer
define i{width} @f(){{
 %p=getelementptr i8,ptr @data,i64 {offset}
 {query(width,'%p',minimum,null_unknown,dynamic)}}}'''
    expected = max(8-offset,0)
    with native(source,width,[]) as reference, font(tmp_path,source) as machine:
        assert machine.invoke()==reference()==expected


@pytest.mark.parametrize('width',[32,64])
@pytest.mark.parametrize('minimum',[False,True])
@pytest.mark.parametrize('null_unknown',[False,True])
@pytest.mark.parametrize('dynamic',[False,True])
def test_null_and_unknown_function_size_native(width,minimum,null_unknown,dynamic,tmp_path):
    for pointer,expected in [('null',0 if not null_unknown or minimum else (1<<width)-1),
                             ('@target',0 if minimum else (1<<width)-1)]:
        source = declaration(width)+f'''define void @target(){{ret void}}
define i{width} @f(){{{query(width,pointer,minimum,null_unknown,dynamic)}}}'''
        with native(source,width,[]) as reference, font(tmp_path,source,function='f') as machine:
            assert machine.invoke()==reference()==expected


@pytest.mark.parametrize('width',[32,64])
@pytest.mark.parametrize('minimum',[False,True])
@pytest.mark.parametrize('binary',[False,True])
def test_dynamic_allocation_and_offset_query_native(width,minimum,binary,tmp_path):
    source = declaration(width)+f'''define i{width} @f(i8 %count,i8 %offset){{
 %p=alloca i8,i8 %count
 %q=getelementptr i8,ptr %p,i8 %offset
 {query(width,'%q',minimum,False,True)}}}'''
    with native(source,width,[8,8]) as reference, font(tmp_path,bitcode(source) if binary else source) as machine:
        for count,offset in itertools.product(range(17),[0,1,3,8,16,17,255]):
            assert machine.invoke(count,offset)==reference(count,offset)==(
                max(count-offset,0) if offset<128 else 0)


@pytest.mark.parametrize('width',[32,64])
@pytest.mark.parametrize('minimum',[False,True])
@pytest.mark.parametrize('dynamic',[False,True])
@pytest.mark.parametrize('phi',[False,True])
def test_selected_object_extents_native(width,minimum,dynamic,phi,tmp_path):
    body = '%p=select i1 %choose,ptr %a,ptr %b'
    if phi:
        body = 'br i1 %choose,label %yes,label %no\nyes: br label %join\nno: br label %join\njoin: %p=phi ptr [%a,%yes],[%b,%no]'
    source = declaration(width)+f'''define i{width} @f(i1 %choose){{
 %a=alloca [8 x i8]
 %b=alloca [12 x i8]
 {body}
 %q=getelementptr i8,ptr %p,i64 2
 {query(width,'%q',minimum,False,dynamic)}}}'''
    with native(source,width,[1]) as reference, font(tmp_path,source) as machine:
        for choose in [0,1]:
            expected = (6 if choose else 10) if dynamic else 6 if minimum else 10
            assert machine.invoke(choose)==reference(choose)==expected


@pytest.mark.parametrize('minimum',[False,True])
def test_static_unknown_variable_extent_native(minimum,tmp_path):
    source = declaration(64)+f'''define i64 @f(i8 %count){{
 %p=alloca i8,i8 %count
 {query(64,'%p',minimum,False,False)}}}'''
    with native(source,64,[8]) as reference, font(tmp_path,source) as machine:
        for count in range(17):
            assert machine.invoke(count)==reference(count)==(0 if minimum else (1<<64)-1)


def test_size_query_after_stack_restore_does_not_access_memory_native(tmp_path):
    source = declaration(64)+'''declare ptr @llvm.stacksave.p0()
declare void @llvm.stackrestore.p0(ptr)
define i64 @f(i8 %count){
 %s=call ptr @llvm.stacksave.p0()
 %p=alloca i8,i8 %count
 call void @llvm.stackrestore.p0(ptr %s)
 '''+query(64,'%p',False,False,True)+'}'
    with native(source,64,[8]) as reference, font(tmp_path,source) as machine:
        for count in range(17): assert machine.invoke(count)==reference(count)==count


@pytest.mark.parametrize('minimum',[False,True])
@pytest.mark.parametrize('dynamic',[False,True])
def test_poison_object_query_refines_to_zero(minimum,dynamic,tmp_path):
    source = declaration(64)+'define i64 @f(){'+query(64,'poison',minimum,True,dynamic)+'}'
    with native(source,64,[]) as reference, font(tmp_path,source) as machine:
        assert machine.invoke()==reference()==0


def test_static_size_precision_budget_uses_unknown_sentinel_native(tmp_path):
    globals_ = '\n'.join(f'@g{i}=internal global i8 0' for i in range(257))
    instructions = []
    previous = '@g256'
    for i in range(256):
        instructions += [f'%c{i}=icmp eq i16 %index,{i}',
                         f'%p{i}=select i1 %c{i},ptr @g{i},ptr {previous}']
        previous = f'%p{i}'
    body = '\n'.join(instructions)
    source = declaration(64)+globals_+'\ndefine i64 @f(i16 %index){\n'+body+'\n'+query(64,previous,False,False,False)+'}'
    with native(source,64,[16]) as reference, font(tmp_path,source,limits=Limits(max_memory_bytes=512)) as machine:
        for index in [0,128,256,65535]: assert machine.invoke(index)==reference(index)==(1<<64)-1


def checked_source(operation):
    second = 'i32' if operation=='memset' else 'ptr'
    source = f'declare ptr @__{operation}_chk(ptr,{second},i64,i64)\n'
    source += r'''@source=internal constant [8 x i8] c"\03\05\07\0B\0D\11\13\17"
define i32 @f(i64 %count,i32 %value){
 %data=alloca [8 x i8]
 store [8 x i8] zeroinitializer,ptr %data
'''
    if operation=='memset':
        source += '%p=call ptr @__memset_chk(ptr %data,i32 %value,i64 %count,i64 8)\n'
    elif operation=='memcpy':
        source += '%p=call ptr @__memcpy_chk(ptr %data,ptr @source,i64 %count,i64 8)\n'
    else:
        source += '''%d=getelementptr i8,ptr %data,i64 1
store [8 x i8] [i8 1,i8 2,i8 3,i8 4,i8 5,i8 6,i8 7,i8 8],ptr %data
%p=call ptr @__memmove_chk(ptr %d,ptr %data,i64 %count,i64 7)
'''
    source += '''%first=load i8,ptr %p
%lastp=getelementptr i8,ptr %data,i64 7
%last=load i8,ptr %lastp
%a=zext i8 %first to i32
%b=zext i8 %last to i32
%high=shl i32 %b,8
%r=or i32 %a,%high
ret i32 %r}'''
    return source


@pytest.mark.parametrize('operation',['memcpy','memmove','memset'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_checked_memory_native_library(operation,binary,optimize,tmp_path):
    process = ctypes.CDLL(None)
    symbol='__'+operation+'_chk'
    try: address=ctypes.cast(getattr(process,symbol),ctypes.c_void_p).value
    except AttributeError: pytest.skip(symbol+' unavailable in host C library')
    llvm.add_symbol(symbol,address)
    source = checked_source(operation)
    with native(source,32,[64,32]) as reference, font(
            tmp_path,bitcode(source) if binary else source,function='f',optimize=optimize) as machine:
        for count,value in itertools.product(range(8 if operation=='memmove' else 9),[0,1,42,255,0x12345678,0xffffffff]):
            assert machine.invoke(count,value)==reference(count,value)
        if not optimize:
            with pytest.raises(WasmTrap,match='buffer_overflow'): machine.invoke(8 if operation=='memmove' else 9,42)


def test_checked_memory_guard_is_predicated_and_uses_declared_bound(tmp_path):
    source = '''declare ptr @__memset_chk(ptr,i32,i64,i64)
define i8 @f(i1 %take,i64 %count){
 %data=alloca [16 x i8]
 br i1 %take,label %yes,label %no
yes:
 %p=call ptr @__memset_chk(ptr %data,i32 42,i64 %count,i64 4)
 %r=load i8,ptr %p
 ret i8 %r
no: ret i8 7}'''
    with font(tmp_path,source) as machine:
        assert machine.invoke(0,100)==7
        assert machine.invoke(1,4)==42
        with pytest.raises(WasmTrap,match='buffer_overflow'): machine.invoke(1,5)


def test_unknown_declared_bound_still_checks_actual_memory(tmp_path):
    source = checked_source('memset').replace('i64 %count,i64 8','i64 %count,i64 -1')
    with font(tmp_path,source,function='f') as machine:
        assert machine.invoke(8,42)==42*257
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(9,42)


@pytest.mark.parametrize('parameter',['length','bound'])
def test_checked_memory_poison_contracts(parameter,tmp_path):
    source = checked_source('memset')
    source = (source.replace('i64 %count,i64 8','i64 poison,i64 8') if parameter=='length' else
              source.replace('i64 %count,i64 8','i64 %count,i64 poison'))
    with font(tmp_path,source,function='f') as machine:
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1,42)


def test_user_defined_checked_name_keeps_its_body_native(tmp_path):
    source = '''define internal ptr @__memset_chk(ptr %p,i32 %value,i64 %count,i64 %bound){
 store i8 7,ptr %p
 ret ptr %p}
define i8 @f(){
 %a=alloca i8
 %p=call ptr @__memset_chk(ptr %a,i32 42,i64 1,i64 1) nobuiltin
 %r=load i8,ptr %p
 ret i8 %r}'''
    # LLVM's optimized code generator rewrites known checked names using C
    # library semantics; opt=0 retains the explicit custom function call.
    with native(source,8,[],codegen_opt=0) as reference, font(tmp_path,source,function='f') as machine:
        assert machine.invoke()==reference()==7


@pytest.mark.parametrize('source',[
    'declare ptr @__memset_chk(ptr,i8,i64,i64)\ndefine i8 @f(){%p=alloca i8\n%r=call ptr @__memset_chk(ptr %p,i8 0,i64 1,i64 1)\nret i8 7}',
    'declare ptr @__memcpy_chk(ptr,ptr,i32,i32)\ndefine i8 @f(){%p=alloca i8\n%r=call ptr @__memcpy_chk(ptr %p,ptr %p,i32 1,i32 1)\nret i8 7}',
    'declare ptr @__memset_chk(ptr,i32,i64,i64) "no-builtins"\ndefine i8 @f(){%p=alloca i8\n%r=call ptr @__memset_chk(ptr %p,i32 0,i64 1,i64 1)\nret i8 7}',
    'declare ptr @__memset_chk(ptr,i32,i64,i64)\ndefine i8 @f(){%p=alloca i8\n%r=call ptr @__memset_chk(ptr %p,i32 0,i64 1,i64 1) nobuiltin\nret i8 7}',
])
@pytest.mark.parametrize('optimize',[False,True])
def test_checked_memory_bad_signature_and_nobuiltin_rejected(source,optimize):
    with pytest.raises(LLVMError,match='checked memory'): compile_ir(source,function='f',optimize=optimize)


@pytest.mark.parametrize('level',['0','1'])
@pytest.mark.parametrize('binary',[False,True])
def test_clang_objectsize_and_fortify_against_native(level,binary,tmp_path):
    compiler=shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    source=HERE/'examples/objectsize.c'
    base=[compiler,'-O'+level,'-fno-vectorize','-fno-slp-vectorize',str(source)]
    library_path=tmp_path/'objectsize.dylib'
    subprocess.run(base+['-shared','-fPIC','-o',str(library_path)],check=True,capture_output=True)
    path=tmp_path/('objectsize.bc' if binary else 'objectsize.ll')
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    with (llvm.parse_bitcode(path.read_bytes()) if binary else llvm.parse_assembly(path.read_text())) as module:
        spelling=str(module)
    if level=='0': assert 'llvm.objectsize.i64.p0' in spelling
    assert all('__'+name+'_chk' in spelling for name in ('memcpy','memmove','memset'))
    library=ctypes.CDLL(str(library_path))
    rng=random.Random(515)
    for name in ['dynamic_suffix','selected_max','selected_min','checked_copy','checked_move','checked_set']:
        reference=getattr(library,name)
        if name=='dynamic_suffix':
            reference.argtypes=[ctypes.c_uint32]*2; reference.restype=ctypes.c_uint64
            cases=list(itertools.product(range(4),repeat=2))+[tuple(rng.getrandbits(32) for _ in range(2)) for _ in range(16)]
        elif name.startswith('selected'):
            reference.argtypes=[ctypes.c_uint32]; reference.restype=ctypes.c_uint64
            cases=[(0,),(1,),(0xffffffff,)]
        else:
            reference.argtypes=[ctypes.c_uint64,ctypes.c_uint32]; reference.restype=ctypes.c_uint32
            cases=list(itertools.product(range(8 if name=='checked_move' else 9),[0,100,0xffffffff]))
        with font(tmp_path,path,function=name,limits=Limits(max_steps=32,max_memory_bytes=128)) as machine:
            for args in cases: assert machine.invoke(*args)==reference(*args),(level,name,args)


@pytest.mark.parametrize('minimum',[False,True])
@pytest.mark.parametrize('dynamic',[False,True])
def test_negative_offset_size_matches_native_lowering(minimum,dynamic,tmp_path):
    source = declaration(64)+'''@data=internal global [8 x i8] zeroinitializer
define i64 @f(){%p=getelementptr i8,ptr @data,i64 -1
'''+query(64,'%p',minimum,False,dynamic)+'}'
    with native(source,64,[]) as reference, font(tmp_path,source) as machine:
        assert machine.invoke()==reference()==(0 if minimum or dynamic else (1<<64)-1)


def test_checked_memcpy_overlap_still_faults(tmp_path):
    source = '''declare ptr @__memcpy_chk(ptr,ptr,i64,i64)
define i8 @f(){
 %a=alloca [8 x i8]
 %b=getelementptr i8,ptr %a,i64 1
 %p=call ptr @__memcpy_chk(ptr %b,ptr %a,i64 3,i64 7)
 ret i8 7}'''
    with font(tmp_path,source) as machine:
        with pytest.raises(WasmTrap,match='memcpy_overlap'): machine.invoke()


def test_caller_no_builtins_requires_explicit_builtin_call(tmp_path):
    source = '''declare ptr @__memset_chk(ptr,i32,i64,i64)
define i8 @f() "no-builtins" {
 %a=alloca i8
 %p=call ptr @__memset_chk(ptr %a,i32 42,i64 1,i64 1)
 %r=load i8,ptr %p
 ret i8 %r}'''
    with pytest.raises(LLVMError,match='nobuiltin'): compile_ir(source,function='f')
    source = source.replace('i64 1,i64 1)','i64 1,i64 1) builtin')
    with font(tmp_path,source,function='f') as machine: assert machine.invoke()==42
