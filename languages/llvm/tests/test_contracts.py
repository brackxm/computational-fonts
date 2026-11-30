# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Result metadata and pointer assumptions, compared with native execution."""
import itertools
import os
import random
import shutil
import subprocess
import ctypes

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font, evaluate
from test_bits_hints import native, bitcode
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap


@pytest.mark.parametrize('width',[65,128])
@pytest.mark.parametrize('tag',['dereferenceable','dereferenceable_or_null'])
@pytest.mark.parametrize('size',[1<<64,(1<<64)+1])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_wide_assume_dereferenceability_rejects_unrepresentable_sizes(width,tag,size,binary,optimize):
    source=f'''declare void @llvm.assume(i1)
define i8 @f(){{%p=alloca i8
 call void @llvm.assume(i1 true) ["{tag}"(ptr %p,i{width} {size})]
 ret i8 7}}'''
    with pytest.raises(LLVMError,match='byte count must fit in 64 bits'):
        compile_ir(bitcode(source) if binary else source,optimize=optimize)


@pytest.mark.parametrize('width',[65,128])
@pytest.mark.parametrize('tag',['dereferenceable','dereferenceable_or_null'])
@pytest.mark.parametrize('binary',[False,True])
def test_wide_assume_dereferenceability_accepts_representable_sizes(width,tag,binary,tmp_path):
    source=f'''declare void @llvm.assume(i1)
define i8 @f(i1 %large){{%p=alloca i8
 br i1 %large,label %bad,label %good
good:
 call void @llvm.assume(i1 true) ["{tag}"(ptr %p,i{width} 1)]
 ret i8 7
bad:
 call void @llvm.assume(i1 true) ["{tag}"(ptr %p,i{width} {(1<<64)-1})]
 ret i8 8}}'''
    with native(source,8,[1]) as reference, font(tmp_path,bitcode(source) if binary else source) as machine:
        assert machine.invoke(0)==reference(0)==7
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1)


def ranged_source(width,site,bounds='-2,1',noundef=False):
    typ = f'i{width}'
    if site=='load':
        body = f'%slot=alloca {typ}\nstore {typ} %x,ptr %slot\n%r=load {typ},ptr %slot,!range !0'
        if noundef: body += ',!noundef !1'
        prelude = ''
    else:
        prelude = f'define {typ} @identity({typ} %x){{ret {typ} %x}}\n'
        if site=='indirect':
            prelude += f'define {typ} @other({typ} %x){{ret {typ} %x}}\n'
            body = f'%c=icmp eq {typ} %x,0\n%p=select i1 %c,ptr @identity,ptr @other\n'
        else: body = ''
        body += f'%r=call {"noundef " if noundef else ""}{typ} '+(
            '%p' if site=='indirect' else '@identity')+f'({typ} %x),!range !0'
    values = ','.join(typ+' '+x for x in bounds.split(','))
    return prelude+f'define {typ} @f({typ} %x){{{body}\nret {typ} %r}}\n!0=!{{{values}}}\n!1=!{{}}'


@pytest.mark.parametrize('width',[1,8,16,32,64])
@pytest.mark.parametrize('site',['load','call','indirect'])
@pytest.mark.parametrize('binary',[False,True])
def test_range_metadata_native_and_harfbuzz(width,site,binary,tmp_path):
    source = ranged_source(width,site)
    mask = (1<<width)-1
    rng = random.Random(width)
    cases = list(range(1<<width)) if width<=8 else [0,1,2,mask-2,mask-1,mask]
    cases += [rng.getrandbits(width) for _ in range(30)]
    with native(source,width,[width]) as reference, font(tmp_path,bitcode(source) if binary else source,function='f') as machine:
        for x in cases:
            if x>=((mask-1)&mask) or x<1:
                # At i1, [-2,1) canonicalizes to [0,1), containing only zero.
                valid = x==0 if width==1 else True
            else: valid = False
            if valid: assert machine.invoke(x)==reference(x)&mask
            else:
                with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(x)


