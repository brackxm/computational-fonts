# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Strided VP memory against branch-based native scalar memory operations."""
import ctypes
import itertools
import json
import os
import random
import re
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font, evaluate
from test_bits_hints import bitcode
from test_vectors import native_vector
from test_masked_memory import encode
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap
from fontcircuit.gsub.circuit import ResourceLimit


def scalar_reference(source):
    """LLVM 20 ARM cannot select VP strided memory; use ordinary scalar IR.

    Each lane branches before its load/store, with byte GEPs and increasing
    store order. This oracle has no dependency on the font compiler lowering.
    """
    helpers = []
    pattern = r'declare (?:void|<[^>]+>) @(llvm\.experimental\.vp\.strided\.(load|store)\.v(\d+)(i\d+|p0)(?:\.p0)?\.i(\d+))\([^\n]*\)'
    def replace(match):
        name,op,count,element,width = match.groups();count=int(count);width=int(width)
        element = 'ptr' if element=='p0' else element
        typ=f'<{count} x {element}>';mask=f'<{count} x i1>';stride=f'i{width}'
        helper='__reference_'+name.replace('.','_')
        signature = (f'ptr %p,{stride} %stride,{mask} %mask,i32 %evl' if op=='load' else
                     f'{typ} %values,ptr %p,{stride} %stride,{mask} %mask,i32 %evl')
        lines=[f'define {typ if op=="load" else "void"} @{helper}({signature}) {{','entry:']
        step='%stride'
        if width!=64:
            lines.append(f'%step={"sext" if width<64 else "trunc"} {stride} %stride to i64');step='%step'
        lines.append('br label %lane0')
        for i in range(count):
            lines.append(f'lane{i}:')
            if op=='load' and i: lines.append(f'%v{i}=phi {typ} [%v{i-1},%lane{i-1}],[%out{i-1},%access{i-1}]')
            lines += [f'%m{i}=extractelement {mask} %mask,i32 {i}',f'%within{i}=icmp ult i32 {i},%evl',
                      f'%on{i}=and i1 %m{i},%within{i}',f'br i1 %on{i},label %access{i},label %'+(f'lane{i+1}' if i+1<count else 'exit'),
                      f'access{i}:',f'%offset{i}=mul i64 {step},{i}',f'%p{i}=getelementptr i8,ptr %p,i64 %offset{i}']
            if op=='load':
                lines += [f'%x{i}=load {element},ptr %p{i},align 1',
                          f'%out{i}=insertelement {typ} '+('poison' if i==0 else f'%v{i}')+f',{element} %x{i},i32 {i}']
            else: lines += [f'%x{i}=extractelement {typ} %values,i32 {i}',f'store {element} %x{i},ptr %p{i},align 1']
            lines.append('br label %'+(f'lane{i+1}' if i+1<count else 'exit'))
        if op=='load':
            # Name the initial poison vector to keep the lane-zero edge simple.
            lines=[line.replace(f'[%v0,%lane0]','[poison,%lane0]') for line in lines]
            lines += ['exit:',f'%result=phi {typ} ['+(f'%v{count-1}' if count>1 else 'poison')+f',%lane{count-1}],[%out{count-1},%access{count-1}]',f'ret {typ} %result','}']
        else: lines += ['exit:','ret void','}']
        helpers.append('\n'.join(lines))
        return ''
    rewritten=re.sub(pattern,replace,source)
    for name in re.findall(r'@(llvm\.experimental\.vp\.strided\.[-a-zA-Z0-9.]+)\(',rewritten):
        rewritten=rewritten.replace('@'+name+'(','@__reference_'+name.replace('.','_')+'(')
    return rewritten+'\n'+'\n'.join(helpers)


def allocation_bytes(width):
    with llvm.parse_assembly(f'@g=global i{width} 0') as module,llvm.create_target_data('e-p:64:64-i64:64-n8:16:32:64') as layout:
        return layout.get_abi_size(module.get_global_variable('g').global_value_type)


