# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Predicated first-nonzero search against native bit masks and scalar C."""
import ctypes
import itertools
import random
import re
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font
from test_bits_hints import bitcode
from test_vectors import native_vector
from test_masked_memory import encode
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap
from fontcircuit.gsub.circuit import ResourceLimit
from build_examples import DEMOS, demo_options


def source(width=32,count=4,result=32,zero_poison=False):
    v,m=f'<{count} x i{width}>',f'<{count} x i1>'
    name=f'llvm.vp.cttz.elts.i{result}.v{count}i{width}'
    return f'''declare i{result} @{name}({v},i1 immarg,{m},i32)
define i{result} @compute({v} %values,{m} %mask,i32 %evl){{
%r=call i{result} @{name}({v} %values,i1 {str(zero_poison).lower()},{m} %mask,i32 %evl)
ret i{result} %r}}'''


def native_reference(text):
    """LLVM 20 x86 cannot legalize VP_CTTZ_ELTS masks, even at <4 x i32>.

    Independently compare lanes, pack active nonzeros into a scalar mask, count
    trailing bits, and clamp the result to EVL. No font lowering is used here.
    Only well-defined cases (including the true zero-poison flag) run natively.
    """
    bodies=[]
    with llvm.parse_assembly(text) as module:
        for function in module.functions:
            if not function.name.startswith('llvm.vp.cttz.elts.'):continue
            vector,flag,mask,length=function.global_value_type.get_function_parameters()
            count=vector.element_count;result=function.global_value_type.get_function_return()
            positions='<'+','.join(f'i32 {i}' for i in range(count))+'>'
            cast='trunc' if int(str(result)[1:])<32 else 'zext'
            returned='%index' if str(result)=='i32' else '%r'
            body=f'''define {result} @reference.{function.name}({vector} %values,i1 %zero_poison,{mask} %mask,i32 %evl){{
%nonzero=icmp ne {vector} %values,zeroinitializer
%length0=insertelement <{count} x i32> poison,i32 %evl,i32 0
%lengths=shufflevector <{count} x i32> %length0,<{count} x i32> poison,<{count} x i32> zeroinitializer
%within=icmp ult <{count} x i32> {positions},%lengths
%enabled=and {mask} %mask,%within
%hits=and {mask} %enabled,%nonzero
%bits=bitcast {mask} %hits to i{count}
%wide=zext i{count} %bits to i32
%first=call i32 @llvm.cttz.i32(i32 %wide,i1 false)
%index=call i32 @llvm.umin.i32(i32 %first,i32 %evl)
'''+(f'%r={cast} i32 %index to {result}\n' if str(result)!='i32' else '')+f'ret {result} {returned}}}'
            bodies.append((function.name,body))
    for name,body in bodies:
        text=re.sub(r'^declare [^\n]*@'+re.escape(name)+r'\([^\n]*\)[^\n]*$',body,text,flags=re.M)
        text=text.replace('@'+name+'(','@reference.'+name+'(')
    return text+'\ndeclare i32 @llvm.cttz.i32(i32,i1 immarg)\ndeclare i32 @llvm.umin.i32(i32,i32)\n'


@pytest.mark.parametrize('width',[1,3,8,33,65,128])
@pytest.mark.parametrize('count',[1,3,16])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_masked_first_nonzero_native(width,count,binary,optimize,tmp_path):
    text=source(width,count);rng=random.Random(802+width)
    masks=range(1<<count) if count<4 else [0,1,0xaaaa,0x8000,0xffff]
    with native_vector(tmp_path,native_reference(text)) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for evl,bits in itertools.product(range(count+1),masks):
            values=[rng.getrandbits(width) if rng.randrange(2) else 0 for _ in range(count)]
            mask=[bits>>i&1 for i in range(count)]
            args=encode(values,width)+mask+[evl]
            expected=next((i for i in range(evl) if mask[i] and values[i]),evl)
            assert machine.invoke(*args)==native(*args)==expected,(values,mask,evl)
        assert machine.manifest.get('vector_search_intrinsics') or optimize
        assert machine.manifest.get('vp_intrinsics') or optimize