@pytest.mark.parametrize('site',['load','call','indirect'])
def test_range_union_exhaustive_and_unused_poison(site,tmp_path):
    source = ranged_source(8,site,'-8,-4,0,2,5,8')
    program = compile_ir(source,function='f')
    allowed = set(range(248,252))|{0,1,5,6,7}
    with native(source,8,[8]) as reference, font(tmp_path,source,function='f') as machine:
        for x in range(256):
            result,flags = evaluate(program,[x])
            if x in allowed:
                assert (result,flags)==((reference(x),),set())
                assert machine.invoke(x)==x
            else: assert flags=={'trap.poison_result'}
    source = source.replace('ret i8 %r','%v=select i1 false,i8 %r,i8 7\nret i8 %v')
    with font(tmp_path,source,function='f') as machine: assert machine.invoke(100)==7


@pytest.mark.parametrize('site',['load','call','indirect'])
def test_range_noundef_faults_even_when_result_is_unused(site,tmp_path):
    source = ranged_source(8,site,noundef=True).replace('ret i8 %r','ret i8 7')
    with font(tmp_path,source,function='f') as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(7)


def test_range_poison_freeze_and_inactive_branch(tmp_path):
    source = '''define i8 @f(i1 %take,i8 %x){
 %slot=alloca i8
 store i8 %x,ptr %slot
 br i1 %take,label %yes,label %no
yes:
 %v=load i8,ptr %slot,!range !0,!noundef !1
 ret i8 %v
no: ret i8 7}
!0=!{i8 0,i8 2}
!1=!{}'''
    with font(tmp_path,source) as machine:
        assert machine.invoke(0,250)==7
        assert machine.invoke(1,1)==1
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1,250)
    source = source.replace(',!noundef !1','').replace('ret i8 %v','%r=freeze i8 %v\nret i8 %r')
    with font(tmp_path,source) as machine: assert machine.invoke(1,250)==0


def pointer_source(tag,unused=False):
    return f'''define i1 @f(i64 %index){{
 %data=alloca [8 x i8],align 16
 %slot=alloca ptr
 %p=getelementptr i8,ptr %data,i64 %index
 %null=icmp eq i64 %index,9
 %chosen=select i1 %null,ptr null,ptr %p
 store ptr %chosen,ptr %slot
 %v=load ptr,ptr %slot,!{tag} !0
 %r=icmp ne ptr %v,null
 ret i1 {'true' if unused else '%r'}}}
!0=!{{i64 4}}'''


@pytest.mark.parametrize('tag',['align','dereferenceable','dereferenceable_or_null'])
@pytest.mark.parametrize('unused',[False,True])
@pytest.mark.parametrize('binary',[False,True])
def test_pointer_load_contracts_native_and_diagnostics(tag,unused,binary,tmp_path):
    source = pointer_source(tag,unused)
    with native(source,1,[64]) as reference, font(tmp_path,bitcode(source) if binary else source) as machine:
        for index in [0,1,2,3,4,5,7,8,9]:
            valid = (index%4==0 or index==9) if tag=='align' else index<=4 or (tag.endswith('_or_null') and index==9)
            if valid: assert machine.invoke(index)==reference(index)&1
            elif tag=='align' and unused: assert machine.invoke(index)==1
            else:
                with pytest.raises(WasmTrap,match='poison_result' if tag=='align' else 'undefined_behavior'):
                    machine.invoke(index)


def test_align_load_noundef_and_dereferenceable_poison(tmp_path):
    source = pointer_source('align',True).replace('!align !0','!align !0,!noundef !1')+'\n!1=!{}'
    with font(tmp_path,source) as machine:
        assert machine.invoke(0)==1
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1)
    source = pointer_source('dereferenceable',True).replace('store ptr %chosen','store ptr poison')
    with font(tmp_path,source) as machine:
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(0)


