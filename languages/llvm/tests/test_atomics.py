# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Closed single-thread atomic semantics against actual native LLVM execution."""
import ctypes
import itertools
import os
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

OPS=['xchg','add','sub','and','nand','or','xor','max','min','umax','umin','uinc_wrap','udec_wrap','usub_cond','usub_sat']


def rmw_source(op,width=32,scope='',alignment=None):
    t=f'i{width}';alignment=alignment or width//8
    return f'''@g=global {t} 0,align 16
define {{{t},{t}}} @compute({t} %a,{t} %b){{
store {t} %a,ptr @g,align 16
%old=atomicrmw {op} ptr @g,{t} %b {scope}seq_cst,align {alignment}
%now=load atomic {t},ptr @g acquire,align {alignment}
%r0=insertvalue {{{t},{t}}} poison,{t} %old,0
%r=insertvalue {{{t},{t}}} %r0,{t} %now,1
ret {{{t},{t}}} %r}}'''


def replacement(op,a,b,width):
    mask=(1<<width)-1
    signed=lambda n:n-(1<<width) if n>>(width-1) else n
    if op=='xchg': v=b
    elif op=='add': v=a+b
    elif op=='sub': v=a-b
    elif op=='and': v=a&b
    elif op=='nand': v=~(a&b)
    elif op=='or': v=a|b
    elif op=='xor': v=a^b
    elif op in ('max','min'): v=(max if op=='max' else min)([a,b],key=signed)
    elif op in ('umax','umin'): v=(max if op=='umax' else min)(a,b)
    elif op=='uinc_wrap': v=0 if a>=b else a+1
    elif op=='udec_wrap': v=b if a==0 or a>b else a-1
    elif op=='usub_cond': v=a-b if a>=b else a
    else: v=max(a-b,0)
    return v&mask


