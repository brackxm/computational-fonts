# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Finite pointer vectors, masked indexed memory, and native references."""
import ctypes
import itertools
import os
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font
from test_bits_hints import bitcode
from test_vectors import native_vector
from test_masked_memory import encode
from llvmfont import build,compile_ir,LLVMError,Limits
from fontcircuit.runtime import NativeFont,WasmTrap


def indexed_source(op,width,alignment=1, *, attribute_alignment=False):
    typ=f'<4 x i{width}>'; name=f'llvm.masked.{op}.v4i{width}.v4p0'
    values=[x&((1<<width)-1) for x in [0,1,2,3]]
    data='['+','.join(f'i{width} {v}' for v in values)+']'
    source=f'@g=global [4 x i{width}] {data},align 16\n'
    pointer_signature='<4 x ptr>' if attribute_alignment else '<4 x ptr>,i32'
    pointer_argument=(f'<4 x ptr> align {alignment} %p' if attribute_alignment
                      else f'<4 x ptr> %p,i32 {alignment}')
    signature=f'{pointer_signature},<4 x i1>,{typ}' if op=='gather' else f'{typ},{pointer_signature},<4 x i1>'
    source+=f'declare {typ if op=="gather" else "void"} @{name}({signature})\n'
    source+=f'define {typ} @compute(<4 x i32> %indices,<4 x i1> %mask,{typ} %values){{\n'
    source+=f'store [4 x i{width}] {data},ptr @g,align 1\n'
    source+=f'%p=getelementptr i{width},ptr @g,<4 x i32> %indices\n'
    if op=='gather': source+=f'%r=call {typ} @{name}({pointer_argument},<4 x i1> %mask,{typ} %values)\n'
    else:
        source+=f'call void @{name}({typ} %values,{pointer_argument},<4 x i1> %mask)\n'
        source+=f'%array=load [4 x i{width}],ptr @g,align 1\n'
        previous='poison'
        for i in range(4):
            source+=f'%v{i}=extractvalue [4 x i{width}] %array,{i}\n%r{i}=insertelement {typ} {previous},i{width} %v{i},i32 {i}\n'
            previous=f'%r{i}'
        source+=f'%r=freeze {typ} {previous}\n'
    return source+f'ret {typ} %r}}'


