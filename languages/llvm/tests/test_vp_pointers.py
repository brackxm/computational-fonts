# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Predicated pointer casts, comparisons and lane-local allocation authority."""
import itertools
import json

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font, evaluate
from test_bits_hints import bitcode
from test_masked_memory import encode
from test_vectors import native_vector
from llvmfont import compile_ir, LLVMError
from fontcircuit.runtime import WasmTrap
from fontcircuit.gsub.circuit import ResourceLimit
from build_examples import DEMOS, demo_options

VIRTUAL={'pointer_model':'virtual'}
MODES=[(False,False),(True,True)]
MASKS=list(itertools.product([0,1],repeat=2))


def sanitize(typ,value):
    return f'''%len0=insertelement <2 x i32> poison,i32 %evl,i32 0
%lengths=shufflevector <2 x i32> %len0,<2 x i32> poison,<2 x i32> zeroinitializer
%within=icmp ult <2 x i32> <i32 0,i32 1>,%lengths
%on=and <2 x i1> %mask,%within
%safe=select <2 x i1> %on,{typ} {value},{typ} zeroinitializer
'''


def roundtrip_source(width,route):
    vector=f'<2 x i{width}>'
    transfer='%copy=or '+vector+' %addresses,zeroinitializer'
    if route=='memory':
        transfer=f'''%slot=alloca {vector},align 16
store {vector} %addresses,ptr %slot,align 16
%copy=load {vector},ptr %slot,align 16'''
    if route=='bytes':
        transfer='''%bytes=bitcast <2 x i64> %addresses to <16 x i8>
%copy=bitcast <16 x i8> %bytes to <2 x i64>'''
    return f'''declare {vector} @llvm.vp.ptrtoint.v2i{width}.v2p0(<2 x ptr>,<2 x i1>,i32)
declare <2 x ptr> @llvm.vp.inttoptr.v2p0.v2i{width}({vector},<2 x i1>,i32)
declare <2 x i32> @llvm.vp.gather.v2i32.v2p0(<2 x ptr>,<2 x i1>,i32)
declare i32 @llvm.vp.reduce.add.v2i32(i32,<2 x i32>,<2 x i1>,i32)
define i32 @compute(i32 %x,i32 %y,<2 x i1> %mask,i32 %evl){{
%a=alloca i32,align 4
%b=alloca i32,align 4
store i32 %x,ptr %a
store i32 %y,ptr %b
%v0=insertelement <2 x ptr> poison,ptr %a,i32 0
%v=insertelement <2 x ptr> %v0,ptr %b,i32 1
%addresses=call {vector} @llvm.vp.ptrtoint.v2i{width}.v2p0(<2 x ptr> %v,<2 x i1> %mask,i32 %evl)
{transfer}
%pointers=call <2 x ptr> @llvm.vp.inttoptr.v2p0.v2i{width}({vector} %copy,<2 x i1> %mask,i32 %evl)
%values=call <2 x i32> @llvm.vp.gather.v2i32.v2p0(<2 x ptr> %pointers,<2 x i1> %mask,i32 %evl)
%r=call i32 @llvm.vp.reduce.add.v2i32(i32 0,<2 x i32> %values,<2 x i1> %mask,i32 %evl)
ret i32 %r}}'''


@pytest.mark.parametrize('width,route',[(64,'direct'),(64,'memory'),(64,'bytes'),(128,'direct'),(128,'memory')])
@pytest.mark.parametrize('binary,optimize',MODES)
def test_predicated_pointer_memory_roundtrips_native(width,route,binary,optimize,tmp_path):
    source=roundtrip_source(width,route)
    with native_vector(tmp_path,source,optimize=True) as native, font(tmp_path,bitcode(source) if binary else source,
            function='compute',optimize=optimize,**VIRTUAL) as machine:
        for (x,y),mask,evl in itertools.product([(0,19),(42,7),(0xffffffff,1)],MASKS,range(3)):
            args=[x,y,*mask,evl]
            expected=sum(v for i,v in enumerate([x,y]) if mask[i] and i<evl)&0xffffffff
            assert machine.invoke(*args)==native(*args)==expected


