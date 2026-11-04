# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""String searches/copies: native libc, glyph memory and guarded diagnostics."""
import itertools
import ctypes
import json
import random
import shutil
import subprocess

import pytest

from test_llvm import HERE, font, evaluate
from test_bits_hints import bitcode
from test_vectors import native_vector
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap
from fontcircuit.gsub.circuit import ResourceLimit


SEARCHES = ['strchr','strrchr']
COPIES = ['strcpy','stpcpy','strncpy','stpncpy']


def pointer_index(pointer, base, count):
    lines = []
    previous = '-1'
    for i in range(count):
        lines += [f'%p{i}=getelementptr i8,ptr {base},i64 {i}',
                  f'%c{i}=icmp eq ptr {pointer},%p{i}',
                  f'%v{i}=select i1 %c{i},i64 {i},i64 {previous}']
        previous = f'%v{i}'
    return '\n'.join(lines),previous


def search_source(name):
    lines,result = pointer_index('%r','%a',9)
    return f'''declare ptr @{name}(ptr,i32)
define i64 @compute(i64 %x,i32 %needle){{
 %a=alloca [9 x i8],align 1
 store [9 x i8] zeroinitializer,ptr %a,align 1
 store i64 %x,ptr %a,align 1
 %r=call ptr @{name}(ptr %a,i32 %needle)
 {lines}
 ret i64 {result}}}'''


def copy_source(name):
    bounded = name in ('strncpy','stpncpy')
    signature = 'ptr,ptr'+(',i64' if bounded else '')
    arguments = 'ptr %b,ptr %a'+(',i64 %n' if bounded else '')
    lines,result = pointer_index('%r','%b',10)
    return f'''declare ptr @{name}({signature})
define {{i64,i64}} @compute(i64 %x,i64 %initial,i64 %n){{
 %a=alloca [9 x i8],align 1
 %b=alloca [9 x i8],align 1
 store [9 x i8] zeroinitializer,ptr %a,align 1
 store [9 x i8] zeroinitializer,ptr %b,align 1
 store i64 %x,ptr %a,align 1
 store i64 %initial,ptr %b,align 1
 %r=call ptr @{name}({arguments})
 %word=load i64,ptr %b,align 1
 {lines}
 %v=insertvalue {{i64,i64}} poison,i64 %word,0
 %out=insertvalue {{i64,i64}} %v,i64 {result},1
 ret {{i64,i64}} %out}}'''


@pytest.mark.parametrize('name',SEARCHES)
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_search_first_last_nul_and_char_conversion_native(name,binary,optimize,tmp_path):
    source = search_source(name)
    rng = random.Random(81)
    words = [0,0xffffffffffffffff,0x0102010201020102,0x01000201,0x80ff7f80ff7f80ff]
    words += [rng.getrandbits(64) for _ in range(20)]
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,
                                                     function='compute',optimize=optimize) as machine:
        for word,needle in itertools.product(words,[0,1,2,127,128,255,256,257,0xffffffff]):
            assert machine.invoke(word,needle)==native(word,needle)


@pytest.mark.parametrize('name',COPIES)
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_copy_padding_truncation_and_return_pointer_native(name,binary,optimize,tmp_path):
    source = copy_source(name)
    rng = random.Random(83)
    words = [0,0xffffffffffffffff,0x0102010201020102,0x01000201,0x80ff7f80ff7f80ff]
    words += [rng.getrandbits(64) for _ in range(8)]
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,
                                                     function='compute',optimize=optimize) as machine:
        for word,n in itertools.product(words,range(10)):
            initial = rng.getrandbits(64)
            assert machine.invoke(word,initial,n)==native(word,initial,n)