def source(op,width=8,stride_width=64,alignment='align 1'):
    typ=f'<4 x i{width}>';array=f'[4 x i{width}]';step=f'i{stride_width}'
    initial='['+','.join(f'i{width} {i&((1<<width)-1)}' for i in range(4))+']'
    name=f'llvm.experimental.vp.strided.{op}.v4i{width}.p0.{step}'
    signature=f'ptr,{step},<4 x i1>,i32' if op=='load' else f'{typ},ptr,{step},<4 x i1>,i32'
    text=f'@data=global {array} {initial},align 16\ndeclare {typ if op=="load" else "void"} @{name}({signature})\n'
    text+=f'define {typ if op=="load" else array} @compute({typ} %values,<4 x i1> %mask,i32 %evl,i32 %offset,{step} %stride){{\n'
    # A full 64-byte bank of arbitrary-byte-addressed i128 stores exceeds the
    # default gate budget. Retain natural allocation boundaries in this wide
    # fixture; the separate i16 fixture exercises unaligned overlapping bytes.
    if width==128:
        text+=f'%wide.offset=and i32 %offset,-16\n%wide.stride=and {step} %stride,-16\n'
    text+=f'store {array} {initial},ptr @data,align 1\n%p=getelementptr i8,ptr @data,i32 %offset\n'
    if width==128: text=text.replace('i32 %offset\n','i32 %wide.offset\n')
    arguments=f'ptr {alignment} %p,{step} %stride,<4 x i1> %mask,i32 %evl'
    if width==128: arguments=arguments.replace(f'{step} %stride,',f'{step} %wide.stride,')
    if op=='load':
        text+=f'%r=call {typ} @{name}({arguments})\n'
        text+='''%n0=insertelement <4 x i32> poison,i32 %evl,i32 0
%ns=shufflevector <4 x i32> %n0,<4 x i32> poison,<4 x i32> zeroinitializer
%within=icmp ult <4 x i32> <i32 0,i32 1,i32 2,i32 3>,%ns
%on=and <4 x i1> %mask,%within
'''
        text+=f'%out=select <4 x i1> %on,{typ} %r,{typ} zeroinitializer\nret {typ} %out}}'
    else: text+=f'call void @{name}({typ} %values,{arguments})\n%out=load {array},ptr @data,align 1\nret {array} %out}}'
    return text


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('width',[1,3,8,24,33,64,128])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_strided_masks_lengths_bounds_and_overlap_native(op,width,binary,optimize,tmp_path):
    text=source(op,width);unit=allocation_bytes(width);maximum=(1<<width)-1
    values=[n&maximum for n in (7,11,13,17)];initial=[i&maximum for i in range(4)]
    with native_vector(tmp_path,scalar_reference(text)) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for (offset,stride),evl,mask in itertools.product([(0,1),(3,-1),(1,0),(0,2),(1,-1),(-1,1),(4,-1)],range(5),itertools.product(range(2),repeat=4)):
            indices=[offset+i*stride for i in range(4)];enabled=[mask[i] and i<evl for i in range(4)]
            args=encode(values,width)+list(mask)+[evl,(offset*unit)&0xffffffff,(stride*unit)&((1<<64)-1)]
            if any(on and not 0<=index<4 for on,index in zip(enabled,indices)):
                with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(*args)
                continue
            if op=='load': expected=[initial[index] if on else 0 for on,index in zip(enabled,indices)]
            else:
                expected=initial.copy()
                for index,value,on in zip(indices,values,enabled):
                    if on: expected[index]=value
            assert machine.invoke(*args)==native(*args)==tuple(encode(expected,width)),(op,width,offset,stride,mask,evl)


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('width',[1,3,8,32,64,128])
def test_signed_stride_widths_and_pointer_width_wrapping_native(op,width,tmp_path):
    text=source(op,stride_width=width)
    with native_vector(tmp_path,scalar_reference(text)) as native,font(tmp_path,text,function='compute') as machine:
        cases=[0,1,(1<<width)-1,1<<(width-1)]
        if width>64: cases += [(1<<64)+1,(1<<64)-1,1<<64]
        for value in cases:
            stride=(value-(1<<width) if value>>(width-1) else value)&((1<<64)-1)
            stride=stride-(1<<64) if stride>>63 else stride
            for offset,mask in itertools.product((0,3),itertools.product(range(2),repeat=4)):
                args=[7,11,13,17,*mask,4,offset,*encode([value],width)]
                if any(on and ((offset+i*stride)&((1<<64)-1))>=4 for i,on in enumerate(mask)):
                    with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(*args)
                else: assert machine.invoke(*args)==native(*args)


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('optimize',[False,True])
def test_strided_alignment_describes_base_not_stride(op,optimize,tmp_path):
    text=source(op,alignment='align 8')
    with native_vector(tmp_path,scalar_reference(text)) as native,font(tmp_path,text,function='compute',optimize=optimize) as machine:
        for mask in [(1,1,1,1),(0,1,0,1)]:
            args=[7,11,13,17,*mask,4,0,1]
            assert machine.invoke(*args)==native(*args)
            with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(*args[:-2],1,1)
        assert machine.invoke(7,11,13,17,1,1,1,1,0,1,1)==native(7,11,13,17,1,1,1,1,0,1,1)
    text=source(op,32,alignment='')
    with font(tmp_path,text,function='compute',optimize=optimize) as machine:
        assert machine.invoke(7,11,13,17,1,0,0,0,4,4,4)==((1,0,0,0) if op=='load' else (0,7,2,3))
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(7,11,13,17,1,0,0,0,4,1,4)


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('address',['null','poison'])
@pytest.mark.parametrize('optimize',[False,True])
def test_strided_empty_operations_ignore_addresses_and_stride(op,address,optimize,tmp_path):
    text=source(op).replace('ptr align 1 %p','ptr '+address).replace('i64 %stride,<4 x i1> %mask','i64 poison,<4 x i1> %mask')
    program=compile_ir(text,function='compute',optimize=optimize)
    for args in [[7,11,13,17,0,0,0,0,4,0,1],[7,11,13,17,1,1,1,1,0,0,1]]:
        assert evaluate(program,args)==(((0,0,0,0) if op=='load' else (0,1,2,3)),set())
    assert 'trap.unsupported_poison_vp_stride' in evaluate(program,[7,11,13,17,1,0,0,0,4,0,1])[1]


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('optimize',[False,True])
def test_strided_control_and_payload_poison(op,optimize,tmp_path):
    text=source(op);args=[7,11,13,17,1,0,0,0,4,0,1]
    program=compile_ir(text,function='compute',optimize=optimize)
    assert 'trap.undefined_behavior' in evaluate(program,args[:8]+[5,0,1])[1]
    poison=text.replace('<4 x i1> %mask,i32 %evl)', '<4 x i1> <i1 true,i1 poison,i1 false,i1 false>,i32 %evl)')
    program=compile_ir(poison,function='compute',optimize=optimize)
    assert not evaluate(program,args[:8]+[1,0,1])[1]
    assert 'trap.unsupported_poison_vp_control' in evaluate(program,args)[1]
    if op=='load': poison=text.replace('i8 1,','i8 poison,')
    else: poison=text.replace('(<4 x i8> %values,ptr','(<4 x i8> <i8 7,i8 poison,i8 13,i8 17>,ptr')
    with font(tmp_path,poison,function='compute',optimize=optimize) as machine:
        assert machine.invoke(*args)==((0,0,0,0) if op=='load' else (7,1,2,3))
        with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(*args[:5],1,*args[6:])


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('attribute',['byval(i8)','sret(i8)','inreg'])
def test_strided_unsupported_abi_attributes(op,attribute):
    text=source(op).replace('ptr align 1 %p','ptr '+attribute+' %p')
    with pytest.raises(LLVMError): compile_ir(text,function='compute')


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('optimize',[False,True])
def test_strided_noundef_stride_and_explicit_control_poison(op,optimize):
    text=source(op)
    args=[7,11,13,17,0,0,0,0,0,0,1]
    for old,new,flag in [
        ('i64 %stride,<4 x i1> %mask','i64 noundef poison,<4 x i1> %mask','trap.undefined_behavior'),
        ('<4 x i1> %mask,i32 %evl)','<4 x i1> %mask,i32 poison)','trap.unsupported_poison_vp_control'),
    ]:
        assert flag in evaluate(compile_ir(text.replace(old,new),function='compute',optimize=optimize),args)[1]