@pytest.mark.parametrize('offset',[0,1])
@pytest.mark.parametrize('binary',[False,True])
def test_assume_alignment_offset_bundles_native(offset,binary,tmp_path):
    source = f'''declare void @llvm.assume(i1)
define i8 @f(i1 %take,i64 %index){{
 %data=alloca [16 x i8],align 16
 %"align ( )"=getelementptr i8,ptr %data,i64 %index
 br i1 %take,label %yes,label %no
yes:
 call void @llvm.assume(i1 true) [ "align"(ptr %"align ( )",i64 4,i64 {offset}),"nonnull"(ptr %"align ( )") ]
 ret i8 8
no: ret i8 7}}'''
    with native(source,8,[1,64]) as reference, font(tmp_path,bitcode(source) if binary else source) as machine:
        for index in range(16):
            assert machine.invoke(0,index)==reference(0,index)==7
            if index%4==offset: assert machine.invoke(1,index)==reference(1,index)==8
            else:
                with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1,index)


@pytest.mark.parametrize('tag',['nonnull','dereferenceable','dereferenceable_or_null'])
def test_assume_pointer_bundles_are_guarded_native(tag,tmp_path):
    number = ',i64 4' if tag!='nonnull' else ''
    source = f'''declare void @llvm.assume(i1)
define i8 @f(i1 %take,i64 %index){{
 %data=alloca [8 x i8],align 16
 %p=getelementptr i8,ptr %data,i64 %index
 %null=icmp eq i64 %index,9
 %chosen=select i1 %null,ptr null,ptr %p
 br i1 %take,label %yes,label %no
yes:
 call void @llvm.assume(i1 true) [ "{tag}"(ptr %chosen{number}) ]
 ret i8 8
no: ret i8 7}}'''
    with native(source,8,[1,64]) as reference, font(tmp_path,source) as machine:
        for index in range(10):
            assert machine.invoke(0,index)==reference(0,index)==7
            valid = index!=9 if tag=='nonnull' else index<=4 or (tag.endswith('_or_null') and index==9)
            if valid: assert machine.invoke(1,index)==reference(1,index)==8
            else:
                with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1,index)


@pytest.mark.parametrize('value',['poison','undef','7'])
def test_assume_noundef_bundle(value,tmp_path):
    source = f'''declare void @llvm.assume(i1)
define i8 @f(i1 %take){{
 br i1 %take,label %yes,label %no
yes: call void @llvm.assume(i1 true) [ "noundef"(i8 {value}) ]
 ret i8 8
no: ret i8 7}}'''
    with font(tmp_path,source) as machine:
        assert machine.invoke(0)==7
        if value=='poison':
            with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1)
        else: assert machine.invoke(1)==8  # Explicit undef is refined to zero.


@pytest.mark.parametrize('bundle',[
    '"align"(ptr null)',
    '"align"(ptr null,i64 4,ptr null)',
    '"dereferenceable"(ptr null,ptr null)',
    '"separate_storage"(ptr null,i64 %x)',
    '"cold"(ptr null)',
    '"\\FF"()',
])
@pytest.mark.parametrize('optimize',[False,True])
def test_unsupported_assume_contracts_rejected_before_optimization(bundle,optimize):
    source = f'''declare void @llvm.assume(i1)
define i8 @f(i64 %x){{call void @llvm.assume(i1 true) [{bundle}]
ret i8 7}}'''
    with pytest.raises(LLVMError): compile_ir(source,optimize=optimize)


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('model',['opaque','virtual'])
def test_separate_storage_compares_allocations_even_when_offsets_differ(binary,model,tmp_path):
    source = '''declare void @llvm.assume(i1)
define i8 @f(i1 %execute, i1 %same, i1 %null) {
  %a = alloca [8 x i8]
  %b = alloca [8 x i8]
  %base = select i1 %same, ptr %a, ptr %b
  %offset = getelementptr i8, ptr %base, i64 5
  %other = select i1 %null, ptr null, ptr %offset
  br i1 %execute, label %check, label %skip
check:
  call void @llvm.assume(i1 true) ["cold"(), "separate_storage"(ptr %a, ptr %other),
                                  "ignore"(ptr poison, i129 poison)]
  ret i8 9
skip:
  ret i8 7
}'''
    with font(tmp_path,bitcode(source) if binary else source,pointer_model=model,optimize=True) as machine:
        assert machine.manifest['optimization_skipped']=={'reason':'assume-bundle-contracts'}
        assert machine.invoke(0,1,0)==7
        assert machine.invoke(1,0,0)==9
        assert machine.invoke(1,1,1)==9
        with pytest.raises(WasmTrap,match='undefined_behavior'):
            machine.invoke(1,1,0)


