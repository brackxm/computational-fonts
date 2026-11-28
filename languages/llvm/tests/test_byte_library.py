# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Bounded byte-library operations compared with native linked library calls."""
import ctypes
import itertools
import json
import os
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font
from build_examples import DEMOS, demo_options
from test_bits_hints import bitcode
from test_vectors import native_vector
from llvmfont import build, compile_ir, LLVMError, Limits
from fontcircuit.runtime import NativeFont, WasmTrap
from fontcircuit.gsub.circuit import ResourceLimit


@pytest.mark.parametrize('demo', ['clang_string_spans', 'clang_substring_search'])
def test_clang_string_search_demo_reproduces_font(demo, tmp_path):
    name, source, function, inputs, expected = next(entry for entry in DEMOS if entry[0] == demo)
    path = HERE / 'examples' / source
    binary = path.with_suffix('.bc').read_bytes()
    with llvm.create_context() as context, llvm.parse_assembly(path.read_text(), context=context) as module:
        module.verify()
        assert module.as_bitcode() == binary
    bundled = HERE / 'fonts' / f'{name}.ttf'
    with font(tmp_path, binary, function=function, **demo_options(source)) as machine:
        assert machine.path.read_bytes() == bundled.read_bytes()
        assert machine.manifest == json.loads(bundled.with_suffix('.json').read_text())
        assert machine.invoke(*inputs) == expected


def comparison_source(name):
    bounded=name!='strcmp'
    signature='ptr,ptr'+(',i64' if bounded else '')
    arguments='ptr %a,ptr %b'+(',i64 %n' if bounded else '')
    # An extra zero byte makes every i64 input into a valid C string.
    source=f'''declare i32 @{name}({signature})
define i32 @compute(i64 %x,i64 %y,i64 %n){{
 %a=alloca [9 x i8],align 1
 %b=alloca [9 x i8],align 1
 store [9 x i8] zeroinitializer,ptr %a,align 1
 store [9 x i8] zeroinitializer,ptr %b,align 1
 store i64 %x,ptr %a,align 1
 store i64 %y,ptr %b,align 1
 %r=call i32 @{name}({arguments})
'''
    if name=='bcmp': return source+'%nz=icmp ne i32 %r,0\n%v=zext i1 %nz to i32\nret i32 %v}'
    return source+'''%lt=icmp slt i32 %r,0
 %gt=icmp sgt i32 %r,0
 %l=zext i1 %lt to i32
 %g=zext i1 %gt to i32
 %v=sub i32 %g,%l
 ret i32 %v}'''