@pytest.mark.parametrize('op',OPS)
@pytest.mark.parametrize('width',[8,16,32,64,128])
@pytest.mark.parametrize('binary',[False,True])
def test_atomic_rmw_native_old_and_new_values(op,width,binary,tmp_path):
    source=rmw_source(op,width);rng=random.Random(107)
    boundary=[0,1,(1<<(width-1))-1,1<<(width-1),(1<<width)-1]
    pairs=list(itertools.product(boundary,repeat=2))+[(rng.getrandbits(width),rng.getrandbits(width)) for _ in range(12)]
    if width==8: pairs+=list(itertools.product(range(8),repeat=2))
    with native_vector(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute') as machine:
        for a,b in pairs:
            args=encode([a,b],width);expected=tuple(encode([a,replacement(op,a,b,width)],width))
            assert machine.invoke(*args)==native(*args)==expected
        assert machine.manifest['atomic_memory_model']=='single-thread-per-shape'


@pytest.mark.parametrize('op',OPS)
def test_atomic_rmw_with_optional_optimization_native(op,tmp_path):
    source=rmw_source(op)
    with native_vector(tmp_path,source) as native,font(tmp_path,source,function='compute',optimize=True) as machine:
        for a,b in [(0,0),(0xffffffff,1),(0x80000000,0x7fffffff),(7,5)]: assert machine.invoke(a,b)==native(a,b)


def cas_source(width=32,weak=False,scope='',orders='seq_cst acquire'):
    t=f'i{width}'
    return f'''@g=global {t} 0,align 16
define {{{t},i1,{t}}} @compute({t} %a,{t} %expected,{t} %new){{
store atomic {t} %a,ptr @g release,align {width//8}
%pair=cmpxchg {'weak ' if weak else ''}ptr @g,{t} %expected,{t} %new {scope}{orders},align {width//8}
%old=extractvalue {{{t},i1}} %pair,0
%won=extractvalue {{{t},i1}} %pair,1
%now=load atomic {t},ptr @g acquire,align {width//8}
%r0=insertvalue {{{t},i1,{t}}} poison,{t} %old,0
%r1=insertvalue {{{t},i1,{t}}} %r0,i1 %won,1
%r=insertvalue {{{t},i1,{t}}} %r1,{t} %now,2
ret {{{t},i1,{t}}} %r}}'''


@pytest.mark.parametrize('width',[8,16,32,64,128])
@pytest.mark.parametrize('weak',[False,True])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_cmpxchg_native_success_failure_and_weak_refinement(width,weak,binary,optimize,tmp_path):
    source=cas_source(width,weak);rng=random.Random(109)
    # The font chooses the permitted no-spurious-failure refinement of weak CAS.
    with native_vector(tmp_path,source.replace('cmpxchg weak','cmpxchg')) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for _ in range(15):
            a,new=rng.getrandbits(width),rng.getrandbits(width)
            for expected in [a,a^1]:
                args=encode([a,expected,new],width)
                result=tuple(encode([a],width)+[int(a==expected)]+encode([new if a==expected else a],width))
                assert machine.invoke(*args)==native(*args)==result


@pytest.mark.parametrize('scope',['','syncscope("singlethread") '])
@pytest.mark.parametrize('orders',['monotonic monotonic','acquire acquire','release monotonic','acq_rel acquire','seq_cst seq_cst'])
def test_cmpxchg_orderings_and_scopes_native(scope,orders,tmp_path):
    source=cas_source(scope=scope,orders=orders)
    with native_vector(tmp_path,source) as native,font(tmp_path,source,function='compute') as machine:
        for args in [(7,7,11),(7,0,11)]: assert machine.invoke(*args)==native(*args)


@pytest.mark.parametrize('scope',['','syncscope("singlethread") '])
@pytest.mark.parametrize('ordering',['unordered','monotonic','seq_cst'])
def test_atomic_load_store_native_orderings(scope,ordering,tmp_path):
    source=f'''@g=global i64 0
define i64 @compute(i64 %a){{store atomic i64 %a,ptr @g {scope}{ordering},align 8
%r=load atomic i64,ptr @g {scope}{ordering},align 8
ret i64 %r}}'''
    with native_vector(tmp_path,source) as native,font(tmp_path,source,function='compute') as machine:
        for a in [0,1,0x8000000000000000,0xffffffffffffffff]: assert machine.invoke(a)==native(a)==a


@pytest.mark.parametrize('scope',['','syncscope("singlethread") '])
@pytest.mark.parametrize('ordering',['acquire','release','acq_rel','seq_cst'])
def test_fences_preserve_single_thread_results_native(scope,ordering,tmp_path):
    source=f'''define i32 @compute(i32 %x){{fence {scope}{ordering}
%r=add i32 %x,7
ret i32 %r}}'''
    with native_vector(tmp_path,source) as native,font(tmp_path,source,function='compute') as machine:
        for x in [0,1,0xffffffff]: assert machine.invoke(x)==native(x)


@pytest.mark.parametrize('op',['cmpxchg','xchg'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_atomic_pointer_provenance_and_comparison_native(op,binary,optimize,tmp_path):
    source='''@a=constant i32 7
@b=constant i32 11
@zero=constant i32 0
@slot=global ptr @a
define {i1,i1,i32} @compute(i1 %mismatch,i1 %null){
 store atomic ptr @a,ptr @slot release,align 8
 %expected=select i1 %mismatch,ptr @b,ptr @a
 %new=select i1 %null,ptr null,ptr @b
'''
    source+=('''%pair=cmpxchg ptr @slot,ptr %expected,ptr %new seq_cst acquire,align 8
 %old=extractvalue {ptr,i1} %pair,0
 %won=extractvalue {ptr,i1} %pair,1
''' if op=='cmpxchg' else '''%old=atomicrmw xchg ptr @slot,ptr %new seq_cst,align 8
 %won=icmp eq ptr %old,@a
''')
    source+='''%same=icmp eq ptr %old,@a
 %current=load atomic ptr,ptr @slot acquire,align 8
 %empty=icmp eq ptr %current,null
 %safe=select i1 %empty,ptr @zero,ptr %current
 %value=load i32,ptr %safe
 %r0=insertvalue {i1,i1,i32} poison,i1 %same,0
 %r1=insertvalue {i1,i1,i32} %r0,i1 %won,1
 %r=insertvalue {i1,i1,i32} %r1,i32 %value,2
 ret {i1,i1,i32} %r}'''
    with native_vector(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for mismatch,null in itertools.product(range(2),repeat=2):
            assert machine.invoke(mismatch,null)==native(mismatch,null)


def memory_source(op):
    statements={
        'load':'%r=load atomic i32,ptr %p seq_cst,align 4',
        'store':'store atomic i32 7,ptr %p seq_cst,align 4',
        'rmw':'%r=atomicrmw add ptr %p,i32 1 seq_cst,align 4',
        'cas':'%r=cmpxchg ptr %p,i32 0,i32 7 seq_cst acquire,align 4',
    }
    return '''@data=global [8 x i8] zeroinitializer,align 8
define i8 @compute(i1 %take,i64 %offset){
 %p=getelementptr i8,ptr @data,i64 %offset
 br i1 %take,label %yes,label %no
yes:
'''+statements[op]+'''
 ret i8 7
no: ret i8 9}'''


@pytest.mark.parametrize('op',['load','store','rmw','cas'])
def test_atomic_access_bounds_alignment_and_predication(op,tmp_path):
    source=memory_source(op)
    with native_vector(tmp_path,source) as native,font(tmp_path,source,function='compute') as machine:
        for offset in [0,4]: assert machine.invoke(1,offset)==native(1,offset)==7
        for offset in [1,5,8,(1<<64)-1]:
            assert machine.invoke(0,offset)==9
            with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(1,offset)
    source=source.replace('ptr %p','ptr null')
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0,0)==9
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(1,0)


@pytest.mark.parametrize('op',['rmw','cas'])
@pytest.mark.parametrize('compare',[0,1])
def test_atomic_rmw_and_cas_require_writable_objects(op,compare,tmp_path):
    source=memory_source(op).replace('@data=global','@data=constant').replace('i32 0,i32 7',f'i32 {compare},i32 7')
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0,0)==9
        with pytest.raises(WasmTrap,match='readonly_memory'): machine.invoke(1,0)


@pytest.mark.parametrize('operation',[
    '%r=load atomic i32,ptr @g acquire,align 4',
    'store atomic i32 poison,ptr @g release,align 4',
    '%r=atomicrmw xchg ptr @g,i32 poison seq_cst,align 4',
    '%r=atomicrmw add ptr @g,i32 1 seq_cst,align 4',
    '%r=cmpxchg ptr @g,i32 poison,i32 9 seq_cst acquire,align 4',
    '%r=cmpxchg ptr @g,i32 8,i32 poison seq_cst acquire,align 4',
])
def test_atomic_poison_support_diagnostic_is_predicated(operation,tmp_path):
    initial='poison' if operation.startswith(('%r=load','%r=atomicrmw add')) else '7'
    source=f'''@g=global i32 {initial}
define i8 @compute(i1 %take){{br i1 %take,label %yes,label %no
yes: {operation}
ret i8 7
no: ret i8 9}}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==9
        with pytest.raises(WasmTrap,match='unsupported_poison_atomic'): machine.invoke(1)


@pytest.mark.parametrize('op',['load','store','rmw','cas','fence'])
@pytest.mark.parametrize('optimize',[False,True])
def test_target_specific_atomic_scopes_are_rejected(op,optimize):
    source=(memory_source(op).replace('seq_cst','syncscope("agent") seq_cst',1) if op!='fence' else
            'define i8 @compute(){fence syncscope("agent") seq_cst\nret i8 7}')
    with pytest.raises(LLVMError,match='atomic scopes'): compile_ir(source,function='compute',optimize=optimize)


@pytest.mark.parametrize('op',['load','store','rmw','cas'])
@pytest.mark.parametrize('optimize',[False,True])
def test_under_aligned_atomic_types_are_rejected_before_optimization(op,optimize):
    with pytest.raises(LLVMError,match='natural alignment'):
        compile_ir(memory_source(op).replace('align 4','align 1'),function='compute',optimize=optimize)


@pytest.mark.parametrize('op',['load','store','rmw','cas'])
@pytest.mark.parametrize('optimize',[False,True])
def test_volatile_atomic_accesses_preserve_bounds_and_predication(op,optimize,tmp_path):
    source=memory_source(op)
    for original in ['load atomic','store atomic','atomicrmw','cmpxchg']:
        source=source.replace(original,original+' volatile')
    with font(tmp_path,bitcode(source),function='compute',optimize=optimize) as machine:
        assert machine.invoke(1,4)==7
        assert machine.invoke(0,8)==9
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(1,8)


def test_volatile_atomic_rmw_returns_previous_and_stores_new_value(tmp_path):
    source=rmw_source('add').replace('atomicrmw add','atomicrmw volatile add')
    with font(tmp_path,bitcode(source),optimize=True) as machine:
        assert machine.invoke(7,5)==(7,12)


def test_atomic_pointer_compare_cannot_inspect_stack_tokens(tmp_path):
    source='''@slot=global ptr null
declare ptr @llvm.stacksave.p0()
define i8 @compute(){%token=call ptr @llvm.stacksave.p0()
%r=cmpxchg ptr @slot,ptr %token,ptr null seq_cst acquire,align 8
ret i8 7}'''
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='stack_token_as_pointer'): machine.invoke()


@pytest.mark.parametrize('binary',[False,True])
def test_atomic_function_pointers_survive_indirect_dispatch_native(binary,tmp_path):
    source=(HERE/'examples/atomic-dispatch.ll').read_text()
    with native_vector(tmp_path,source,function='atomic_dispatch') as native,font(tmp_path,bitcode(source) if binary else source,function='atomic_dispatch') as machine:
        rng=random.Random(127)
        for _ in range(25):
            x=rng.getrandbits(32)
            for which in [0,1]: assert machine.invoke(which,x)==native(which,x)


@pytest.mark.parametrize('language',['clang','rust'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_native_clang_and_rust_atomic_programs(language,binary,optimize,tmp_path):
    rust=language=='rust'
    compiler=(os.environ.get('RUSTC') or shutil.which('rustc')) if rust else shutil.which('clang')
    if not compiler: pytest.skip(language+' unavailable')
    src=HERE/'examples'/('atomics.rs' if rust else 'atomics.c')
    base=([compiler,'--edition=2021','-C','opt-level=3','-C','panic=abort',str(src)] if rust else [compiler,'-std=c11','-O1',str(src)])
    lib=tmp_path/'atomics.dylib'
    subprocess.run(base+(['--crate-type=cdylib','--cfg','native_reference'] if rust else ['-shared','-fPIC'])+['-o',str(lib)],check=True,capture_output=True)
    path=tmp_path/('atomics.bc' if binary else 'atomics.ll')
    subprocess.run(base+(['--crate-type=lib','--emit='+('llvm-bc' if binary else 'llvm-ir')] if rust else ['-emit-llvm','-c' if binary else '-S'])+['-o',str(path)],check=True,capture_output=True)
    library=ctypes.CDLL(str(lib));rng=random.Random(113)
    for name,arity,result in [('atomic_sequence',3,64),('atomic_compare',3,64),('atomic_retry',2,32)]:
        symbol=('rust_' if rust else '')+name
        reference=getattr(library,symbol);reference.argtypes=[ctypes.c_uint32]*arity;reference.restype=ctypes.c_uint64 if result==64 else ctypes.c_uint32
        with font(tmp_path,path,function=symbol,optimize=optimize,limits=Limits(max_steps=32)) as machine:
            cases=[[0]*arity,[0xffffffff]*arity]+[[rng.getrandbits(32) for _ in range(arity)] for _ in range(30)]
            if name=='atomic_compare': cases += [[a,a,d] for a,d in [(7,99),(0xffffffff,0),(0x80000000,0xffffffff)]]
            for values in cases: assert machine.invoke(*values)==reference(*values),(symbol,values)