@pytest.mark.parametrize('width',[1,8,33,64,65,128])
@pytest.mark.parametrize('binary,optimize',MODES)
def test_vp_integer_pointer_width_rules_native(width,binary,optimize,tmp_path):
    source=f'''declare <2 x ptr> @llvm.vp.inttoptr.v2p0.v2i{width}(<2 x i{width}>,<2 x i1>,i32)
declare <2 x i128> @llvm.vp.ptrtoint.v2i128.v2p0(<2 x ptr>,<2 x i1>,i32)
define <2 x i128> @compute(<2 x i{width}> %values,<2 x i1> %mask,i32 %evl){{
%p=call <2 x ptr> @llvm.vp.inttoptr.v2p0.v2i{width}(<2 x i{width}> %values,<2 x i1> %mask,i32 %evl)
%r=call <2 x i128> @llvm.vp.ptrtoint.v2i128.v2p0(<2 x ptr> %p,<2 x i1> %mask,i32 %evl)
'''+sanitize('<2 x i128>','%r')+'ret <2 x i128> %safe}'
    with native_vector(tmp_path,source,optimize=True) as native, font(tmp_path,bitcode(source) if binary else source,
            function='compute',optimize=optimize,**VIRTUAL) as machine:
        for pair,mask,evl in itertools.product([(0,1),((1<<width)-1,1<<(width-1))],MASKS,range(3)):
            args=encode(pair,width)+list(mask)+[evl]
            expected=tuple(encode([value&((1<<64)-1) if mask[i] and i<evl else 0 for i,value in enumerate(pair)],128))
            assert machine.invoke(*args)==native(*args)==expected


@pytest.mark.parametrize('width',[1,8,33,64,65,128])
@pytest.mark.parametrize('binary,optimize',MODES)
def test_vp_ptrtoint_matches_plain_cast_at_each_width_native(width,binary,optimize,tmp_path):
    source=f'''declare <2 x i{width}> @llvm.vp.ptrtoint.v2i{width}.v2p0(<2 x ptr>,<2 x i1>,i32)
define i32 @compute(<2 x i1> %mask,i32 %evl){{
%a=alloca i32,align 4
%b=alloca i32,align 4
%v0=insertelement <2 x ptr> poison,ptr %a,i32 0
%v=insertelement <2 x ptr> %v0,ptr %b,i32 1
%bits=call <2 x i{width}> @llvm.vp.ptrtoint.v2i{width}.v2p0(<2 x ptr> %v,<2 x i1> %mask,i32 %evl)
%plain=ptrtoint <2 x ptr> %v to <2 x i{width}>
%r=icmp eq <2 x i{width}> %bits,%plain
'''+sanitize('<2 x i1>','%r')+'''%packed=bitcast <2 x i1> %safe to i2
%result=zext i2 %packed to i32
ret i32 %result}'''
    with native_vector(tmp_path,source,optimize=True) as native, font(tmp_path,bitcode(source) if binary else source,
            function='compute',optimize=optimize,**VIRTUAL) as machine:
        for mask,evl in itertools.product(MASKS,range(3)):
            expected=sum(bit<<i for i,bit in enumerate(mask) if i<evl)
            assert machine.invoke(*mask,evl)==native(*mask,evl)==expected