@pytest.mark.parametrize('optimize',[False,True])
def test_strided_readonly_stores_are_guarded(optimize):
    text=source('store').replace('@data=global','@data=constant')
    text=re.sub(r'^store \[4 x i8\][^\n]*\n','',text,flags=re.M)
    program=compile_ir(text,function='compute',optimize=optimize)
    assert evaluate(program,[7,11,13,17,0,0,0,0,4,0,1])==((0,1,2,3),set())
    assert 'trap.readonly_memory' in evaluate(program,[7,11,13,17,1,0,0,0,4,0,1])[1]


@pytest.mark.parametrize('op',['load','store'])
def test_strided_limits_and_unsupported_types(op):
    typ='<17 x i8>';mask='<17 x i1>'
    name=f'llvm.experimental.vp.strided.{op}.v17i8.p0.i64'
    signature='ptr,i64,'+mask+',i32'
    arguments='ptr null,i64 1,'+mask+' zeroinitializer,i32 0'
    if op=='store': signature=typ+','+signature;arguments=typ+' zeroinitializer,'+arguments
    text=f'declare {typ if op=="load" else "void"} @{name}({signature})\ndefine void @compute() {{'
    text+=('%v=' if op=='load' else '')+f'call {typ if op=="load" else "void"} @{name}({arguments})\nret void}}'
    with pytest.raises(ResourceLimit): compile_ir(text,function='compute')
    with pytest.raises(ResourceLimit): compile_ir(source(op),function='compute',limits=Limits(max_memory_bytes=3))
    for width in (129,257):
        with pytest.raises(LLVMError,match='unsupported integer type'):
            compile_ir(source(op,width),function='compute',limits=Limits(max_memory_bytes=512))