@pytest.mark.parametrize('name',COPIES)
def test_copy_source_tail_is_not_read_after_nul(name,tmp_path):
    bounded = name in ('strncpy','stpncpy')
    source = f'''declare ptr @{name}(ptr,ptr{',i64' if bounded else ''})
define i32 @compute(){{
 %a=alloca i8
 %b=alloca i32,align 1
 store i8 0,ptr %a
 store i32 -1,ptr %b,align 1
 %r=call ptr @{name}(ptr %b,ptr %a{',i64 4' if bounded else ''})
 %v=load i32,ptr %b,align 1
 ret i32 %v}}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute') as machine:
        assert machine.invoke()==native()==(0 if bounded else 0xffffff00)


@pytest.mark.parametrize('name',['strncpy','stpncpy'])
def test_zero_bound_suppresses_memory_and_poison_bytes(name,tmp_path):
    source = f'''declare ptr @{name}(ptr,ptr,i64)
define i8 @compute(i64 %n){{
 %r=call ptr @{name}(ptr null,ptr poison,i64 %n)
 ret i8 7}}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(1)


@pytest.mark.parametrize('name',COPIES)
@pytest.mark.parametrize('dest_offset,source_offset',[(0,0),(1,0),(0,1)])
def test_copy_overlap_is_diagnosed(name,dest_offset,source_offset,tmp_path):
    bounded = name in ('strncpy','stpncpy')
    source = f'''declare ptr @{name}(ptr,ptr{',i64' if bounded else ''})
define i8 @compute(i1 %execute){{
 %a=alloca [8 x i8]
 store [8 x i8] c"abc\\00xyz\\00",ptr %a
 %d=getelementptr i8,ptr %a,i64 {dest_offset}
 %s=getelementptr i8,ptr %a,i64 {source_offset}
 br i1 %execute,label %yes,label %no
yes: %r=call ptr @{name}(ptr %d,ptr %s{',i64 4' if bounded else ''})
 br label %no
no: ret i8 7}}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='string_overlap'): machine.invoke(1)


@pytest.mark.parametrize('name',COPIES)
def test_disjoint_regions_in_same_object_native(name,tmp_path):
    bounded = name in ('strncpy','stpncpy')
    source = f'''declare ptr @{name}(ptr,ptr{',i64' if bounded else ''})
define i32 @compute(){{
 %a=alloca [8 x i8],align 1
 store [8 x i8] c"abc\\00xyz\\00",ptr %a,align 1
 %d=getelementptr i8,ptr %a,i64 4
 %r=call ptr @{name}(ptr %d,ptr %a{',i64 4' if bounded else ''})
 %v=load i32,ptr %d,align 1
 ret i32 %v}}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute') as machine:
        assert machine.invoke()==native()==0x636261


@pytest.mark.parametrize('name',SEARCHES+COPIES)
@pytest.mark.parametrize('problem',['unterminated','poison','pointer_bytes'])
def test_invalid_source_diagnostics(name,problem,tmp_path):
    search = name in SEARCHES
    bounded = name in ('strncpy','stpncpy')
    signature = 'ptr,i32' if search else 'ptr,ptr'+(',i64' if bounded else '')
    argument = 'ptr %a,i32 1' if search else 'ptr %b,ptr %a'+(',i64 9' if bounded else '')
    store = {'unterminated':'store i64 -1,ptr %a,align 1',
             'poison':'store i8 poison,ptr %a',
             'pointer_bytes':'store ptr %b,ptr %a,align 1'}[problem]
    source = f'''declare ptr @{name}({signature})
define i8 @compute(){{
 %a=alloca i64,align 1
 %b=alloca [16 x i8],align 1
 {store}
 %r=call ptr @{name}({argument})
 ret i8 7}}'''
    error = {'unterminated':'invalid_memory','poison':'unsupported_poison_bytes',
             'pointer_bytes':'pointer_as_integer'}[problem]
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match=error): machine.invoke()


@pytest.mark.parametrize('name,problem',[(name,problem) for name in COPIES
                         for problem in ['too_small','readonly','poison_length']
                         if problem!='poison_length' or name in ('strncpy','stpncpy')])
