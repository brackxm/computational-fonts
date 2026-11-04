# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Concatenation and fortified strings compared with native libc and GSUB."""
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
from test_string_library import pointer_index
from test_checks import llvm_executable, invoke_native
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap
from fontcircuit.gsub.circuit import ResourceLimit


OPERATIONS = ['strcpy','stpcpy','strncpy','stpncpy','strcat','strncat']
CASES = ['strcat','strncat']+['__'+name+'_chk' for name in OPERATIONS]


def operation(name):
    return name[2:-4] if name.startswith('__') else name


def declaration(name):
    bounded = operation(name) in ('strncpy','stpncpy','strncat')
    return f'declare ptr @{name}(ptr,ptr'+(',i64' if bounded else '')+(',i64' if name.startswith('__') else '')+')'


def arguments(name,dest='%b',source='%a',n='%n',bound='%bound'):
    return f'ptr {dest},ptr {source}'+(',i64 '+n if operation(name) in ('strncpy','stpncpy','strncat') else '')+(
        ',i64 '+bound if name.startswith('__') else '')


def source_for(name):
    lines,index = pointer_index('%r','%b',18)
    return f'''{declaration(name)}
define {{i64,i64,i64}} @compute(i64 %x,i64 %initial,i64 %n,i64 %bound){{
 %a=alloca [9 x i8],align 1
 %b=alloca [17 x i8],align 1
 store [9 x i8] zeroinitializer,ptr %a,align 1
 store [17 x i8] zeroinitializer,ptr %b,align 1
 store i64 %x,ptr %a,align 1
 store i64 %initial,ptr %b,align 1
 %r=call ptr @{name}({arguments(name)})
 %word=load i64,ptr %b,align 1
 %tail=getelementptr i8,ptr %b,i64 8
 %last=load i64,ptr %tail,align 1
 {lines}
 %v=insertvalue {{i64,i64,i64}} poison,i64 %word,0
 %w=insertvalue {{i64,i64,i64}} %v,i64 %last,1
 %out=insertvalue {{i64,i64,i64}} %w,i64 {index},2
 ret {{i64,i64,i64}} %out}}'''


@pytest.mark.parametrize('name',CASES)
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_append_and_fortified_copy_native(name,binary,optimize,tmp_path):
    source = source_for(name)
    rng = random.Random(91)
    pairs = list(itertools.product([0,0xff,0x01020102,0xffffffffffffffff],repeat=2))
    pairs += [(rng.getrandbits(64),rng.getrandbits(64)) for _ in range(8)]
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,
                                                     function='compute',optimize=optimize) as machine:
        for (word,initial),n in itertools.product(pairs,[0,1,3,8,9,17]):
            assert machine.invoke(word,initial,n,17)==native(word,initial,n,17)


@pytest.mark.parametrize('name',[name for name in CASES if operation(name) in ('strncat','strncpy','stpncpy')])
def test_bounded_string_limits_are_not_padding_limits(name,tmp_path):
    source = source_for(name)
    with font(tmp_path,source,function='compute') as machine:
        if operation(name)=='strncat':
            # A huge source bound is fine when its first byte is NUL. There
            # is one destination terminator to write, rather than n padding bytes.
            assert machine.invoke(0,0x6261,(1<<64)-1,3)==(0x6261,0,0)
        elif operation(name) in ('strncpy','stpncpy'):
            with pytest.raises(WasmTrap,match='buffer_overflow'):
                machine.invoke(0,0,(1<<64)-1,17)


@pytest.mark.parametrize('name',['strcat','strncat','__strcat_chk','__strncat_chk'])
def test_append_missing_prefix_terminator_and_inactive_calls(name,tmp_path):
    source = f'''{declaration(name)}
define i8 @compute(i1 %execute){{
 %a=alloca i8
 %b=alloca i32,align 1
 store i8 0,ptr %a
 store i32 -1,ptr %b,align 1
 br i1 %execute,label %yes,label %no
yes: %r=call ptr @{name}({arguments(name,n='0',bound='4')})
 br label %no
no: ret i8 7}}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(1)


@pytest.mark.parametrize('name',['strncat','__strncat_chk'])
def test_zero_append_does_not_read_source_and_retains_prefix(name,tmp_path):
    source = f'''{declaration(name)}
