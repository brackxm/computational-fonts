# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""VP memory against native LLVM, including inactive addresses and pointer payloads."""
import ctypes
import itertools
import json
import os
import random
import shutil
import subprocess

import pytest

from test_llvm import HERE, font, evaluate
from test_bits_hints import bitcode
from test_vectors import native_vector
from test_masked_memory import encode
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap
from fontcircuit.gsub.circuit import ResourceLimit


def memory_source(op,width=8,*,alignment='align 1',decl=''):
    indexed = op in ('gather','scatter');load = op in ('load','gather')
    typ = f'<4 x i{width}>';pointer = '<4 x ptr>' if indexed else 'ptr'
    name = f'llvm.vp.{op}.v4i{width}.'+('v4p0' if indexed else 'p0')
    array = f'[4 x i{width}]';mask = (1<<width)-1
    initial = '['+','.join(f'i{width} {i&mask}' for i in range(4))+']'
    signature = f'{pointer} {decl},<4 x i1>,i32' if load else f'{typ},{pointer} {decl},<4 x i1>,i32'
    result = typ if load else array
    source = f'@data=global {array} {initial},align 16\n'
    source += f'declare {typ if load else "void"} @{name}({signature})\n'
    source += f'define {result} @compute({typ} %values,<4 x i1> %mask,i32 %evl,'+('<4 x i32> %indices' if indexed else 'i32 %offset')+') {\n'
    source += f'store {array} {initial},ptr @data,align 1\n'
    index = '<4 x i32> %indices' if indexed else 'i32 %offset'
    source += f'%p=getelementptr i{width},ptr @data,{index}\n'
    arguments = f'{pointer} {alignment} %p,<4 x i1> %mask,i32 %evl'
    if load:
        source += f'%r=call {typ} @{name}({arguments})\n'
        source += '''%e0=insertelement <4 x i32> poison,i32 %evl,i32 0
 %es=shufflevector <4 x i32> %e0,<4 x i32> poison,<4 x i32> zeroinitializer
 %in=icmp ult <4 x i32> <i32 0,i32 1,i32 2,i32 3>,%es
 %on=and <4 x i1> %in,%mask
'''
        source += f'%result=select <4 x i1> %on,{typ} %r,{typ} zeroinitializer\n'
    else:
        source += f'call void @{name}({typ} %values,{arguments})\n%result=load {array},ptr @data,align 1\n'
    return source+f'ret {result} %result\n}}'


@pytest.mark.parametrize('family',['contiguous','indexed','strided'])
@pytest.mark.parametrize('element,suffix,width',[('bfloat','bf16',16),('fp128','f128',128)])
def test_vp_float_memory_preserves_bits_and_respects_evl(family,element,suffix,width,tmp_path):
    lane_bytes = width//8
    if family=='indexed':
        load = f'llvm.vp.gather.v2{suffix}.v2p0'
        store = f'llvm.vp.scatter.v2{suffix}.v2p0'
        parameter = '<2 x ptr>'
        addresses = f'''
          %second = getelementptr i{width}, ptr %bank, i64 1
          %first_pointer = insertelement <2 x ptr> poison, ptr %second, i32 0
          %address = insertelement <2 x ptr> %first_pointer, ptr %bank, i32 1'''
        pointer = '<2 x ptr> %address'
    elif family=='strided':
        load = f'llvm.experimental.vp.strided.load.v2{suffix}.p0.i64'
        store = f'llvm.experimental.vp.strided.store.v2{suffix}.p0.i64'
        parameter = 'ptr, i64'
        addresses = f'%second = getelementptr i{width}, ptr %bank, i64 1'
        pointer = f'ptr align {lane_bytes} %second, i64 -{lane_bytes}'
    else:
        load = f'llvm.vp.load.v2{suffix}.p0'
        store = f'llvm.vp.store.v2{suffix}.p0'
        parameter = 'ptr'
        addresses = ''
        pointer = f'ptr align {lane_bytes} %bank'
    sign = 1<<(width-1)
    vector,raw = f'<2 x {element}>',f'<2 x i{width}>'
    source = f'''
    declare {vector} @{load}({parameter}, <2 x i1>, i32)
    declare void @{store}({vector}, {parameter}, <2 x i1>, i32)
    define {raw} @compute({raw} %bits, <2 x i1> %mask, i32 %evl) {{
      %bank = alloca {raw}, align {lane_bytes}
      store {raw} <i{width} {sign}, i{width} {sign|1}>, ptr %bank, align {lane_bytes}
      {addresses}
      %data = bitcast {raw} %bits to {vector}
      call void @{store}({vector} %data, {pointer}, <2 x i1> %mask, i32 %evl)
      %loaded = call {vector} @{load}({pointer}, <2 x i1> <i1 true, i1 true>, i32 2)
      %result = bitcast {vector} %loaded to {raw}
      ret {raw} %result
    }}'''
    initial = (sign,sign|1) if family=='contiguous' else (sign|1,sign)
    left,right = (0x7f81,0xffc5) if width==16 else (0x7fff<<112|1,0xffff<<112|1<<111|5)
    payload = encode((left,right),width)
    with font(tmp_path,bitcode(source),optimize=True) as machine:
        assert machine.invoke(*payload,1,1,2)==tuple(payload)
        assert machine.invoke(*payload,1,1,1)==tuple(encode((left,initial[1]),width))
        assert machine.invoke(*payload,0,1,2)==tuple(encode((initial[0],right),width))
        assert machine.invoke(*payload,1,1,0)==tuple(encode(initial,width))