def test_invalid_destination_and_length(name,problem,tmp_path):
    bounded = name in ('strncpy','stpncpy')
    decl = '@b=constant [4 x i8] zeroinitializer' if problem=='readonly' else ''
    dest = '@b' if problem=='readonly' else '%b'
    n = 'poison' if problem=='poison_length' else '4'
    source = f'''{decl}
declare ptr @{name}(ptr,ptr{',i64' if bounded else ''})
define i8 @compute(){{
 %a=alloca i32,align 1
 %b=alloca i8
 store i32 6513249,ptr %a,align 1
 %r=call ptr @{name}(ptr {dest},ptr %a{',i64 '+n if bounded else ''})
 ret i8 7}}'''
    error = {'too_small':'invalid_memory','readonly':'readonly_memory','poison_length':'undefined_behavior'}[problem]
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match=error): machine.invoke()


@pytest.mark.parametrize('name',COPIES)
def test_resource_budget_charges_string_scans_and_writes(name):
    with pytest.raises(ResourceLimit,match='max_lowered_instructions'):
        compile_ir(copy_source(name),function='compute',limits=Limits(max_lowered_instructions=8))


@pytest.mark.parametrize('name',SEARCHES+COPIES)
def test_nobuiltin_and_nonstandard_signatures_rejected(name):
    source = search_source(name) if name in SEARCHES else copy_source(name)
    with pytest.raises(LLVMError,match='nobuiltin'):
        compile_ir(source.replace('\ndefine ', ' nobuiltin\ndefine ',1),function='compute')
    with pytest.raises(LLVMError,match='standard ccc signature'):
        compile_ir(source.replace('declare ptr @'+name,'declare fastcc ptr @'+name).replace(
            'call ptr @'+name,'call fastcc ptr @'+name),function='compute')


@pytest.mark.parametrize('name',SEARCHES+COPIES)
@pytest.mark.parametrize('optimize',[False,True])
def test_indirect_library_selection_and_custom_bodies(name,optimize,tmp_path):
    source = search_source(name) if name in SEARCHES else copy_source(name)
    signature = 'ptr,i32' if name in SEARCHES else 'ptr,ptr'+(',i64' if name in ('strncpy','stpncpy') else '')
    parameters = 'ptr %p,i32 %c' if name in SEARCHES else 'ptr %p,ptr %s'+(',i64 %n' if name in ('strncpy','stpncpy') else '')
    source += f'\ndefine ptr @custom({parameters}){{ret ptr %p}}'
    source = source.replace('define i64 @compute(i64 %x,i32 %needle)',
                            'define i64 @compute(i64 %x,i32 %needle,i1 %choose)').replace(
        'define {i64,i64} @compute(i64 %x,i64 %initial,i64 %n)',
        'define {i64,i64} @compute(i64 %x,i64 %initial,i64 %n,i1 %choose)')
    source = source.replace('%r=call ptr @'+name,
                            f'%callee=select i1 %choose,ptr @{name},ptr @custom\n %r=call ptr %callee')
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute',optimize=optimize) as machine:
        for choose in [0,1]:
            args = [0x01020102,2,choose] if name in SEARCHES else [0x01020102,0xffffffffffffffff,7,choose]
            assert machine.invoke(*args)==native(*args)
    # A supplied definition with a recognized name must retain its body even
    # when the user requests LLVM optimization.
    source = source.replace(f'declare ptr @{name}({signature})',
                            f'define ptr @{name}({parameters}){{ret ptr %p}}')
    program = compile_ir(source,function='compute',optimize=optimize)
    if optimize: assert program.metadata['optimization_skipped']['functions']==[name]
    expected = (0,) if name in SEARCHES else (0xffffffffffffffff,0)
    assert evaluate(program,args)==(expected,set())


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_clang_frontend_strings_against_native_library(binary,optimize,tmp_path):
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang required for frontend differential tests')
    source = HERE/'examples/strings.c'
    path = tmp_path/('strings.bc' if binary else 'strings.ll')
    # LLVM 22 changed lifetime intrinsic signatures; retaining only ordinary
    # calls keeps newer Clang output compatible with the LLVM 20 parser.
    base = [compiler,'-O1','-Xclang','-disable-lifetime-markers',str(source)]
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library = tmp_path/'strings.so'
    subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native = ctypes.CDLL(str(library))
    for name in ['string_first','string_last','string_copy','string_copy_end','string_pad','string_pad_end']:
        reference = getattr(native,name)
        extra = name in ('string_first','string_last','string_pad','string_pad_end')
        reference.argtypes = [ctypes.c_uint64]+([ctypes.c_uint32] if extra else [])
        reference.restype = ctypes.c_uint64 if name in ('string_copy','string_pad') else ctypes.c_uint32
        with font(tmp_path,path,function=name,optimize=optimize) as machine:
            for word in [0,0xffffffffffffffff,0x01020102,0xff80007f]:
                for n in ([0,1,2,7,8,255,256] if extra else [None]):
                    args = [word]+([n] if extra else [])
                    assert machine.invoke(*args)==reference(*args)