define i32 @compute(i64 %n){{
 %b=alloca i32,align 1
 store i32 25185,ptr %b,align 1
 %r=call ptr @{name}({arguments(name,source='poison',bound='3')})
 %v=load i32,ptr %b,align 1
 ret i32 %v}}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==0x6261
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(1)


@pytest.mark.parametrize('name',['strncat','__strncat_chk'])
def test_truncated_append_overwrites_stale_tail_with_nul(name,tmp_path):
    source = f'''{declaration(name)}
define i64 @compute(i64 %n){{
 %a=alloca i32,align 1
 %b=alloca i64,align 1
 store i32 25699,ptr %a,align 1
 store i64 {0x7878787878006261},ptr %b,align 1
 %r=call ptr @{name}({arguments(name,bound='8')})
 %v=load i64,ptr %b,align 1
 ret i64 %v}}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute') as machine:
        for n,expected in [(0,0x7878787878006261),(1,0x7878787800636261),(2,0x7878780064636261)]:
            assert machine.invoke(n)==native(n)==expected


@pytest.mark.parametrize('name',CASES)
@pytest.mark.parametrize('problem',['source_poison','readonly','overlap','actual_bounds'])
def test_string_memory_diagnostics(name,problem,tmp_path):
    source_store = 'store i8 poison,ptr %a' if problem=='source_poison' else 'store i32 99,ptr %a,align 1'
    dest = '@readonly' if problem=='readonly' else '%a' if problem=='overlap' else '%b'
    size = 1 if problem=='actual_bounds' else 8
    source = f'''{declaration(name)}
@readonly=constant [8 x i8] zeroinitializer
define i8 @compute(){{
 %a=alloca i32,align 1
 %b=alloca [{size} x i8],align 1
 store [{size} x i8] zeroinitializer,ptr %b,align 1
 {source_store}
 %r=call ptr @{name}({arguments(name,dest=dest,n='2',bound='8')})
 ret i8 7}}'''
    error = {'source_poison':'unsupported_poison_bytes','readonly':'readonly_memory',
             'overlap':'string_overlap','actual_bounds':'invalid_memory'}[problem]
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match=error): machine.invoke()


@pytest.mark.parametrize('name',['__'+name+'_chk' for name in OPERATIONS])
def test_fortified_bound_includes_nul_prefix_or_padding_native(name,tmp_path):
    op = operation(name)
    source = f'''{declaration(name)}