@pytest.mark.parametrize('binary,optimize',[(False,False),(False,True),(True,False),(True,True)])
def test_strided_pointer_stores_loads_and_dispatch_native(binary,optimize,tmp_path):
    text='''@a=constant i32 7
@b=constant i32 11
@c=constant i32 13
@d=constant i32 17
@values=constant [4 x ptr] [ptr @a,ptr @b,ptr @c,ptr @d],align 8
declare <4 x ptr> @llvm.experimental.vp.strided.load.v4p0.p0.i64(ptr,i64,<4 x i1>,i32)
declare void @llvm.experimental.vp.strided.store.v4p0.p0.i64(<4 x ptr>,ptr,i64,<4 x i1>,i32)
define {i32,i32,i32,i32} @compute(i1 %reverse,i1 %broadcast){
%out=alloca [4 x ptr],align 8
store [4 x ptr] [ptr @a,ptr @a,ptr @a,ptr @a],ptr %out
%offset=select i1 %reverse,i64 3,i64 0
%stride=select i1 %reverse,i64 -8,i64 8
%base=getelementptr [4 x ptr],ptr @values,i64 0,i64 %offset
%v=call <4 x ptr> @llvm.experimental.vp.strided.load.v4p0.p0.i64(ptr align 8 %base,i64 %stride,<4 x i1> <i1 true,i1 true,i1 true,i1 true>,i32 4)
%step=select i1 %broadcast,i64 0,i64 8
call void @llvm.experimental.vp.strided.store.v4p0.p0.i64(<4 x ptr> %v,ptr align 8 %out,i64 %step,<4 x i1> <i1 true,i1 true,i1 true,i1 true>,i32 4)
'''
    result='poison'
    for i in range(4):
        text+=f'%p{i}=getelementptr [4 x ptr],ptr %out,i64 0,i64 {i}\n%v{i}=load ptr,ptr %p{i}\n%x{i}=load i32,ptr %v{i}\n'
        text+=f'%r{i}=insertvalue {{i32,i32,i32,i32}} {result},i32 %x{i},{i}\n';result=f'%r{i}'
    text+='ret {i32,i32,i32,i32} '+result+'}'
    with native_vector(tmp_path,scalar_reference(text)) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize,limits=Limits(max_memory_bytes=96)) as machine:
        for reverse,broadcast in itertools.product(range(2),repeat=2):
            expected=[17,13,11,7] if reverse else [7,11,13,17]
            if broadcast: expected=[expected[-1],7,7,7]
            assert machine.invoke(reverse,broadcast)==native(reverse,broadcast)==tuple(expected)


@pytest.mark.parametrize('optimize',[False,True])
def test_strided_partial_byte_overlap_native(optimize,tmp_path):
    text='''declare void @llvm.experimental.vp.strided.store.v4i16.p0.i64(<4 x i16>,ptr,i64,<4 x i1>,i32)
define i64 @compute(<4 x i16> %values,<4 x i1> %mask,i32 %evl,i64 %stride){
%p=alloca i64,align 8
store i64 0,ptr %p
call void @llvm.experimental.vp.strided.store.v4i16.p0.i64(<4 x i16> %values,ptr align 8 %p,i64 %stride,<4 x i1> %mask,i32 %evl)
%r=load i64,ptr %p
ret i64 %r}'''
    values=[0x1122,0x3344,0x5566,0x7788]
    with native_vector(tmp_path,scalar_reference(text)) as native,font(tmp_path,text,function='compute',optimize=optimize) as machine:
        for stride,evl,mask in itertools.product((0,1,2),range(5),itertools.product(range(2),repeat=4)):
            data=bytearray(8)
            for i,value in enumerate(values):
                if i<evl and mask[i]: data[i*stride:i*stride+2]=value.to_bytes(2,'little')
            args=values+list(mask)+[evl,stride]
            assert machine.invoke(*args)==native(*args)==int.from_bytes(data,'little')


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('width',[24,64,128])
def test_strided_high_bits_and_random_payloads_native(op,width,tmp_path):
    text=source(op,width);rng=random.Random(919);unit=allocation_bytes(width)
    initial=[(1<<width)-1,1<<(width-1),rng.getrandbits(width),rng.getrandbits(width)]
    old='['+','.join(f'i{width} {i}' for i in range(4))+']'
    new='['+','.join(f'i{width} {value}' for value in initial)+']'
    text=text.replace(old,new)
    with native_vector(tmp_path,scalar_reference(text)) as native,font(tmp_path,text,function='compute',optimize=True) as machine:
        for offset,stride in [(0,1),(3,-1),(2,0)]:
            for _ in range(12):
                values=[rng.getrandbits(width) for _ in range(4)]
                mask=[rng.randrange(2) for _ in range(4)];evl=rng.randrange(5)
                args=encode(values,width)+mask+[evl,offset*unit,(stride*unit)&((1<<64)-1)]
                assert machine.invoke(*args)==native(*args)