@pytest.mark.parametrize('binary',[False,True])
def test_runtime_assume_alignment_and_offset(binary):
    source = '''declare void @llvm.assume(i1)
define i1 @f(i64 %raw, i8 %align, i8 %offset) {
  %p = inttoptr i64 %raw to ptr
  call void @llvm.assume(i1 true) ["align"(ptr %p, i8 %align, i8 %offset)]
  ret i1 true
}'''
    program = compile_ir(bitcode(source) if binary else source,pointer_model='virtual',optimize=True)
    for args in [(17,16,1),(17,0,17),(17,3,17),(5,1,0),(255,3,255)]:
        assert evaluate(program,args)==((1,),set())
    for args in [(17,16,0),(17,0,0),(17,3,0),(17,8,2),((1<<64)-1,3,255)]:
        assert 'trap.undefined_behavior' in evaluate(program,args)[1]


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('tag',['dereferenceable','dereferenceable_or_null'])
def test_runtime_assume_size_and_null(binary,tag,tmp_path):
    source = f'''declare void @llvm.assume(i1)
define i8 @f(i1 %take, i1 %null, i64 %size) {{
  %data = alloca [8 x i8]
  %offset = getelementptr i8, ptr %data, i64 2
  %pointer = select i1 %null, ptr null, ptr %offset
  br i1 %take, label %check, label %skip
check:
  tail call void @llvm.assume(i1 true) ["{tag}"(ptr %pointer, i64 %size), "ignore"(i1 poison)]
  ret i8 7
skip:
  ret i8 5
}}'''
    with font(tmp_path,bitcode(source) if binary else source,optimize=True) as machine:
        assert machine.invoke(0,1,7)==5
        assert machine.invoke(1,0,6)==7
        assert machine.invoke(1,1,0)==7
        with pytest.raises(WasmTrap,match='undefined_behavior'):
            machine.invoke(1,0,7)
        if tag=='dereferenceable_or_null':
            assert machine.invoke(1,1,7)==7
        else:
            with pytest.raises(WasmTrap,match='undefined_behavior'):
                machine.invoke(1,1,7)


def test_runtime_size_verification_checks_dominance():
    source = '''declare void @llvm.assume(i1)
define void @f(i1 %choose, i64 %x) {
  br i1 %choose, label %calc, label %end
calc:
  %size = add i64 %x, 1
  br label %end
end:
  call void @llvm.assume(i1 true) ["dereferenceable"(ptr null, i64 %size)]
  ret void
}'''
    with pytest.raises(LLVMError,match='does not dominate'):
        compile_ir(source)


def test_bundles_on_other_calls_and_zero_deref_metadata_rejected():
    source = '''define void @other(){ret void}
define i8 @f(){call void @other() ["deopt"()]
ret i8 7}'''
    with pytest.raises(LLVMError,match='only on llvm.assume'): compile_ir(source,function='f')
    source = pointer_source('dereferenceable').replace('!{i64 4}','!{i64 0}')
    with pytest.raises(LLVMError,match='positive byte count'): compile_ir(source,optimize=True)