@pytest.mark.parametrize('name',COPIES)
def test_runtime_source_and_destination_offsets_native(name,tmp_path):
    bounded = name in ('strncpy','stpncpy')
    source = f'''declare ptr @{name}(ptr,ptr{',i64' if bounded else ''})
define i64 @compute(i64 %x,i64 %offset,i64 %n){{
 %a=alloca [16 x i8],align 1
 %b=alloca [16 x i8],align 1
 store [16 x i8] zeroinitializer,ptr %a,align 1
 store [16 x i8] zeroinitializer,ptr %b,align 1
 %s=getelementptr i8,ptr %a,i64 %offset
 %d=getelementptr i8,ptr %b,i64 %offset
 store i64 %x,ptr %s,align 1
 %r=call ptr @{name}(ptr %d,ptr %s{',i64 %n' if bounded else ''})
 %v=load i64,ptr %d,align 1
 ret i64 %v}}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute') as machine:
        for word,offset,n in itertools.product([0,0x01020102,0xffffffffffffffff],range(8),[0,3,8,9]):
            assert machine.invoke(word,offset,n)==native(word,offset,n)


@pytest.mark.parametrize('name',SEARCHES)
def test_search_return_contract_is_checked_even_if_unused(name,tmp_path):
    source = f'''declare noundef nonnull ptr @{name}(ptr,i32)
define i8 @compute(i1 %execute,i32 %needle){{
 %a=alloca i8
 store i8 0,ptr %a
 br i1 %execute,label %yes,label %no
yes: %r=call ptr @{name}(ptr %a,i32 %needle)
 br label %no
no: ret i8 7}}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0,1)==7
        assert machine.invoke(1,0)==7
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1,1)


@pytest.mark.parametrize('name',['strncpy','stpncpy'])
def test_large_bound_requires_all_destination_padding(name,tmp_path):
    source = copy_source(name)
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0,0xffffffffffffffff,9)==(0,0)
        for n in [10,(1<<64)-1]:
            with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(0,0,n)


@pytest.mark.parametrize('name',['strncpy','stpncpy'])
def test_overlap_in_destination_padding_is_undefined(name,tmp_path):
    source = f'''declare ptr @{name}(ptr,ptr,i64)
define i8 @compute(){{
 %a=alloca [8 x i8]
 store [8 x i8] zeroinitializer,ptr %a
 %s=getelementptr i8,ptr %a,i64 4
 %r=call ptr @{name}(ptr %a,ptr %s,i64 8)
 ret i8 7}}'''
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='string_overlap'): machine.invoke()


@pytest.mark.parametrize('function,args,expected',[
    ('string_first',(0x01020102,2),0),
    ('string_last',(0x01020102,2),2),
    ('string_copy',(0x01020102,),0xffffff0001020102),
    ('string_copy_end',(0x01020102,),4),
    ('string_pad',(0x01020102,7),0xff00000001020102),
    ('string_pad_end',(0x01020102,3),3),
])
def test_bundled_bitcode_reproduces_text_font(function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples/clang-strings.bc',function=function,
              limits=Limits(max_steps=32)) as machine:
        assert machine.invoke(*args)==expected
        bundled = HERE/'fonts'/('clang_'+function+'.ttf')
        assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()
        assert machine.manifest==json.loads(bundled.with_suffix('.json').read_text())