PREDICATES=['eq','ne','ult','ule','ugt','uge','slt','sle','sgt','sge']
@pytest.mark.parametrize('predicate,pointer_model',[(p,'virtual') for p in PREDICATES]+[('eq','opaque'),('ne','opaque')])
@pytest.mark.parametrize('binary,optimize',MODES)
def test_vp_pointer_comparisons_native(predicate,pointer_model,binary,optimize,tmp_path):
    source=(HERE/'examples/vp-pointer-casts.ll').read_text().replace('metadata !"ult"',f'metadata !"{predicate}"')
    with native_vector(tmp_path,source,function='pointer_ordered',optimize=True) as native, font(tmp_path,
            bitcode(source) if binary else source,function='pointer_ordered',optimize=optimize,pointer_model=pointer_model) as machine:
        for left,right,bits,evl in itertools.product([0,3,8],[0,3,8],range(4),range(3)):
            def comparison(a,b):
                return {'eq':a==b,'ne':a!=b,'lt':a<b,'le':a<=b,'gt':a>b,'ge':a>=b}[predicate if predicate in ('eq','ne') else predicate[1:]]
            expected=sum(int(comparison(a,b))<<i for i,(a,b) in enumerate([(left,right),(right,left)]) if bits>>i&1 and i<evl)
            assert machine.invoke(left,right,bits,evl)==native(left,right,bits,evl)==expected


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('binary,optimize',MODES)
def test_pointer_comparison_filters_callbacks_native(pointer_model,binary,optimize,tmp_path):
    source=(HERE/'examples/vp-pointer-equality.ll').read_text()
    with native_vector(tmp_path,source,function='pointer_callback',optimize=True) as native, font(tmp_path,
            bitcode(source) if binary else source,function='pointer_callback',optimize=optimize,pointer_model=pointer_model) as machine:
        for x,slot,bits,evl in itertools.product([0,10,0xffffffff],range(2),range(4),range(3)):
            expected=((x+3 if slot==0 else x-5)&0xffffffff) if bits>>slot&1 and slot<evl else 0
            assert machine.invoke(x,slot,bits,evl)==native(x,slot,bits,evl)==expected


@pytest.mark.parametrize('offset',[4,8,-1,1<<32])
def test_vp_integer_arithmetic_cannot_gain_other_lane_authority(offset,tmp_path):
    source=HERE/'examples/vp-pointer-casts.ll'
    with font(tmp_path,source,function='pointer_offset',**VIRTUAL) as machine:
        assert machine.invoke(42,0,3,2)==61
        assert machine.invoke(42,offset,2,2)==19
        for mask in [1,3]:
            with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(42,offset,mask,2)
        assert machine.invoke(42,0,1,2)==42


def test_vp_raw_integer_addresses_do_not_gain_authority(tmp_path):
    source='''declare <2 x ptr> @llvm.vp.inttoptr.v2p0.v2i64(<2 x i64>,<2 x i1>,i32)
define i32 @compute(i64 %bits){%a=alloca i32
store i32 19,ptr %a
%v=insertelement <2 x i64> poison,i64 %bits,i32 0
%p=call <2 x ptr> @llvm.vp.inttoptr.v2p0.v2i64(<2 x i64> %v,<2 x i1> <i1 true,i1 false>,i32 1)
%q=extractelement <2 x ptr> %p,i32 0
%r=load i32,ptr %q
ret i32 %r}'''
    with font(tmp_path,source,function='compute',**VIRTUAL) as machine:
        for bits in [0,1<<32]:
            with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(bits)


@pytest.mark.parametrize('binary',[False,True])
def test_masked_poison_pointer_lanes_are_not_observed_native(binary,tmp_path):
    source=(HERE/'examples/vp-pointer-casts.ll').read_text()
    with native_vector(tmp_path,source,function='pointer_poison_tail',optimize=True) as native, font(tmp_path,
            bitcode(source) if binary else source,function='pointer_poison_tail',**VIRTUAL) as machine:
        for x,bits,evl in itertools.product([0,42,0xffffffff],[0,1,3],[0,1,2]):
            if bits&2 and evl==2:
                with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(x,bits,evl)
            else:
                expected=x if bits&1 and evl else 0
                assert machine.invoke(x,bits,evl)==native(x,bits,evl)==expected