define i32 @compute(i32 %size){{
 %a=alloca i32,align 1
 %b=alloca i64,align 1
 store i32 6513249,ptr %a,align 1
 store i64 122,ptr %b,align 1
 %bound=zext i32 %size to i64
 %r=call ptr @{name}({arguments(name,n='6')})
 ret i32 7}}'''
    native = llvm_executable(tmp_path,source)
    required = 6 if op in ('strncpy','stpncpy') else 5 if op in ('strcat','strncat') else 4
    with font(tmp_path,source,function='compute') as machine:
        for size in [required,8,0xffffffff]:
            assert machine.invoke(size)==invoke_native(native,[size])==7
        for size in [0,required-1]:
            assert invoke_native(native,[size]) is None
            with pytest.raises(WasmTrap,match='buffer_overflow'): machine.invoke(size)


@pytest.mark.parametrize('name',['__'+name+'_chk' for name in OPERATIONS])
def test_poison_bound_and_guarded_overflow(name,tmp_path):
    source = source_for(name)
    poisoned = compile_ir(source.replace(arguments(name),arguments(name,bound='poison')),function='compute')
    assert 'trap.undefined_behavior' in evaluate(poisoned,[0,0,0,0])[1]
    # All stores of the fortified operation are disabled on a checked overflow.
    overflow = compile_ir(source,function='compute')
    result,flags = evaluate(overflow,[0x636261,0x7a,6,0])
    assert flags=={'trap.buffer_overflow'}
    assert result[:2]==(0x7a,0)


@pytest.mark.parametrize('name',CASES)
@pytest.mark.parametrize('optimize',[False,True])
def test_indirect_dispatch_and_custom_definitions(name,optimize,tmp_path):
    source = source_for(name)
    bounded = operation(name) in ('strncpy','stpncpy','strncat')
    parameters = 'ptr %p,ptr %s'+(',i64 %n' if bounded else '')+(',i64 %bound' if name.startswith('__') else '')
    source += f'\ndefine ptr @custom({parameters}){{ret ptr %p}}'
    source = source.replace('i64 %n,i64 %bound)', 'i64 %n,i64 %bound,i1 %choose)',1)
    source = source.replace('%r=call ptr @'+name,
                            f'%callee=select i1 %choose,ptr @{name},ptr @custom\n %r=call ptr %callee')
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute',optimize=optimize) as machine:
        for choose in [0,1]:
            args = [0x636261,0x7a,6,17,choose]
            assert machine.invoke(*args)==native(*args)
    defined = source.replace(declaration(name),f'define ptr @{name}({parameters}){{ret ptr %p}}')
    program = compile_ir(defined,function='compute',optimize=optimize)
    assert evaluate(program,[0x636261,0x7a,6,17,1])==((0x7a,0,0),set())
    if optimize: assert program.metadata['optimization_skipped']['functions']==[name]


@pytest.mark.parametrize('name',CASES)
def test_builtin_controls_signature_and_instruction_budget(name):
    source = source_for(name)
    with pytest.raises(LLVMError,match='nobuiltin'):
        compile_ir(source.replace('\ndefine ', ' nobuiltin\ndefine ',1),function='compute')
    with pytest.raises(LLVMError,match='standard ccc signature'):
        compile_ir(source.replace('declare ptr @','declare fastcc ptr @').replace(
            'call ptr @','call fastcc ptr @'),function='compute')
    with pytest.raises(ResourceLimit,match='max_lowered_instructions'):
        compile_ir(source,function='compute',limits=Limits(max_lowered_instructions=10))


FRONTEND_ENTRIES = [
    ('string_concat',[64,64],64),
    ('string_nconcat',[64,64,32],64),
    ('checked_string_copy',[64,32],64),
    ('checked_string_copy_end',[64,32],32),
    ('checked_string_pad',[64,32,32],64),
    ('checked_string_pad_end',[64,32,32],32),
    ('checked_string_concat',[64,64,32],64),
    ('checked_string_nconcat',[64,64,32,32],64),
]


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_clang_append_and_fortification_against_native(binary,optimize,tmp_path):
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang required for frontend differential tests')
    path = tmp_path/('strings.bc' if binary else 'strings.ll')
    base = [compiler,'-O1','-Xclang','-disable-lifetime-markers',str(HERE/'examples/string-append.c')]
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library = tmp_path/'strings.so'
    subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native = ctypes.CDLL(str(library))
    for name,widths,result in FRONTEND_ENTRIES:
        reference = getattr(native,name)
        reference.argtypes = [ctypes.c_uint64 if width==64 else ctypes.c_uint32 for width in widths]
        reference.restype = ctypes.c_uint64 if result==64 else ctypes.c_uint32
        with font(tmp_path,path,function=name,optimize=optimize) as machine:
            for word,n in itertools.product([0,0x636261,0xffffffffffffffff],[0,2,8]):
                args = ([0x7a,word] if 'concat' in name else [word])
                if name in ('string_nconcat','checked_string_nconcat','checked_string_pad','checked_string_pad_end'):
                    args.append(n)
                if name.startswith('checked_'): args.append(16)
                assert machine.invoke(*args)==reference(*args)


@pytest.mark.parametrize('function,args,expected',[
    ('string_concat',(0x6261,0x6463),0x64636261),
    ('string_nconcat',(0x6261,0x6463,1),0x636261),
    ('checked_string_copy',(0x636261,4),0x636261),
    ('checked_string_copy_end',(0x636261,4),3),
    ('checked_string_pad',(0x636261,6,6),0xffff000000636261),
    ('checked_string_pad_end',(0x636261,2,2),2),
    ('checked_string_concat',(0x6261,0x6463,5),0x64636261),
    ('checked_string_nconcat',(0x6261,0x6463,1,4),0x636261),
])
def test_bundled_append_bitcode_reproduces_text_fonts(function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples/clang-string-append.bc',function=function,
              limits=Limits(max_steps=32)) as machine:
        assert machine.invoke(*args)==expected
        bundled = HERE/'fonts'/('clang_'+function+'.ttf')
        assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()
        assert machine.manifest==json.loads(bundled.with_suffix('.json').read_text())