@pytest.mark.parametrize('op,width',[(op,w) for op in ('load','store') for w in (8,16,32,64,128)]+[(op,w) for op in ('gather','scatter') for w in (1,3,8,24,33,64,128)])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_vp_memory_native_masks_lengths_bounds_aliases(op,width,binary,optimize,tmp_path):
    source = memory_source(op,width);indexed = op in ('gather','scatter');load = op in ('load','gather')
    maximum = (1<<width)-1;values = [v&maximum for v in (7,11,13,17)];initial = [i&maximum for i in range(4)]
    locations = [(3,1,0,2),(1,1,1,1),(-1,0,3,4)] if indexed else [0,1,-1,4]
    with native_vector(tmp_path,source,optimize=True) as native, font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for location,evl,mask in itertools.product(locations,range(5),itertools.product(range(2),repeat=4)):
            indices = location if indexed else [location+i for i in range(4)]
            args = encode(values,width)+list(mask)+[evl]+([i&0xffffffff for i in location] if indexed else [location&0xffffffff])
            enabled = [i<evl and mask[i] for i in range(4)]
            if any(on and not 0<=index<4 for on,index in zip(enabled,indices)):
                with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(*args)
                continue  # Never execute undefined native memory accesses.
            if load: expected = [initial[index] if on else 0 for on,index in zip(enabled,indices)]
            else:
                expected = initial.copy()
                for i,index in enumerate(indices):
                    if enabled[i]: expected[index] = values[i]
            assert machine.invoke(*args)==native(*args)==tuple(encode(expected,width)),(op,location,evl,mask)


@pytest.mark.parametrize('op',['load','store','gather','scatter'])
@pytest.mark.parametrize('optimize',[False,True])
def test_vp_memory_alignment_promises(op,optimize,tmp_path):
    source = memory_source(op,32,alignment='align 8')
    indexed = op in ('gather','scatter')
    # A base promise is checked if any contiguous lane executes; indexed
    # promises apply only to the individual enabled pointer lanes.
    address = [0,1,2,3] if indexed else [0]
    with native_vector(tmp_path,source,optimize=True) as native, font(tmp_path,source,function='compute',optimize=optimize) as machine:
        args = [7,11,13,17,1,0,1,0,4,*address]
        assert machine.invoke(*args)==native(*args)
        bad = [7,11,13,17,0,1,0,0,4,*address] if indexed else [7,11,13,17,1,0,0,0,1,1]
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(*bad)
        assert machine.invoke(7,11,13,17,1,1,1,1,0,*([1,1,1,1] if indexed else [1]))==native(7,11,13,17,1,1,1,1,0,*([1,1,1,1] if indexed else [1]))