@pytest.mark.parametrize('op',['gather','scatter'])
@pytest.mark.parametrize('width',[1,3,8,24,33,64,128])
@pytest.mark.parametrize('binary',[False,True])
def test_indexed_memory_masks_aliases_and_bounds_native(op,width,binary,tmp_path):
    source=indexed_source(op,width)
    mask_=(1<<width)-1; values=[v&mask_ for v in [mask_,1<<(width-1),5,7]]
    with native_vector(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute') as machine:
        for indices in [(3,1,0,2),(1,1,1,1),(-1,0,3,4)]:
            for mask in itertools.product(range(2),repeat=4):
                args=[i&0xffffffff for i in indices]+list(mask)+encode(values,width)
                if any(enabled and not 0<=i<4 for i,enabled in zip(indices,mask)):
                    with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(*args)
                    continue
                initial=[v&mask_ for v in [0,1,2,3]]
                if op=='gather': expected=[initial[i] if on else v for i,on,v in zip(indices,mask,values)]
                else:
                    expected=initial
                    for i,on,v in zip(indices,mask,values):
                        if on: expected[i]=v
                assert machine.invoke(*args)==native(*args)==tuple(encode(expected,width))


@pytest.mark.parametrize('op',['gather','scatter'])
def test_indexed_alignment_is_checked_per_enabled_address(op,tmp_path):
    source=indexed_source(op,32,alignment=8)
    with native_vector(tmp_path,source) as native,font(tmp_path,source,function='compute') as machine:
        args=[0,1,2,3,1,0,1,0,100,200,300,400]
        assert machine.invoke(*args)==native(*args)
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(0,1,2,3,0,1,0,0,100,200,300,400)


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_constant_vector_geps_and_different_allocations_native(binary,optimize,tmp_path):
    source='''@a=constant i32 7
@b=constant [3 x i32] [i32 11,i32 13,i32 17]
declare <4 x i32> @llvm.masked.gather.v4i32.v4p0(<4 x ptr>,i32,<4 x i1>,<4 x i32>)
define <4 x i32> @compute(<4 x i1> %mask){
 %p=getelementptr i32,<4 x ptr> <ptr @a,ptr @b,ptr @b,ptr @b>,<4 x i64> <i64 0,i64 2,i64 1,i64 0>
 %v=call <4 x i32> @llvm.masked.gather.v4i32.v4p0(<4 x ptr> %p,i32 1,<4 x i1> %mask,<4 x i32> zeroinitializer)
 ret <4 x i32> %v}'''
    with native_vector(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for mask in itertools.product(range(2),repeat=4): assert machine.invoke(*mask)==native(*mask)


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_global_constant_vector_gep_broadcast_native(binary,optimize,tmp_path):
    source='''@a=constant [2 x i32] [i32 7,i32 11]
@b=constant [2 x i32] [i32 13,i32 17]
@p=constant <2 x ptr> getelementptr (i32,<2 x ptr> <ptr @a,ptr @b>,i32 1)
declare <2 x i32> @llvm.masked.gather.v2i32.v2p0(<2 x ptr>,i32,<2 x i1>,<2 x i32>)
define <2 x i32> @compute(<2 x i1> %mask){
 %p=load <2 x ptr>,ptr @p,align 1
 %v=call <2 x i32> @llvm.masked.gather.v2i32.v2p0(<2 x ptr> %p,i32 1,<2 x i1> %mask,<2 x i32> zeroinitializer)
 ret <2 x i32> %v}'''
    # LLVM 20 ARM cannot emit a vector GEP relocation in a static initializer.
    # Equivalent scalar relocations keep the independent native memory oracle.
    reference=source.replace('@p=constant <2 x ptr> getelementptr (i32,<2 x ptr> <ptr @a,ptr @b>,i32 1)',
                             '@p=constant [2 x ptr] [ptr getelementptr (i32,ptr @a,i32 1),ptr getelementptr (i32,ptr @b,i32 1)]')
    with native_vector(tmp_path,reference) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for mask in itertools.product(range(2),repeat=2): assert machine.invoke(*mask)==native(*mask)


@pytest.mark.parametrize('op',['gather','scatter'])
def test_inactive_null_and_poison_address_lanes_are_not_accessed(op,tmp_path):
    source=indexed_source(op,8)
    source=source.replace('%p=getelementptr i8,ptr @g,<4 x i32> %indices',
                          '%p=select <4 x i1> <i1 true,i1 false,i1 false,i1 true>,<4 x ptr> <ptr @g,ptr null,ptr null,ptr @g>,<4 x ptr> <ptr null,ptr null,ptr poison,ptr null>')
    with native_vector(tmp_path,source.replace('ptr poison','ptr null')) as native,font(tmp_path,source,function='compute') as machine:
        args=[0,0,0,0,1,0,0,1,100,101,102,103]
        assert machine.invoke(*args)==native(*args)
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(0,0,0,0,0,1,0,0,100,101,102,103)


@pytest.mark.parametrize('op',['gather','scatter'])
def test_gather_scatter_honor_poison_mask_policy(op,tmp_path):
    source=indexed_source(op,8)
    source='\n'.join(line.replace('<4 x i1> %mask','<4 x i1> <i1 poison,i1 false,i1 false,i1 false>') if 'call ' in line else line for line in source.splitlines())
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='unsupported_poison_mask'): machine.invoke(0,1,2,3,0,0,0,0,100,101,102,103)


@pytest.mark.parametrize('binary',[False,True])
def test_pointer_vector_memory_scatter_and_gather_data_native(binary,tmp_path):
    source='''@a=global i32 7
@b=global i32 11
@table=global [4 x ptr] [ptr @a,ptr @a,ptr @a,ptr @a]
declare void @llvm.masked.scatter.v4p0.v4p0(<4 x ptr>,<4 x ptr>,i32,<4 x i1>)
declare <4 x i32> @llvm.masked.gather.v4i32.v4p0(<4 x ptr>,i32,<4 x i1>,<4 x i32>)
define <4 x i32> @compute(<4 x i32> %indices,<4 x i1> %mask){
 store [4 x ptr] [ptr @a,ptr @a,ptr @a,ptr @a],ptr @table
 %p=getelementptr ptr,ptr @table,<4 x i32> %indices
 call void @llvm.masked.scatter.v4p0.v4p0(<4 x ptr> <ptr @b,ptr @a,ptr null,ptr @b>,<4 x ptr> %p,i32 8,<4 x i1> %mask)
 %v=load <4 x ptr>,ptr @table,align 1
 %valid=icmp ne <4 x ptr> %v,zeroinitializer
 %r=call <4 x i32> @llvm.masked.gather.v4i32.v4p0(<4 x ptr> %v,i32 4,<4 x i1> %valid,<4 x i32> zeroinitializer)
 ret <4 x i32> %r}'''
    with native_vector(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute') as machine:
        for indices in [(0,0,0,0),(3,2,1,0)]:
            for mask in itertools.product(range(2),repeat=4):
                args=list(indices)+list(mask)
                assert machine.invoke(*args)==native(*args)


@pytest.mark.parametrize('op',['load','store','expandload','compressstore','gather'])
def test_masked_pointer_payload_roundtrips_native(op,tmp_path):
    load=op in ('load','expandload','gather'); packed=op in ('expandload','compressstore')
    name=f'llvm.masked.{op}.v4p0'+('' if packed else '.v4p0' if op=='gather' else '.p0')
    signature='<4 x ptr>,i32,<4 x i1>,<4 x ptr>' if op=='gather' else 'ptr,<4 x i1>,<4 x ptr>' if op=='expandload' else '<4 x ptr>,ptr,<4 x i1>' if op=='compressstore' else 'ptr,i32,<4 x i1>,<4 x ptr>' if load else '<4 x ptr>,ptr,i32,<4 x i1>'
    initial='<ptr @a,ptr @b,ptr null,ptr @a>'
    source=f'''@a=global i8 7
@b=global i8 11
@table=global <4 x ptr> {initial}
declare {'<4 x ptr>' if load else 'void'} @{name}({signature})
define <4 x i1> @compute(<4 x i1> %mask){{
 store <4 x ptr> {initial},ptr @table
'''
    if op=='gather':
        source+='%p=getelementptr ptr,ptr @table,<4 x i32> <i32 3,i32 0,i32 2,i32 1>\n'
        args='<4 x ptr> %p,i32 8,<4 x i1> %mask,<4 x ptr> zeroinitializer'
    elif load: args='ptr @table,'+('' if packed else 'i32 8,')+'<4 x i1> %mask,<4 x ptr> zeroinitializer'
    else: args='<4 x ptr> <ptr @b,ptr null,ptr @a,ptr @b>,ptr @table,'+('' if packed else 'i32 8,')+'<4 x i1> %mask'
    source+=(f'%v=call <4 x ptr> @{name}({args})' if load else f'call void @{name}({args})\n%v=load <4 x ptr>,ptr @table')
    source+='\n%r=icmp eq <4 x ptr> %v,<ptr @a,ptr @b,ptr null,ptr @a>\nret <4 x i1> %r}'
    with native_vector(tmp_path,source) as native,font(tmp_path,source,function='compute') as machine:
        for mask in itertools.product(range(2),repeat=4): assert machine.invoke(*mask)==native(*mask)


@pytest.mark.parametrize('binary',[False,True])
def test_pointer_shuffle_select_freeze_and_phi_native(binary,tmp_path):
    source='''@a=global i8 7
@b=global i8 11
define <4 x i1> @compute(i1 %take){
 %x=insertelement <4 x ptr> poison,ptr @a,i32 0
 %y=shufflevector <4 x ptr> %x,<4 x ptr> poison,<4 x i32> zeroinitializer
 %z=select <4 x i1> <i1 true,i1 false,i1 true,i1 false>,<4 x ptr> %y,<4 x ptr> <ptr @b,ptr @b,ptr @b,ptr @b>
 br i1 %take,label %yes,label %no
yes: br label %join
no: br label %join
join: %v=phi <4 x ptr> [%z,%yes],[zeroinitializer,%no]
 %r=icmp eq <4 x ptr> %v,<ptr @a,ptr @b,ptr @a,ptr @b>
 ret <4 x i1> %r}'''
    with native_vector(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute') as machine:
        for take in [0,1]: assert machine.invoke(take)==native(take)
    source='''define <4 x i1> @compute(){%v=freeze <4 x ptr> <ptr null,ptr poison,ptr null,ptr poison>
%r=icmp eq <4 x ptr> %v,zeroinitializer
ret <4 x i1> %r}'''
    with font(tmp_path,source,function='compute') as machine: assert machine.invoke()==(1,1,1,1)


@pytest.mark.parametrize('width',[65,128])
def test_vector_gep_preserves_wide_index_poison_per_lane(width,tmp_path):
    source=f'''@g=global [4 x i32] [i32 7,i32 11,i32 13,i32 17]
declare <4 x i32> @llvm.masked.gather.v4i32.v4p0(<4 x ptr>,i32,<4 x i1>,<4 x i32>)
define <4 x i32> @compute(<4 x i1> %mask){{
 %p=getelementptr inbounds i32,ptr @g,<4 x i{width}> <i{width} 0,i{width} {1<<(width-1)},i{width} 2,i{width} 3>
 %r=call <4 x i32> @llvm.masked.gather.v4i32.v4p0(<4 x ptr> %p,i32 1,<4 x i1> %mask,<4 x i32> zeroinitializer)
 ret <4 x i32> %r}}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(1,0,1,1)==(7,0,13,17)
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(1,1,1,1)


@pytest.mark.parametrize('source',[
    'define <4 x ptr> @f(){ret <4 x ptr> zeroinitializer}',
    'define i1 @f(<4 x ptr> %v){ret i1 true}',
    'define <4 x i64> @f(){%v=bitcast <4 x ptr> zeroinitializer to <4 x i64>\nret <4 x i64> %v}',
    'define <4 x i1> @f(){%v=icmp ult <4 x ptr> zeroinitializer,zeroinitializer\nret <4 x i1> %v}',
    'define <4 x i1> @f(){%v=icmp samesign ult <4 x ptr> zeroinitializer,zeroinitializer\nret <4 x i1> %v}',
    'define i1 @f(){%v=freeze <4 x ptr addrspace(1)> poison\nret i1 true}',
])
def test_pointer_vector_abi_and_numeric_views_remain_rejected(source):
    with pytest.raises(LLVMError): compile_ir(source)


def test_opaque_pointer_vector_samesign_poison_is_lane_local(tmp_path):
    source = '''
    @data = global i8 7
    define i1 @compute(i1 %lane) {
      %raw = getelementptr i8, ptr null, i64 -1
      %pointers = insertelement <2 x ptr> <ptr @data, ptr poison>, ptr %raw, i32 1
      %different = icmp samesign ne <2 x ptr> %pointers, zeroinitializer
      %result = extractelement <2 x i1> %different, i1 %lane
      ret i1 %result
    }'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0) == 1
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


@pytest.mark.parametrize('op',['gather','scatter'])
@pytest.mark.parametrize('site',['argument','return'])
def test_indexed_callsite_noundef_is_checked_even_when_unused(op,site,tmp_path):
    # Keep the contract visible to the compiler. LLVM 22's legacy auto-upgrade
    # rewrites the intrinsic and discards the original call attributes.
    attribute_alignment = llvm.llvm_version_info >= (22,0)
    align_type,align_arg = ('','') if attribute_alignment else (',i32',',i32 1')
    if site=='return' and op=='scatter':
        # Void scatter has no return contract; exercise its stored pointer data.
        source=f'''@g=global ptr null
declare void @llvm.masked.scatter.v1p0.v1p0(<1 x ptr>,<1 x ptr>{align_type},<1 x i1>)
define i8 @compute(){{call void @llvm.masked.scatter.v1p0.v1p0(<1 x ptr> noundef poison,<1 x ptr> <ptr @g>{align_arg},<1 x i1> zeroinitializer)
ret i8 7}}'''
    elif site=='return':
        source=f'''declare <1 x ptr> @llvm.masked.gather.v1p0.v1p0(<1 x ptr>{align_type},<1 x i1>,<1 x ptr>)
define i8 @compute(){{%v=call noundef <1 x ptr> @llvm.masked.gather.v1p0.v1p0(<1 x ptr> zeroinitializer{align_arg},<1 x i1> zeroinitializer,<1 x ptr> poison)
ret i8 7}}'''
    else:
        source=indexed_source(op,8,attribute_alignment=attribute_alignment)
        pointer_arg='<4 x ptr> align 1 %p' if attribute_alignment else '<4 x ptr> %p'
        source='\n'.join(line.replace(pointer_arg,'<4 x ptr> noundef poison') if 'call ' in line else line for line in source.splitlines())
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='undefined_behavior'):
            machine.invoke(*([0]*12 if site=='argument' else []))


def test_pointer_vector_bytes_retain_opaque_provenance(tmp_path):
    source='''@a=global i8 7
@table=global <2 x ptr> <ptr @a,ptr null>
define i64 @compute(){%v=load <2 x i64>,ptr @table,align 1
%r=extractelement <2 x i64> %v,i32 0
ret i64 %r}'''
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='pointer_as_integer'): machine.invoke()


@pytest.mark.parametrize('op',['gather','scatter'])
def test_indexed_poison_payloads_are_lane_selected(op,tmp_path):
    source=indexed_source(op,8)
    if op=='scatter': source=source.replace('ret <4 x i8> %r}','ret <4 x i8> %r3}')
    source='\n'.join(line.replace('<4 x i8> %values','<4 x i8> <i8 100,i8 poison,i8 102,i8 poison>') if 'call ' in line else line for line in source.splitlines())
    with font(tmp_path,source,function='compute') as machine:
        args=[0,1,2,3]+([0,1,0,1] if op=='gather' else [1,0,1,0])+[0]*4
        assert machine.invoke(*args)==(100,1,102,3)
        bad=[0,1,2,3]+([0,0,0,0] if op=='gather' else [1,1,1,1])+[0]*4
        with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(*bad)


@pytest.mark.parametrize('op',['gather','scatter'])
def test_indexed_memory_accepts_padded_scalar_stride(op,tmp_path):
    source='target datalayout="e-p:64:64-i32:64"\n'+indexed_source(op,32)
    # The independent dense-layout native source has the same logical array,
    # without relying on the host target's custom-layout code generation.
    with native_vector(tmp_path,indexed_source(op,32)) as native,font(tmp_path,source,function='compute') as machine:
        for mask in itertools.product(range(2),repeat=4):
            args=[3,1,0,2]+list(mask)+[100,200,300,400]
            assert machine.invoke(*args)==native(*args)


@pytest.mark.parametrize('op',['gather','scatter'])
@pytest.mark.parametrize('alignment',[0,3])
def test_unsupported_indexed_alignment_is_rejected(op,alignment):
    source=indexed_source(op,32,alignment,attribute_alignment=llvm.llvm_version_info >= (22,0))
    with pytest.raises(LLVMError): compile_ir(source,function='compute')


@pytest.mark.parametrize('language',['clang','rust'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_indexed_programs_and_pointer_intrinsic_fonts_native(language,binary,optimize,tmp_path):
    rust=language=='rust'
    compiler=(os.environ.get('RUSTC') or shutil.which('rustc')) if rust else shutil.which('clang')
    if not compiler: pytest.skip(language+' unavailable')
    src=HERE/'examples'/('indirect-vectors.rs' if rust else 'indirect-vectors.c')
    base=([compiler,'--edition=2021','-C','opt-level=3','-C','panic=abort',str(src)] if rust else [compiler,'-O2',str(src)])
    library_path=tmp_path/'indexed.dylib'
    subprocess.run(base+(['--crate-type=cdylib','--cfg','native_reference'] if rust else ['-shared','-fPIC'])+['-o',str(library_path)],check=True,capture_output=True)
    path=tmp_path/('indexed.bc' if binary else 'indexed.ll')
    command=base+(['--crate-type=lib','--emit='+('llvm-bc' if binary else 'llvm-ir')] if rust else ['-target','x86_64-unknown-linux-gnu','-march=skylake','-emit-llvm','-c' if binary else '-S'])
    subprocess.run(command+['-o',str(path)],check=True,capture_output=True)
    with (llvm.parse_bitcode(path.read_bytes()) if binary else llvm.parse_assembly(path.read_text())) as module:
        if not rust: assert 'llvm.masked.gather.v4i32.v4p0' in str(module)
    library=ctypes.CDLL(str(library_path)); rng=random.Random(59)
    ir=(HERE/'examples/pointer-vectors.ll').read_text()
    for name,arity in [('gather_sum',6),('gathered_call',4),('compressed_call',3)]:
        symbol=('rust_' if rust else '')+name
        reference=getattr(library,symbol); reference.restype=ctypes.c_uint32; reference.argtypes=[ctypes.c_uint32]*arity
        with font(tmp_path,path,function=symbol,optimize=optimize,limits=Limits(max_steps=32)) as frontend:
            if name=='gather_sum':
                for _ in range(25):
                    values=[rng.getrandbits(32) for _ in range(arity)]
                    assert frontend.invoke(*values)==reference(*values)
            else:
                intrinsic_path=tmp_path/'intrinsic.ttf'
                build(bitcode(ir) if binary else ir,intrinsic_path,function=name,optimize=optimize,limits=Limits(max_steps=32))
                # LLVM 20 ARM cannot lower experimental vector.compress.
                # Independent native C/Rust callback loops are the oracle.
                with NativeFont(intrinsic_path) as intrinsic:
                    for mask in range(32):
                        for slot in range(4):
                            values=[rng.getrandbits(32)]+([rng.getrandbits(32)] if arity==4 else [])+[mask,slot]
                            assert frontend.invoke(*values)==intrinsic.invoke(*values)==reference(*values)


@pytest.mark.parametrize('op',['gather','scatter'])
@pytest.mark.parametrize('binary',[False,True])
def test_bundled_indexed_integer_font_native(op,binary,tmp_path):
    source=(HERE/'examples/pointer-vectors.ll').read_text()
    # Remove the experimental function before using LLVM's native generator.
    start=source.index('define i32 @compressed_call(')
    end=source.index('; Bytes in indices',start)
    source=source[:start]+source[end:]
    function=op+'_values'
    with native_vector(tmp_path,source,function=function) as native,font(tmp_path,bitcode(source) if binary else source,function=function) as machine:
        rng=random.Random(61)
        for indices in [0x00010203,0x01010101,0x03020100]:
            for mask in range(16):
                args=[rng.getrandbits(32) for _ in range(4)]+[indices,mask]
                assert machine.invoke(*args)==native(*args)