@pytest.mark.parametrize('name',['memcmp','bcmp','strcmp','strncmp'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_comparisons_native_signs_lengths_and_unsigned_bytes(name,binary,optimize,tmp_path):
    source=comparison_source(name); rng=random.Random(67)
    pairs=[(a,b) for a,b in itertools.product([0,1,127,128,255],repeat=2)]
    pairs += [(rng.getrandbits(64),rng.getrandbits(64)) for _ in range(20)]
    pairs += [(0xffffffffffffffff,0xffffffffffffffff),(0x010000ff,0x020000ff),(0xff<<56,0x80<<56)]
    pairs += [(0x0101010101010101,0x8001010101010101)]
    with native_vector(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for a,b in pairs:
            for n in range(10): assert machine.invoke(a,b,n)==native(a,b,n)


def search_source(name):
    if name=='memchr': signature='ptr,i32,i64'; arguments='ptr %a,i32 %needle,i64 %n'
    else: signature='ptr'+(',i64' if name=='strnlen' else ''); arguments='ptr %a'+(',i64 %n' if name=='strnlen' else '')
    result='ptr' if name=='memchr' else 'i64'
    source=f'''declare {result} @{name}({signature})
define i64 @compute(i64 %x,i32 %needle,i64 %n){{
 %a=alloca [9 x i8],align 1
 store [9 x i8] zeroinitializer,ptr %a,align 1
 store i64 %x,ptr %a,align 1
 %r=call {result} @{name}({arguments})
'''
    if name!='memchr': return source+'ret i64 %r}'
    # Compare pointers rather than exposing host numeric addresses.
    source+='%found=icmp ne ptr %r,null\n'
    previous='-1'
    for i in range(9):
        source+=f'%p{i}=getelementptr i8,ptr %a,i64 {i}\n%c{i}=icmp eq ptr %r,%p{i}\n%v{i}=select i1 %c{i},i64 {i},i64 {previous}\n'
        previous=f'%v{i}'
    return source+f'%v=select i1 %found,i64 {previous},i64 -1\nret i64 %v}}'


@pytest.mark.parametrize('name',['memchr','strlen','strnlen'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_search_lengths_and_pointer_results_native(name,binary,optimize,tmp_path):
    source=search_source(name); rng=random.Random(71)
    words=[0,0xffffffffffffffff,0x0101010101010101,0xfffe00807f010000,0x0001020302010203]
    words += [rng.getrandbits(64) for _ in range(15)]
    with native_vector(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for value in words:
            for needle in [0,1,127,128,255,256,0xffffffff]:
                for n in [0,1,4,8,9]: assert machine.invoke(value,needle,n)==native(value,needle,n)


@pytest.mark.parametrize('op',['memcpy','memmove','memset'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_plain_memory_library_calls_native(op,binary,optimize,tmp_path):
    set_=op=='memset'
    signature='ptr,'+('i32' if set_ else 'ptr')+',i64'
    source=f'''declare ptr @{op}({signature})
define i64 @compute(i64 %x,i32 %value,i64 %n){{
 %a=alloca i64,align 1
 %b=alloca i64,align 1
 store i64 %x,ptr %a,align 1
 store i64 0,ptr %b,align 1
 %r=call ptr @{op}(ptr %b,{'i32 %value' if set_ else 'ptr %a'},i64 %n)
 %ok=icmp eq ptr %r,%b
 %loaded=load i64,ptr %b,align 1
 %v=select i1 %ok,i64 %loaded,i64 -1
 ret i64 %v}}'''
    rng=random.Random(73)
    with native_vector(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for n in range(9):
            for value in [0,255,256,0xffffffff]:
                args=[rng.getrandbits(64),value,n]
                assert machine.invoke(*args)==native(*args)


@pytest.mark.parametrize('op',['memcpy','memmove'])
def test_plain_copy_overlap_native_and_diagnostic(op,tmp_path):
    source=f'''declare ptr @{op}(ptr,ptr,i64)
define i64 @compute(i64 %x,i64 %n){{%a=alloca i64,align 1
store i64 %x,ptr %a,align 1
%p=getelementptr i8,ptr %a,i64 1
%r=call ptr @{op}(ptr %p,ptr %a,i64 %n)
%v=load i64,ptr %a,align 1
ret i64 %v}}'''
    with native_vector(tmp_path,source) as native,font(tmp_path,source,function='compute') as machine:
        for n in range(8):
            if op=='memcpy' and n>1:
                with pytest.raises(WasmTrap,match='memcpy_overlap'): machine.invoke(0x0102030405060708,n)
            else: assert machine.invoke(0x0102030405060708,n)==native(0x0102030405060708,n)


@pytest.mark.parametrize('name',['memcmp','bcmp','memchr','strnlen','strncmp'])
def test_bounded_zero_length_suppresses_invalid_pointers(name,tmp_path):
    pointer='null'
    if name in ('memcmp','bcmp','strncmp'): signature='ptr,ptr,i64'; args=f'ptr {pointer},ptr poison,i64 %n'; typ='i32'
    elif name=='memchr': signature='ptr,i32,i64'; args=f'ptr {pointer},i32 0,i64 %n'; typ='ptr'
    else: signature='ptr,i64'; args=f'ptr {pointer},i64 %n'; typ='i64'
    source=f'declare {typ} @{name}({signature})\ndefine i8 @compute(i64 %n){{%r=call {typ} @{name}({args})\nret i8 7}}'
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(1)


@pytest.mark.parametrize('name',['memchr','strnlen','strlen'])
def test_scans_short_circuit_before_enormous_bounds_native(name,tmp_path):
    source=search_source(name)
    with native_vector(tmp_path,source) as native,font(tmp_path,source,function='compute') as machine:
        # A matching first byte / terminator permits a huge bound.
        assert machine.invoke(0,0,(1<<64)-1)==native(0,0,(1<<64)-1)==0
        if name=='memchr':
            with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(0x0101010101010101,2,(1<<64)-1)
    if name!='memchr':
        unterminated=source.replace('[9 x i8]','[8 x i8]')
        with font(tmp_path,unterminated,function='compute') as machine:
            with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(0xffffffffffffffff,0,10)


@pytest.mark.parametrize('name',['memcmp','bcmp','strcmp','strncmp','memchr','strlen','strnlen'])
def test_library_poison_bytes_are_explicitly_unsupported_and_guarded(name,tmp_path):
    source=search_source(name) if name in ('memchr','strlen','strnlen') else comparison_source(name)
    source=source.replace('store i64 %x,ptr %a,align 1','store i64 %x,ptr %a,align 1\nstore i8 poison,ptr %a')
    with font(tmp_path,source,function='compute') as machine:
        if name!='strlen' and name!='strcmp': assert machine.invoke(0,0,0)==(0xffffffffffffffff if name=='memchr' else 0)
        with pytest.raises(WasmTrap,match='unsupported_poison_bytes'): machine.invoke(0,0,1)


@pytest.mark.parametrize('source',[
    'declare i64 @memcmp(ptr,ptr,i64)',
    'declare i32 @memcmp(ptr,ptr,i32)',
    'declare fastcc i32 @memcmp(ptr,ptr,i64)',
    'declare i32 @memcmp(ptr,ptr,i64,...)',
])
def test_nonstandard_library_declarations_are_rejected(source):
    # Use the declared function's exact type in the call so LLVM verification
    # succeeds; the frontend must still reject a nonstandard libc contract.
    result='i64' if source.startswith('declare i64') else 'i32'
    width='i32' if source.endswith('i32)') else 'i64'
    cc='fastcc ' if 'fastcc' in source else ''
    signature='(ptr,ptr,i64,...) ' if '...' in source else ''
    source+=f'\ndefine i8 @compute(){{%r=call {cc}{result} {signature}@memcmp(ptr null,ptr null,{width} 0)\nret i8 7}}'
    with pytest.raises(LLVMError,match='standard ccc signature|variadic call sites'): compile_ir(source,function='compute')


@pytest.mark.parametrize('attribute',['nobuiltin','"no-builtins"','"no-builtin-memcmp"'])
@pytest.mark.parametrize('optimize',[False,True])
def test_library_nobuiltin_contracts_are_rejected_before_optimization(attribute,optimize):
    source='declare i32 @memcmp(ptr,ptr,i64)\ndefine i8 @compute()'+(' '+attribute if attribute!='nobuiltin' else '')+'{\n%r=call i32 @memcmp(ptr null,ptr null,i64 0)'+(' nobuiltin' if attribute=='nobuiltin' else '')+'\nret i8 7}'
    with pytest.raises(LLVMError,match='nobuiltin'): compile_ir(source,function='compute',optimize=optimize)
    if attribute=='nobuiltin':
        for name,signature,args,returned in [('memcmp','ptr,ptr,i64','ptr null,ptr null,i64 0','i32'),
                                              ('__memset_chk','ptr,i32,i64,i64','ptr null,i32 0,i64 0,i64 0','ptr')]:
            declaration=f'declare {returned} @{name}({signature}) nobuiltin\n'
            body=f'define i8 @compute(){{%r=call {returned} @{name}({args})\nret i8 7}}'
            with pytest.raises(LLVMError,match='nobuiltin'): compile_ir(declaration+body,function='compute',optimize=optimize)
            compile_ir(declaration+body.replace(f'({args})',f'({args}) builtin'),function='compute',optimize=optimize)


def test_scan_instruction_budget_is_enforced():
    with pytest.raises(ResourceLimit,match='max_lowered_instructions'):
        compile_ir(search_source('strlen'),function='compute',limits=Limits(max_lowered_instructions=1))


@pytest.mark.parametrize('op',['memcpy','memmove'])
def test_plain_library_copy_preserves_pointer_provenance_native(op,tmp_path):
    source=f'''declare ptr @{op}(ptr,ptr,i64)
define i32 @compute(i32 %value){{%a=alloca i32
%from=alloca ptr
%to=alloca ptr
store i32 %value,ptr %a
store ptr %a,ptr %from
%r=call ptr @{op}(ptr %to,ptr %from,i64 8)
%p=load ptr,ptr %r
%v=load i32,ptr %p
ret i32 %v}}'''
    with native_vector(tmp_path,source) as native,font(tmp_path,source,function='compute') as machine:
        for value in [0,1,0x80000000,0xffffffff]: assert machine.invoke(value)==native(value)


def test_pointer_bytes_are_not_exposed_by_library_scans(tmp_path):
    source='''@a=global i8 7
@p=global ptr @a
declare i64 @strnlen(ptr,i64)
define i64 @compute(i64 %n){%r=call i64 @strnlen(ptr @p,i64 %n)
ret i64 %r}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==0
        with pytest.raises(WasmTrap,match='pointer_as_integer'): machine.invoke(1)


@pytest.mark.parametrize('name',['memcmp','bcmp'])
def test_byte_comparison_validates_complete_span_even_if_first_bytes_differ(name,tmp_path):
    source=f'''@a=constant i8 1
@b=constant i8 2
declare i32 @{name}(ptr,ptr,i64)
define i32 @compute(i64 %n){{%r=call i32 @{name}(ptr @a,ptr @b,i64 %n)
ret i32 %r}}'''
    with font(tmp_path,source,function='compute') as machine:
        for n in [2,(1<<64)-1]:
            with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(n)


def test_memchr_ignores_unused_poison_character_without_noundef(tmp_path):
    source='''@a=global i8 7
declare ptr @memchr(ptr,i32,i64)
define i8 @compute(i64 %n){%p=call ptr @memchr(ptr @a,i32 poison,i64 %n)
ret i8 7}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1)


def test_unread_poison_after_terminator_or_match_is_ignored(tmp_path):
    for name in ['memchr','strnlen','strlen']:
        source=search_source(name).replace('store i64 %x,ptr %a,align 1',
            'store i64 %x,ptr %a,align 1\n%next=getelementptr i8,ptr %a,i64 1\nstore i8 poison,ptr %next')
        with font(tmp_path,source,function='compute') as machine: assert machine.invoke(0,0,9)==0


@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('explicit_control',[False,True])
def test_defined_byte_library_name_uses_custom_body_native(optimize,explicit_control,tmp_path):
    source='''define i32 @memcmp(ptr %a,ptr %b,i64 %n){ret i32 42}
define i32 @compute() "no-builtins" {%r=call i32 @memcmp(ptr null,ptr null,i64 0) nobuiltin
ret i32 %r}'''
    if not explicit_control: source=source.replace(' "no-builtins"','').replace(' nobuiltin','')
    with native_vector(tmp_path,source) as native,font(tmp_path,source,function='compute',optimize=optimize) as machine:
        assert machine.invoke()==native()==42
        assert machine.manifest['optimized'] is False
        if optimize:
            assert machine.manifest['optimization_skipped']=={'reason':'custom-library-definitions','functions':['memcmp']}


def test_defined_checked_library_name_is_not_replaced_by_optimizer(tmp_path):
    source='''define internal ptr @__memset_chk(ptr %p,i32 %value,i64 %count,i64 %bound){store i8 7,ptr %p
ret ptr %p}
define i8 @compute(){%a=alloca i8
%p=call ptr @__memset_chk(ptr %a,i32 42,i64 1,i64 1)
%r=load i8,ptr %p
ret i8 %r}'''
    # Native LLVM code generation also recognizes the known checked name;
    # nobuiltin retains the original explicit reference call for the oracle.
    reference=source.replace('i64 1,i64 1)','i64 1,i64 1) nobuiltin')
    with native_vector(tmp_path,reference) as native,font(tmp_path,source,function='compute',optimize=True) as machine:
        assert machine.invoke()==native()==7


def test_explicit_builtin_call_can_opt_in_with_no_builtins_caller(tmp_path):
    source=search_source('strnlen').replace('i64 %n){','i64 %n) "no-builtins" {').replace('ptr %a,i64 %n)','ptr %a,i64 %n) builtin')
    with native_vector(tmp_path,source) as native,font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0x0102030405060708,0,8)==native(0x0102030405060708,0,8)==8


@pytest.mark.parametrize('optimize',[False,True])
def test_string_attribute_values_cannot_override_no_builtins(optimize):
    source='''declare i64 @strnlen(ptr,i64)
define i64 @compute() "no-builtins" {%r=call i64 @strnlen(ptr null,i64 0) "note"="builtin"
ret i64 %r}'''
    with pytest.raises(LLVMError,match='nobuiltin'): compile_ir(source,function='compute',optimize=optimize)


@pytest.mark.parametrize('optimize',[False,True])
def test_quoted_attribute_values_are_not_no_builtin_keys(optimize,tmp_path):
    source='''declare i64 @strnlen(ptr,i64)
define i64 @compute() "note"="no-builtins" {%r=call i64 @strnlen(ptr null,i64 0)
ret i64 %r}'''
    with font(tmp_path,source,function='compute',optimize=optimize) as machine: assert machine.invoke()==0


@pytest.mark.parametrize('site',['argument','return'])
def test_library_declaration_noundef_contracts_apply_when_result_unused(site,tmp_path):
    source=('''declare i64 @strnlen(ptr noundef,i64)
define i8 @compute(){%r=call i64 @strnlen(ptr poison,i64 0)
ret i8 7}''' if site=='argument' else '''declare nonnull noundef ptr @memchr(ptr,i32,i64)
define i8 @compute(){%r=call ptr @memchr(ptr null,i32 0,i64 0)
ret i8 7}''')
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke()


@pytest.mark.parametrize('language',['clang','rust'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_frontend_byte_programs_against_native(language,binary,optimize,tmp_path):
    rust=language=='rust'
    compiler=(os.environ.get('RUSTC') or shutil.which('rustc')) if rust else shutil.which('clang')
    if not compiler: pytest.skip(language+' unavailable')
    src=HERE/'examples'/('bytes.rs' if rust else 'bytes.c')
    base=([compiler,'--edition=2021','-C','opt-level=3','-C','panic=abort',str(src)] if rust else [compiler,'-O2',str(src)])
    lib=tmp_path/'bytes.dylib'
    subprocess.run(base+(['--crate-type=cdylib','--cfg','native_reference'] if rust else ['-shared','-fPIC'])+['-o',str(lib)],check=True,capture_output=True)
    path=tmp_path/('bytes.bc' if binary else 'bytes.ll')
    subprocess.run(base+(['--crate-type=lib','--emit='+('llvm-bc' if binary else 'llvm-ir')] if rust else ['-emit-llvm','-c' if binary else '-S'])+['-o',str(path)],check=True,capture_output=True)
    library=ctypes.CDLL(str(lib));rng=random.Random(89)
    entries=[('byte_order',[64,64,32]),('byte_equal',[64,64,32]),('byte_find',[64,32,32]),('byte_length',[64]),('byte_bounded_length',[64,32])]
    if not rust: entries += [('string_order',[64,64]),('string_prefix_order',[64,64,32])]
    for name,widths in entries:
        symbol=('rust_' if rust else '')+name
        reference=getattr(library,symbol);reference.argtypes=[ctypes.c_uint64 if w==64 else ctypes.c_uint32 for w in widths];reference.restype=ctypes.c_uint32
        with font(tmp_path,path,function=symbol,optimize=optimize,limits=Limits(max_steps=32)) as machine:
            cases=[[0]*len(widths),[(1<<w)-1 for w in widths]]
            cases += [[rng.getrandbits(w) for w in widths] for _ in range(30)]
            if name in ('byte_order','byte_equal'): cases += [[0xff,0x80,n] for n in range(10)]
            if name=='byte_find': cases += [[0x0102030405060708,5,n] for n in range(10)]
            for values in cases: assert machine.invoke(*values)==reference(*values),(symbol,values)