@pytest.mark.parametrize('op',['load','store','gather','scatter'])
@pytest.mark.parametrize('address',['null','poison'])
@pytest.mark.parametrize('optimize',[False,True])
def test_inactive_vp_addresses_do_not_access_memory(op,address,optimize,tmp_path):
    source = memory_source(op,8);indexed = op in ('gather','scatter')
    start = source.index('%r=call' if op in ('load','gather') else 'call void')
    literal = '<'+','.join(f'ptr {address}' for _ in range(4))+'>' if indexed else address
    source = source[:start]+source[start:].replace(' %p,',' '+literal+',')
    with font(tmp_path,source,function='compute',optimize=optimize) as machine:
        args = [7,11,13,17,0,0,0,0,4]+([0,1,2,3] if indexed else [0])
        assert machine.invoke(*args)==((0,0,0,0) if op in ('load','gather') else (0,1,2,3))
        args[4] = 1
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(*args)
        args[8] = 0
        assert machine.invoke(*args)==((0,0,0,0) if op in ('load','gather') else (0,1,2,3))


@pytest.mark.parametrize('op',['load','store','gather','scatter'])
@pytest.mark.parametrize('optimize',[False,True])
def test_vp_memory_control_bounds_and_poison(op,optimize):
    source = memory_source(op)
    program = compile_ir(source,optimize=optimize)
    args = [0]*len(program.parameter_types)
    args[8] = 5
    assert 'trap.undefined_behavior' in evaluate(program,args)[1]
    args[8] = 0
    start = source.index('%r=call' if op in ('load','gather') else 'call void')
    poisoned = source[:start]+source[start:].replace('i32 %evl)','i32 poison)')
    assert 'trap.unsupported_poison_vp_control' in evaluate(compile_ir(poisoned,optimize=optimize),args)[1]
    poisoned = source[:start]+source[start:].replace('<4 x i1> %mask','<4 x i1> <i1 false,i1 false,i1 false,i1 poison>')
    program = compile_ir(poisoned,optimize=optimize)
    for evl in range(5):
        args[8] = evl
        assert ('trap.unsupported_poison_vp_control' in evaluate(program,args)[1])==(evl==4)


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('width',[1,3,24,33,65])
@pytest.mark.parametrize('optimize',[False,True])
def test_contiguous_vp_unsupported_layouts_reject(op,width,optimize):
    with pytest.raises(LLVMError,match='contiguous VP memory'): compile_ir(memory_source(op,width),optimize=optimize)


@pytest.mark.parametrize('op',['load','store','gather','scatter'])
def test_vp_memory_resource_limits(op):
    # Use a declaration/entry with no vector literals that would fail verification.
    load = op in ('load','gather');ptr = '<17 x ptr>' if op in ('gather','scatter') else 'ptr'
    suffix = 'v17p0' if op in ('gather','scatter') else 'p0';typ = '<17 x i8>'
    signature = f'{ptr},<17 x i1>,i32' if load else f'{typ},{ptr},<17 x i1>,i32'
    arguments = f'{ptr} zeroinitializer,<17 x i1> zeroinitializer,i32 0'
    if not load: arguments = typ+' zeroinitializer,'+arguments
    source = f'declare {typ if load else "void"} @llvm.vp.{op}.v17i8.{suffix}({signature})\n'
    source += f'define void @compute() {{ '+('%r=' if load else '')+f'call {typ if load else "void"} @llvm.vp.{op}.v17i8.{suffix}({arguments})\nret void }}'
    with pytest.raises(ResourceLimit,match='16 lanes'): compile_ir(source)


@pytest.mark.parametrize('op',['load','store','gather','scatter'])
def test_vp_memory_default_abi_alignment(op,tmp_path):
    source = memory_source(op,32,alignment='')
    indexed = op in ('gather','scatter')
    with native_vector(tmp_path,source,optimize=True) as native, font(tmp_path,source,function='compute') as machine:
        good = [7,11,13,17,1,1,1,1,4,*([0,1,2,3] if indexed else [0])]
        assert machine.invoke(*good)==native(*good)
        if not indexed:
            # Only lane zero accesses an in-bounds i32; the unannotated vector
            # access still requires 16-byte base alignment, not four bytes.
            with pytest.raises(WasmTrap,match='invalid_memory'):
                machine.invoke(7,11,13,17,1,0,0,0,1,1)
    if indexed:
        source = source.replace('%p=getelementptr i32,','%p=getelementptr i8,')
        with font(tmp_path,source,function='compute') as machine:
            with pytest.raises(WasmTrap,match='invalid_memory'):
                machine.invoke(7,11,13,17,0,1,0,0,2,0,1,2,3)


def test_vp_memory_noundef_is_a_call_promise_even_when_empty(tmp_path):
    source = memory_source('load',8,alignment='noundef')
    start = source.index('%r=call')
    source = source[:start]+source[start:].replace(' %p,',' poison,')
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='undefined_behavior'):
            machine.invoke(7,11,13,17,0,0,0,0,0,0)