@pytest.mark.parametrize('cast',['ptrtoint','inttoptr'])
@pytest.mark.parametrize('enabled',[False,True])
@pytest.mark.parametrize('freeze',[False,True])
def test_disabled_results_and_enabled_input_poison_freeze_to_zero(cast,enabled,freeze,tmp_path):
    if cast=='ptrtoint':
        declaration='declare <2 x i64> @llvm.vp.ptrtoint.v2i64.v2p0(<2 x ptr>,<2 x i1>,i32)'
        call=f'%v=call <2 x i64> @llvm.vp.ptrtoint.v2i64.v2p0(<2 x ptr> poison,<2 x i1> <i1 {str(enabled).lower()},i1 false>,i32 1)'
        result='%r=extractelement <2 x i64> %v,i32 0'
    else:
        declaration='declare <2 x ptr> @llvm.vp.inttoptr.v2p0.v2i64(<2 x i64>,<2 x i1>,i32)'
        call=f'%v=call <2 x ptr> @llvm.vp.inttoptr.v2p0.v2i64(<2 x i64> poison,<2 x i1> <i1 {str(enabled).lower()},i1 false>,i32 1)'
        result='%p=extractelement <2 x ptr> %v,i32 0\n%r=ptrtoint ptr %p to i64'
    tail='%f=freeze i64 %r\nret i64 %f' if freeze else 'ret i64 %r'
    source=declaration+'\ndefine i64 @compute(){'+call+'\n'+result+'\n'+tail+'}'
    with font(tmp_path,source,function='compute',**VIRTUAL) as machine:
        if freeze: assert machine.invoke()==0
        else:
            with pytest.raises(WasmTrap,match='poison_result'): machine.invoke()


@pytest.mark.parametrize('operation',['ptrtoint','inttoptr','icmp'])
@pytest.mark.parametrize('control',['length','mask','long'])
def test_vp_pointer_controls_have_existing_guarded_diagnostics(operation,control):
    mask='<i1 true,i1 poison>' if control=='mask' else '<i1 true,i1 false>'
    evl='poison' if control=='length' else '3' if control=='long' else '2'
    calls={
        'ptrtoint':('declare <2 x i64> @llvm.vp.ptrtoint.v2i64.v2p0(<2 x ptr>,<2 x i1>,i32)',
                    f'%r=call <2 x i64> @llvm.vp.ptrtoint.v2i64.v2p0(<2 x ptr> zeroinitializer,<2 x i1> {mask},i32 {evl})'),
        'inttoptr':('declare <2 x ptr> @llvm.vp.inttoptr.v2p0.v2i64(<2 x i64>,<2 x i1>,i32)',
                    f'%r=call <2 x ptr> @llvm.vp.inttoptr.v2p0.v2i64(<2 x i64> zeroinitializer,<2 x i1> {mask},i32 {evl})'),
        'icmp':('declare <2 x i1> @llvm.vp.icmp.v2p0(<2 x ptr>,<2 x ptr>,metadata,<2 x i1>,i32)',
                 f'%r=call <2 x i1> @llvm.vp.icmp.v2p0(<2 x ptr> zeroinitializer,<2 x ptr> zeroinitializer,metadata !"eq",<2 x i1> {mask},i32 {evl})'),
    }
    declaration,call=calls[operation]
    program=compile_ir(declaration+'\ndefine i32 @compute(){'+call+'\nret i32 7}',function='compute',**VIRTUAL)
    expected='trap.undefined_behavior' if control=='long' else 'trap.unsupported_poison_vp_control'
    assert evaluate(program,[])[1]=={expected}


@pytest.mark.parametrize('operation',['ptrtoint','inttoptr','icmp'])
def test_poison_mask_tail_beyond_length_is_ignored(operation):
    source={
      'ptrtoint':'declare <2 x i64> @llvm.vp.ptrtoint.v2i64.v2p0(<2 x ptr>,<2 x i1>,i32)\ndefine i32 @compute(){%r=call <2 x i64> @llvm.vp.ptrtoint.v2i64.v2p0(<2 x ptr> zeroinitializer,<2 x i1> <i1 true,i1 poison>,i32 1)',
      'inttoptr':'declare <2 x ptr> @llvm.vp.inttoptr.v2p0.v2i64(<2 x i64>,<2 x i1>,i32)\ndefine i32 @compute(){%r=call <2 x ptr> @llvm.vp.inttoptr.v2p0.v2i64(<2 x i64> zeroinitializer,<2 x i1> <i1 true,i1 poison>,i32 1)',
      'icmp':'declare <2 x i1> @llvm.vp.icmp.v2p0(<2 x ptr>,<2 x ptr>,metadata,<2 x i1>,i32)\ndefine i32 @compute(){%r=call <2 x i1> @llvm.vp.icmp.v2p0(<2 x ptr> zeroinitializer,<2 x ptr> zeroinitializer,metadata !"eq",<2 x i1> <i1 true,i1 poison>,i32 1)',
    }[operation]+'\nret i32 7}'
    assert evaluate(compile_ir(source,function='compute',**VIRTUAL),[])==((7,),set())