@pytest.mark.parametrize('language',['clang','rust'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(False,True),(True,False),(True,True)])
def test_strided_examples_and_frontends_native(language,binary,optimize,tmp_path):
    rust=language=='rust';compiler=(os.environ.get('RUSTC') or shutil.which('rustc')) if rust else shutil.which('clang')
    if not compiler: pytest.skip(language+' unavailable')
    base=([compiler,'--edition=2021','-C','opt-level=2','-C','panic=abort',str(HERE/'examples/vp-strided.rs')] if rust else
          [compiler,'-O2',str(HERE/'examples/vp-strided.c')])
    library_path=tmp_path/'strided.dylib';ir=tmp_path/('strided.bc' if binary else 'strided.ll')
    subprocess.run(base+(['--crate-type=cdylib','--cfg','native_reference'] if rust else ['-shared','-fPIC'])+['-o',str(library_path)],check=True,capture_output=True)
    subprocess.run(base+(['--crate-type=lib','--emit='+('llvm-bc' if binary else 'llvm-ir')] if rust else ['-emit-llvm','-c' if binary else '-S'])+['-o',str(ir)],check=True,capture_output=True)
    library=ctypes.CDLL(str(library_path));rng=random.Random(911)
    for name,widths in [('strided_sum',[64,32,32,32]),('strided_store',[32,32,32,32]),('strided_call',[32,32,32])]:
        function=('rust_' if rust else '')+name;native=getattr(library,function)
        native.argtypes=[ctypes.c_uint64 if w==64 else ctypes.c_uint32 for w in widths];native.restype=ctypes.c_uint32
        cases=[[rng.getrandbits(w) for w in widths] for _ in range(24)]
        if name=='strided_call': cases += [[10,reverse,slot] for reverse,slot in itertools.product(range(2),range(4))]
        else: cases += [[0x0807060504030201 if widths[0]==64 else 0x04030201,mode,mask,n] for mode,mask,n in itertools.product(range(3),range(16),range(5))]
        for path,entry in [(ir,function),(HERE/'examples'/('vp-strided.bc' if binary else 'vp-strided.ll'),'vp_'+name)]:
            with font(tmp_path,path,function=entry,optimize=optimize,limits=Limits(max_steps=32)) as machine:
                for args in cases: assert machine.invoke(*args)==native(*args),(language,name,args)


@pytest.mark.parametrize('language',['vp-strided','clang-vp-strided','rust-vp-strided'])
@pytest.mark.parametrize('name,args,expected',[
    ('strided_sum',(0x0807060504030201,1,5,3),12),
    ('strided_store',(0x04030201,2,15,4),1024),
    ('strided_call',(10,1,1),13),
])
def test_bundled_strided_bitcode_reproduces_text_fonts(language,name,args,expected,tmp_path):
    prefix='vp_' if language=='vp-strided' else 'rust_' if language=='rust-vp-strided' else ''
    demo=('vp_' if language=='vp-strided' else 'rust_' if language=='rust-vp-strided' else 'clang_')+name
    with font(tmp_path,HERE/'examples'/(language+'.bc'),function=prefix+name,limits=Limits(max_steps=32)) as machine:
        assert machine.invoke(*args)==expected
        bundled=HERE/'fonts'/(demo+'.ttf')
        producer=json.loads(bundled.with_suffix('.json').read_text())['llvm_version']
        if list(llvm.llvm_version_info)==producer:
            assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()