@pytest.mark.parametrize('op',['store','scatter'])
def test_vp_writes_to_immutable_globals_are_predicated(op,tmp_path):
    source = memory_source(op).replace('@data=global','@data=constant')
    source = source.replace('store [4 x i8] [i8 0,i8 1,i8 2,i8 3],ptr @data,align 1\n','')
    with font(tmp_path,source,function='compute') as machine:
        address = [0,1,2,3] if op=='scatter' else [0]
        assert machine.invoke(7,11,13,17,1,1,1,1,0,*address)==(0,1,2,3)
        with pytest.raises(WasmTrap,match='readonly_memory'): machine.invoke(7,11,13,17,1,0,0,0,1,*address)


@pytest.mark.parametrize('op',['load','store','gather','scatter'])
@pytest.mark.parametrize('attribute',['byval(i8)','sret(i8)','nest'])
def test_vp_memory_unsupported_abi_attributes_reject(op,attribute):
    with pytest.raises(LLVMError,match='unsupported|verification'):
        compile_ir(memory_source(op,alignment=attribute))


@pytest.mark.parametrize('op',['load','store','gather','scatter'])
@pytest.mark.parametrize('optimize',[False,True])
def test_vp_memory_payload_poison_is_lane_local(op,optimize,tmp_path):
    source = memory_source(op)
    load = op in ('load','gather');indexed = op in ('gather','scatter')
    if load: source = source.replace('i8 1,','i8 poison,')
    else:
        start = source.index('call void')
        source = source[:start]+source[start:].replace('<4 x i8> %values','<4 x i8> <i8 7,i8 poison,i8 13,i8 17>')
    with native_vector(tmp_path,source,optimize=True) as native, font(tmp_path,source,function='compute',optimize=optimize) as machine:
        args = [7,11,13,17,1,0,0,0,4,*([0,1,2,3] if indexed else [0])]
        assert machine.invoke(*args)==native(*args)==((0,0,0,0) if load else (7,1,2,3))
        args[5] = 1
        with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(*args)


@pytest.mark.parametrize('binary,optimize',[(False,False),(False,True),(True,False),(True,True)])
def test_vp_pointer_memory_and_overlapping_callback_scatter_native(binary,optimize,tmp_path):
    source = '''@table=constant [4 x ptr] [ptr @f0,ptr @f1,ptr @f2,ptr @f3],align 8
define i32 @f0(i32 %x) { %r=add i32 %x,3
ret i32 %r }
define i32 @f1(i32 %x) { %r=mul i32 %x,5
ret i32 %r }
define i32 @f2(i32 %x) { %r=xor i32 %x,7
ret i32 %r }
define i32 @f3(i32 %x) { %r=sub i32 %x,2
ret i32 %r }
declare <4 x ptr> @llvm.vp.load.v4p0.p0(ptr,<4 x i1>,i32)
declare void @llvm.vp.store.v4p0.p0(<4 x ptr>,ptr,<4 x i1>,i32)
declare <4 x ptr> @llvm.vp.gather.v4p0.v4p0(<4 x ptr>,<4 x i1>,i32)
declare void @llvm.vp.scatter.v4p0.v4p0(<4 x ptr>,<4 x ptr>,<4 x i1>,i32)
define i32 @compute(<4 x i32> %indices,<4 x i1> %mask,i32 %evl,i32 %slot,i32 %x) {
 %copy=alloca [4 x ptr],align 8
 %all=call <4 x ptr> @llvm.vp.load.v4p0.p0(ptr align 8 @table,<4 x i1> <i1 true,i1 true,i1 true,i1 true>,i32 4)
 call void @llvm.vp.store.v4p0.p0(<4 x ptr> %all,ptr align 8 %copy,<4 x i1> <i1 true,i1 true,i1 true,i1 true>,i32 4)
 %bounded=and <4 x i32> %indices,<i32 3,i32 3,i32 3,i32 3>
 %cells=getelementptr ptr,ptr %copy,<4 x i32> %bounded
 call void @llvm.vp.scatter.v4p0.v4p0(<4 x ptr> %all,<4 x ptr> align 8 %cells,<4 x i1> %mask,i32 %evl)
 %picked=call <4 x ptr> @llvm.vp.gather.v4p0.v4p0(<4 x ptr> align 8 %cells,<4 x i1> <i1 true,i1 true,i1 true,i1 true>,i32 4)
 %index=and i32 %slot,3
 %callee=extractelement <4 x ptr> %picked,i32 %index
 %result=call i32 %callee(i32 %x)
 ret i32 %result
}'''
    callbacks = [lambda x:x+3,lambda x:x*5,lambda x:x^7,lambda x:x-2]
    with native_vector(tmp_path,source,optimize=True) as native, font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for indices,evl,mask in itertools.product([(3,1,0,2),(1,1,1,1),(0xffffffff,0,3,4)],range(5),itertools.product(range(2),repeat=4)):
            table = list(range(4));bounded = [i&3 for i in indices]
            for i in range(4):
                if mask[i] and i<evl: table[bounded[i]] = i
            for slot in range(4):
                args = [*indices,*mask,evl,slot,0xffffffff]
                expected = callbacks[table[bounded[slot]]](0xffffffff)&0xffffffff
                assert machine.invoke(*args)==native(*args)==expected