@pytest.mark.parametrize('result,count',[(1,1),(2,3),(5,16),(33,3),(65,3),(128,3)])
@pytest.mark.parametrize('zero_poison',[False,True])
def test_search_result_widths_and_empty_contract(result,count,zero_poison,tmp_path):
    text=source(count=count,result=result,zero_poison=zero_poison)
    with native_vector(tmp_path,native_reference(text)) as native,font(tmp_path,text,function='compute') as machine:
        for i in range(count):
            args=[7]*count+[int(j==i) for j in range(count)]+[count]
            expected=tuple(encode([i],result));expected=expected[0] if result<=64 else expected
            assert machine.invoke(*args)==native(*args)==expected
        for evl in range(count+1):
            for values,mask in [([7]*count,[0]*count),([0]*count,[1]*count)]:
                args=values+mask+[evl]
                if zero_poison:
                    with pytest.raises(WasmTrap,match='poison_result'):machine.invoke(*args)
                else:
                    expected=tuple(encode([evl],result));expected=expected[0] if result<=64 else expected
                    assert machine.invoke(*args)==native(*args)==expected


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_poison_is_limited_to_enabled_lanes(binary,optimize,tmp_path):
    text=source().replace('<4 x i32> %values,i1 false',
                         '<4 x i32> <i32 7,i32 poison,i32 9,i32 poison>,i1 false')
    with font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for bits,evl in itertools.product(range(16),range(5)):
            args=[0]*4+[bits>>i&1 for i in range(4)]+[evl]
            if any(bits>>i&1 and i<evl for i in [1,3]):
                with pytest.raises(WasmTrap,match='poison_result'):machine.invoke(*args)
            else:assert machine.invoke(*args)==next((i for i in range(evl) if bits>>i&1),evl)


@pytest.mark.parametrize('control',['mask','length','long'])
@pytest.mark.parametrize('optimize',[False,True])
def test_search_controls_guard_diagnostics(control,optimize,tmp_path):
    text=source().replace('@compute(', '@inner(')
    mask='<4 x i1> <i1 false,i1 false,i1 poison,i1 false>'
    evl='i32 poison' if control=='length' else 'i32 5' if control=='long' else 'i32 %evl'
    text=((mask if control=='mask' else '<4 x i1> %mask')+','+evl+')').join(text.rsplit('<4 x i1> %mask,i32 %evl)',1))
    text+='''\ndefine i32 @compute(i1 %run,i32 %length){br i1 %run,label %search,label %done
search:%r=call i32 @inner(<4 x i32> zeroinitializer,<4 x i1> zeroinitializer,i32 %length)
br label %done
done:ret i32 7}'''
    diagnostic='undefined_behavior' if control=='long' else 'unsupported_poison_vp_control'
    with font(tmp_path,text,function='compute',optimize=optimize) as machine:
        for length in [0,1,2,3,4,5,0xffffffff]:
            assert machine.invoke(0,length)==7
            if control=='mask' and length<=2:assert machine.invoke(1,length)==7
            else:
                expected = 'undefined_behavior' if control=='mask' and length>4 else diagnostic
                with pytest.raises(WasmTrap,match=expected):machine.invoke(1,length)
            assert machine.invoke(0,length)==7


@pytest.mark.parametrize('optimize',[False,True])
def test_zero_poison_can_be_unused_or_frozen(optimize,tmp_path):
    text=source(zero_poison=True).replace('i32 %r}', 'i32 7}')
    with font(tmp_path,text,function='compute',optimize=optimize) as machine:
        assert machine.invoke(*([0]*8),0)==7
    text=source(zero_poison=True).replace('ret i32 %r}', '%f=freeze i32 %r\n%same=icmp eq i32 %f,%f\n%r2=zext i1 %same to i32\nret i32 %r2}')
    with font(tmp_path,text,function='compute',optimize=optimize) as machine:
        assert machine.invoke(*([0]*8),0)==1


@pytest.mark.parametrize('result,count',[(1,2),(2,4),(4,16)])
@pytest.mark.parametrize('optimize',[False,True])
def test_search_requires_full_lane_count_in_result(result,count,optimize):
    with pytest.raises(LLVMError,match='represent the source lane count'):
        compile_ir(source(count=count,result=result),function='compute',optimize=optimize)