@pytest.mark.parametrize('language',['clang','clang_raw','rust'])
def test_frontend_contracts_against_native(language,tmp_path):
    rust = language=='rust'
    compiler = (os.environ.get('RUSTC') or shutil.which('rustc')) if rust else shutil.which('clang')
    if not compiler: pytest.skip(language+' unavailable')
    source = HERE/'examples'/('contracts.rs' if rust else 'contracts.c')
    library_path = tmp_path/'contracts.dylib'
    if rust:
        base = [compiler,'--edition=2021','-C','opt-level=1','-C','panic=abort',str(source)]
        command = base+['--crate-type=cdylib','--cfg','native_reference']
    else:
        base = [compiler,'-O1','-fno-vectorize','-fno-slp-vectorize',str(source)]
        command = base+['-shared','-fPIC']
    subprocess.run(command+['-o',str(library_path)],check=True,capture_output=True)
    library = ctypes.CDLL(str(library_path))
    functions = ['rust_bool_lookup','rust_reference_lookup'] if rust else ['bool_lookup','aligned_lookup','offset_lookup']
    for suffix,mode in [('ll','llvm-ir' if rust else '-S'),('bc','llvm-bc' if rust else '-c')]:
        path = tmp_path/('contracts.'+suffix)
        command = (base+['--crate-type=lib','--emit='+mode] if rust else
                   base+['-emit-llvm',mode]+(['-Xclang','-disable-llvm-passes'] if language=='clang_raw' else []))
        subprocess.run(command+['-o',str(path)],check=True,capture_output=True)
        with (llvm.parse_bitcode(path.read_bytes()) if suffix=='bc' else llvm.parse_assembly(path.read_text())) as module:
            spelling = str(module)
        if rust or language=='clang':
            assert '!range' in spelling and '!noundef' in spelling
        if rust: assert '!align' in spelling and '!nonnull' in spelling
        else: assert '"align"(ptr ' in spelling and 'i64 16, i64 1)' in spelling
        rng = random.Random(17)
        cases = list(itertools.product(range(4),[0,0xffffffff,0x80000000]))
        cases += [tuple(rng.getrandbits(32) for _ in range(2)) for _ in range(30)]
        for function in functions:
            reference = getattr(library,function)
            reference.argtypes=[ctypes.c_uint32]*2; reference.restype=ctypes.c_uint32
            with font(tmp_path,path,function=function,limits=Limits(max_memory_bytes=256)) as machine:
                for index,value in cases: assert machine.invoke(index,value)==reference(index,value)


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_metadata_slots_follow_module_across_multiple_functions(binary,optimize,tmp_path):
    source = '''define i8 @uncalled(ptr %p){
 %v=load i8,ptr %p,!range !0
 ret i8 %v}
define i8 @first(i8 %x){
 %p=alloca i8
 store i8 %x,ptr %p
 %"!12"=load i8,ptr %p,!range !1
 ret i8 %"!12"}
define i8 @second(i8 %x){
 %p=alloca i8
 store i8 %x,ptr %p
 %v=load i8,ptr %p,!range !2
 ret i8 %v}
define i8 @f(i1 %which,i8 %x,i8 %y){
 %a=call i8 @first(i8 %x)
 %b=call i8 @second(i8 %y)
 %p=select i1 %which,ptr @first,ptr @second
 %c=call i8 %p(i8 %x),!callees !3
 %d=add i8 %a,%b
 %r=add i8 %d,%c
 ret i8 %r}
!0=!{i8 4,i8 8}
!1=!{i8 0,i8 4}
!2=!{i8 8,i8 12}
!3=!{ptr @first}'''
    with native(source,8,[1,8,8]) as reference, font(
            tmp_path,bitcode(source) if binary else source,function='f',optimize=optimize) as machine:
        assert machine.manifest['indirect_calls'][0]['declared_targets']==['first']
        for x,y in itertools.product(range(4),range(8,12)):
            assert machine.invoke(1,x,y)==reference(1,x,y)==x*2+y
        if not optimize:
            with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(1,4,8)
            with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(1,0,12)
            with pytest.raises(WasmTrap,match='invalid_indirect_call'): machine.invoke(0,0,8)