@pytest.mark.parametrize('optimize',[False,True])
def test_virtual_mode_is_required_even_for_unused_pointer_casts_or_ordering(optimize):
    with pytest.raises(LLVMError,match='pointer-model virtual'):
        compile_ir(roundtrip_source(64,'direct'),function='compute',optimize=optimize)
    with pytest.raises(LLVMError,match='pointer-model virtual'):
        compile_ir((HERE/'examples/vp-pointer-casts.ll').read_text(),function='pointer_ordered',optimize=optimize)


@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('bad',['lanes','space','width','direction'])
def test_invalid_pointer_cast_overloads_rejected_before_optimization(bad,optimize):
    count=3 if bad=='lanes' else 2
    source_type=f'<{count} x ptr'+(' addrspace(1)' if bad=='space' else '')+'>'
    width=129 if bad=='width' else 64
    source_shape=f'v{count}p'+('1' if bad=='space' else '0')
    if bad=='direction': source_type='<2 x i64>';source_shape='v2i64'
    source=f'''declare <2 x i{width}> @llvm.vp.ptrtoint.v2i{width}.{source_shape}({source_type},<2 x i1>,i32)
define i32 @compute(){{%r=call <2 x i{width}> @llvm.vp.ptrtoint.v2i{width}.{source_shape}({source_type} zeroinitializer,<2 x i1> zeroinitializer,i32 0)
ret i32 7}}'''
    with pytest.raises(LLVMError): compile_ir(source,function='compute',optimize=optimize,**VIRTUAL)


@pytest.mark.parametrize('optimize',[False,True])
def test_pointer_vp_lane_limit_is_checked_before_optimization(optimize):
    source='''declare <17 x i64> @llvm.vp.ptrtoint.v17i64.v17p0(<17 x ptr>,<17 x i1>,i32)
define i32 @compute(){%r=call <17 x i64> @llvm.vp.ptrtoint.v17i64.v17p0(<17 x ptr> zeroinitializer,<17 x i1> zeroinitializer,i32 0)
ret i32 7}'''
    with pytest.raises(ResourceLimit,match='16 lanes'):
        compile_ir(source,function='compute',optimize=optimize,**VIRTUAL)


def test_stack_tokens_are_checked_only_in_enabled_comparisons(tmp_path):
    source='''declare ptr @llvm.stacksave.p0()
declare <2 x i1> @llvm.vp.icmp.v2p0(<2 x ptr>,<2 x ptr>,metadata,<2 x i1>,i32)
define i32 @compute(i1 %run){%s=call ptr @llvm.stacksave.p0()
%v=insertelement <2 x ptr> zeroinitializer,ptr %s,i32 0
%m=insertelement <2 x i1> zeroinitializer,i1 %run,i32 0
%r=call <2 x i1> @llvm.vp.icmp.v2p0(<2 x ptr> %v,<2 x ptr> %v,metadata !"eq",<2 x i1> %m,i32 1)
ret i32 7}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='stack_token_as_pointer'): machine.invoke(1)


VP_POINTER_DEMOS=[demo for demo in DEMOS if demo[1] in ('vp-pointer-casts.ll','vp-pointer-equality.ll')]
@pytest.mark.parametrize('name,source,function,args,expected',VP_POINTER_DEMOS)
def test_bundled_vp_pointer_bitcode_reproduces_fonts(name,source,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/source.replace('.ll','.bc'),function=function,**demo_options(source)) as machine:
        assert machine.invoke(*args)==expected
        bundled=HERE/'fonts'/(name+'.ttf')
        assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest=={**manifest,'llvm_version':list(llvm.llvm_version_info)}