@pytest.mark.parametrize('optimize',[False,True])
def test_search_lane_limit_and_immediate_contracts(optimize):
    with pytest.raises(ResourceLimit,match='16 lanes'):
        compile_ir(source(count=17),function='compute',optimize=optimize)
    text=source().replace('i1 immarg','i1').replace('i1 false','i1 poison')
    with pytest.raises(LLVMError,match='constant i1 zero-poison flag|immarg'):
        compile_ir(text,function='compute',optimize=optimize)
    text=source().replace('<4 x i1>','<3 x i1>')
    with pytest.raises(LLVMError):compile_ir(text,function='compute',optimize=optimize)
    with pytest.raises(ResourceLimit,match='max_gates'):
        compile_ir(source(),function='compute',limits=Limits(max_gates=16),optimize=optimize)


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_call_contracts_apply_to_disabled_searches(binary,optimize,tmp_path):
    text=source().replace('i1 false,','i1 range(i1 1,0) false,')
    data=bitcode(text) if binary else text
    if llvm.llvm_version_info>=(21,):
        with pytest.raises(LLVMError,match='immarg value 0 out of range'):
            compile_ir(data,function='compute',optimize=optimize)
    else:
        with font(tmp_path,data,function='compute',optimize=optimize) as machine:
            with pytest.raises(WasmTrap,match='poison_result'):machine.invoke(*([0]*8),0)
    text=source().replace('<4 x i32> %values,i1 false','<4 x i32> noundef poison,i1 false')
    with font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        with pytest.raises(WasmTrap,match='undefined_behavior'):machine.invoke(*([0]*8),0)


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_disabled_data_cannot_lend_pointer_authority(binary,optimize,tmp_path):
    text='''declare i64 @llvm.vp.cttz.elts.i64.v2i64(<2 x i64>,i1 immarg,<2 x i1>,i32)
define i32 @compute(i64 %raw,i32 %x){
%a=alloca i32,align 4
store i32 %x,ptr %a
%address=ptrtoint ptr %a to i64
%values=insertelement <2 x i64> zeroinitializer,i64 %address,i32 0
%zero=call i64 @llvm.vp.cttz.elts.i64.v2i64(<2 x i64> %values,i1 false,<2 x i1> zeroinitializer,i32 0)
%bits=add i64 %raw,%zero
%p=inttoptr i64 %bits to ptr
%r=load i32,ptr %p
ret i32 %r}'''
    with font(tmp_path,bitcode(text) if binary else text,function='compute',pointer_model='virtual',optimize=optimize) as machine:
        for raw in [0,1<<32,2<<32]:
            with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(raw,42)


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_independent_clang_scalar_searches(level,binary,optimize,tmp_path):
    clang=shutil.which('clang')
    if not clang:pytest.skip('Clang unavailable')
    path=tmp_path/('reference.bc' if binary else 'reference.ll')
    base=[clang,'-std=c11',f'-O{level}',str(HERE/'examples/vp-search-reference.c')]
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'reference.so'
    subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library));rng=random.Random(976)
    for entry,reference,count,width in [('vp_search_first','reference_vp_search',4,32),('vp_search_wide','reference_vp_search_wide',3,65)]:
        ref=getattr(native,reference);ref.argtypes=[ctypes.c_uint32]*6 if width==32 else [ctypes.c_uint64]*6+[ctypes.c_uint32]*2
        ref.restype=ctypes.c_uint32
        text=(HERE/'examples/vp-search.ll').read_text()
        with font(tmp_path,bitcode(text) if binary else text,function=entry,optimize=optimize) as predicated,font(tmp_path,path,function=reference,optimize=optimize,limits=Limits(max_steps=32,max_memory_bytes=128)) as scalar:
            for length,mask in itertools.product(range(count+1),range(1<<count)):
                for _ in range(2):
                    values=[rng.getrandbits(width) if rng.randrange(2) else 0 for _ in range(count)]
                    args=encode(values,width)+[mask,length]
                    expected=next((i for i in range(length) if mask>>i&1 and values[i]),length)
                    assert scalar.invoke(*args)==ref(*args)==expected
                    assert predicated.invoke(*args)==(expected if width==32 else (expected,0))


VP_SEARCH_DEMOS=[d for d in DEMOS if d[1] in ('vp-search.ll','clang-vp-search-reference.ll')]
@pytest.mark.parametrize('name,path,function,args,expected',VP_SEARCH_DEMOS)
def test_vp_search_bitcode_reproduces_bundled_fonts(name,path,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/path.replace('.ll','.bc'),function=function,**demo_options(path)) as machine:
        assert machine.invoke(*args)==expected
        assert (tmp_path/'test.ttf').read_bytes()==(HERE/'fonts'/(name+'.ttf')).read_bytes()
        assert (tmp_path/'test.json').read_bytes()==(HERE/'fonts'/(name+'.json')).read_bytes()