@pytest.mark.parametrize('language',['clang','rust'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_vp_memory_programs_and_frontends_native(language,binary,optimize,tmp_path):
    rust = language=='rust';compiler = (os.environ.get('RUSTC') or shutil.which('rustc')) if rust else shutil.which('clang')
    if not compiler: pytest.skip(language+' unavailable')
    base = ([compiler,'--edition=2021','-C','opt-level=2','-C','panic=abort',str(HERE/'examples/vp-memory.rs')] if rust
            else [compiler,'-O2',str(HERE/'examples/vp-memory.c')])
    library_path = tmp_path/'memory.dylib';ir = tmp_path/('memory.bc' if binary else 'memory.ll')
    subprocess.run(base+(['--crate-type=cdylib','--cfg','native_reference'] if rust else ['-shared','-fPIC'])+['-o',str(library_path)],check=True,capture_output=True)
    subprocess.run(base+(['--crate-type=lib','--emit='+('llvm-bc' if binary else 'llvm-ir')] if rust else ['-emit-llvm','-c' if binary else '-S'])+['-o',str(ir)],check=True,capture_output=True)
    library = ctypes.CDLL(str(library_path));rng = random.Random(87)
    for name,count in [('tail_sum',3),('scatter_word',4),('gathered_call',5)]:
        function = ('rust_' if rust else '')+name
        native = getattr(library,function);native.argtypes = [ctypes.c_uint32]*count;native.restype = ctypes.c_uint32
        cases = [[rng.getrandbits(32) for _ in range(count)] for _ in range(24)]
        for mask,n in itertools.product((0,1,5,15),range(5)):
            cases += [[0x04030201,mask,n] if count==3 else [0x04030201,0x01010101,mask,n] if count==4 else [10,0x00010203,mask,n,slot] for slot in (range(4) if count==5 else range(1))]
        for source,entry in [(ir,function),(HERE/'examples'/('vp-memory.bc' if binary else 'vp-memory.ll'),'vp_'+name)]:
            with font(tmp_path,source,function=entry,optimize=optimize,limits=Limits(max_steps=32)) as machine:
                for args in cases: assert machine.invoke(*args)==native(*args),(language,name,args)


@pytest.mark.parametrize('language',['vp-memory','clang-vp-memory','rust-vp-memory'])
@pytest.mark.parametrize('name,demo,args,expected',[
    ('tail_sum','tail',(0x04030201,5,3),4),
    ('scatter_word','scatter',(0x04030201,0x01010101,15,4),1024),
    ('gathered_call','call',(10,0x00010203,15,4,1),13),
])
def test_bundled_vp_memory_bitcodes(language,name,demo,args,expected,tmp_path):
    function = ('vp_' if language=='vp-memory' else 'rust_' if language=='rust-vp-memory' else '')+name
    prefix = 'vp_mem' if language=='vp-memory' else language.replace('-memory','_mem').replace('-','_')
    with font(tmp_path,HERE/'examples'/(language+'.bc'),function=function,limits=Limits(max_steps=32)) as machine:
        assert machine.invoke(*args)==expected
        bundled = HERE/'fonts'/(prefix+'_'+demo+'.ttf')
        producer = json.loads(bundled.with_suffix('.json').read_text())['llvm_version']
        if machine.manifest['llvm_version']==producer:
            assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()
