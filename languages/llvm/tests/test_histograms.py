# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Masked histogram accumulation, duplicate buckets and scalar memory contracts."""
import itertools
import random
import ctypes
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
from build_examples import DEMOS, demo_options


def histogram_source(width=8,lanes=4,*,alignment='',layout=''):
    name=f'llvm.experimental.vector.histogram.add.v{lanes}p0.i{width}'
    array=f'[4 x i{width}]'
    return (f'target datalayout = "{layout}"\n' if layout else '')+f'''
@data=global {array} zeroinitializer,align 16
declare void @{name}(<{lanes} x ptr>,i{width},<{lanes} x i1>)
define {array} @compute(i{width} %a,i{width} %b,i{width} %c,i{width} %d,<{lanes} x i32> %indices,i{width} %increment,<{lanes} x i1> %mask){{
%v0=insertvalue {array} poison,i{width} %a,0
%v1=insertvalue {array} %v0,i{width} %b,1
%v2=insertvalue {array} %v1,i{width} %c,2
%values=insertvalue {array} %v2,i{width} %d,3
store {array} %values,ptr @data,align 16
%p=getelementptr i{width},ptr @data,<{lanes} x i32> %indices
call void @{name}(<{lanes} x ptr> {alignment} %p,i{width} %increment,<{lanes} x i1> %mask)
%r=load {array},ptr @data,align 16
ret {array} %r}}'''


def oracle(values,indices,increment,mask,width):
    values=values.copy()
    for index,enabled in zip(indices,mask):
        if enabled:values[index]=(values[index]+increment)&((1<<width)-1)
    return tuple(encode(values,width))


@pytest.mark.parametrize('width',[8,16,32,64])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_histogram_all_masks_duplicate_buckets_and_bounds_native(width,binary,optimize,tmp_path):
    source=histogram_source(width)
    values=[(1<<width)-1,1,2,3]
    with native_vector(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for indices,mask,increment in itertools.product([(0,1,2,3),(1,1,3,1),(2,2,2,2),(-1,0,3,4)],itertools.product(range(2),repeat=4),[0,1,(1<<width)-1]):
            args=encode(values,width)+[i&0xffffffff for i in indices]+encode([increment],width)+list(mask)
            if any(on and not 0<=index<4 for index,on in zip(indices,mask)):
                with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(*args)
                continue
            assert machine.invoke(*args)==native(*args)==oracle(values,indices,increment,mask,width)
        assert machine.manifest['histogram_intrinsics']==[f'llvm.experimental.vector.histogram.add.v4p0.i{width}']


@pytest.mark.parametrize('width',[1,3,24,33,65,128])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_histogram_odd_and_wide_scalar_counters(width,binary,optimize,tmp_path):
    source=histogram_source(width)
    rng=random.Random(729)
    program=compile_ir(bitcode(source) if binary else source,function='compute',optimize=optimize)
    if optimize:assert program.metadata['optimization_skipped']=={'reason':'histogram-memory-effects'}
    with native_vector(tmp_path,source) as native:
        for _ in range(12):
            values=[rng.getrandbits(width) for _ in range(4)]
            indices=[rng.randrange(4) for _ in range(4)]
            on=[rng.randrange(2) for _ in range(4)]
            increment=rng.getrandbits(width)
            args=encode(values,width)+indices+encode([increment],width)+on
            observed,flags=evaluate(program,args)
            assert not flags
            assert observed==native(*args)==oracle(values,indices,increment,on,width)


@pytest.mark.parametrize('lanes',[1,2,3,8,16])
def test_histogram_lane_counts_native(lanes,tmp_path):
    source=histogram_source(8,lanes)
    values=[255,1,2,3];indices=[i%4 for i in range(lanes)];mask=[int(i%3!=1) for i in range(lanes)]
    args=values+indices+[3]+mask
    with native_vector(tmp_path,source) as native,font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(*args)==native(*args)==oracle(values,indices,3,mask,8)


@pytest.mark.parametrize('optimize',[False,True])
def test_histogram_preoptimization_limits_and_attributes(optimize):
    with pytest.raises(ResourceLimit,match='16 lanes'):compile_ir(histogram_source(lanes=17),function='compute',optimize=optimize)
    with pytest.raises(LLVMError,match='unsupported|verification'):
        compile_ir(histogram_source(alignment='byval(i8)'),function='compute',optimize=optimize)
    with pytest.raises(ResourceLimit,match='max_lowered_instructions'):
        compile_ir(histogram_source(),function='compute',optimize=optimize,limits=Limits(max_lowered_instructions=10))


@pytest.mark.parametrize('binary',[False,True])
def test_histogram_mask_poison_suppresses_updates(binary,tmp_path):
    source=histogram_source().replace('<4 x i1> %mask)\n%r=load','<4 x i1> <i1 true,i1 poison,i1 true,i1 true>)\n%r=load')
    program=compile_ir(bitcode(source) if binary else source,function='compute')
    args=[7,11,13,17,0,1,2,3,5,1,1,1,1]
    assert evaluate(program,args)==((7,11,13,17),{'trap.unsupported_poison_mask'})
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='unsupported_poison_mask'):machine.invoke(*args)


@pytest.mark.parametrize('poison',['pointer','increment','initial'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_histogram_poison_is_predicated_and_bucket_local(poison,binary,optimize,tmp_path):
    # Histogram memory effects require bypassing LLVM's optional passes.
    source=histogram_source()
    if poison=='pointer':source=source.replace('call void @llvm.','%bad=insertelement <4 x ptr> %p,ptr poison,i32 1\ncall void @llvm.').replace('<4 x ptr>  %p,','<4 x ptr> %bad,')
    if poison=='increment':source=source.replace('i8 %increment,<4 x i1> %mask)\n%r=load','i8 poison,<4 x i1> %mask)\n%r=load')
    if poison=='initial':source=source.replace('store [4 x i8] %values,','store [4 x i8] [i8 7,i8 poison,i8 13,i8 17],')
    source=source.replace('i1> %mask){','i1> %mask,i32 %lane){')
    source=source.replace('define [4 x i8] @compute','define i8 @compute')
    source=source.replace('%r=load [4 x i8],ptr @data,align 16\nret [4 x i8] %r','%q=getelementptr i8,ptr @data,i32 %lane\n%r=load i8,ptr %q\nret i8 %r')
    with font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        base=[7,11,13,17,0,1,2,3,5]
        if poison=='pointer':
            assert machine.invoke(*(base+[1,0,1,1,0]))==12
            with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(*(base+[0,1,0,0,0]))
        elif poison=='increment':
            assert machine.invoke(*(base+[0,0,0,0,0]))==7
            assert machine.invoke(*(base+[1,0,0,0,2]))==13
            with pytest.raises(WasmTrap,match='poison_result'):machine.invoke(*(base+[1,0,0,0,0]))
        else:
            assert machine.invoke(*(base+[1,0,0,0,0]))==12
            with pytest.raises(WasmTrap,match='poison_result'):machine.invoke(*(base+[0,1,0,0,1]))


def test_histogram_readonly_and_alignment(tmp_path):
    source=histogram_source(32).replace('@data=global','@data=constant')
    source='\n'.join(line for line in source.splitlines() if not line.startswith('store [4 x i32]'))
    program=compile_ir(source,function='compute')
    args=[7,11,13,17,0,0,0,0,5,1,1,1,1]
    assert evaluate(program,args)==((0,0,0,0),{'trap.readonly_memory'})
    source=histogram_source(32).replace('%p=getelementptr i32','%p=getelementptr i8')
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(7,11,13,17,0,4,8,12,1,1,1,1,1)==(8,12,14,18)
        with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(7,11,13,17,1,4,8,12,1,1,0,0,0)


def test_histogram_partial_overlap_is_diagnosed_before_writes(tmp_path):
    source=histogram_source(32,layout='e-p:64:64-i32:8').replace('%p=getelementptr i32','%p=getelementptr i8')
    program=compile_ir(source,function='compute')
    args=[7,11,13,17,0,1,8,12,1,1,1,0,0]
    assert evaluate(program,args)==((7,11,13,17),{'trap.unsupported_histogram_overlap'})
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='unsupported_histogram_overlap'):machine.invoke(*args)
        assert machine.invoke(7,11,13,17,0,1,8,12,1,1,0,0,0)==(8,11,13,17)


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_histogram_empty_operation_still_checks_noundef_increment(binary,optimize,tmp_path):
    source=histogram_source().replace('i8 %increment,<4 x i1> %mask)\n%r=load','i8 noundef poison,<4 x i1> zeroinitializer)\n%r=load')
    with font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        with pytest.raises(WasmTrap,match='undefined_behavior'):machine.invoke(7,11,13,17,0,1,2,3,5,0,0,0,0)


@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('invalid',['vector_increment','nonpointer','mask_count','float'])
def test_histogram_malformed_overloads_reject_before_optimization(invalid,optimize):
    if invalid=='vector_increment':source=histogram_source().replace('i8 %increment','<4 x i8> %increment')
    elif invalid=='float':source=histogram_source().replace('i8 %increment','float %increment')
    elif invalid=='mask_count':source=histogram_source().replace('<4 x i1>','<3 x i1>')
    else:
        source='''declare void @llvm.experimental.vector.histogram.add.v4i8.i8(<4 x i8>,i8,<4 x i1>)
define void @compute(){call void @llvm.experimental.vector.histogram.add.v4i8.i8(<4 x i8> zeroinitializer,i8 1,<4 x i1> zeroinitializer)
ret void}'''
    with pytest.raises(LLVMError):compile_ir(source,function='compute',optimize=optimize)


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_histogram_virtual_pointer_bytes_preserve_typed_authority(binary,optimize,tmp_path):
    source=(HERE/'examples/histogram-addresses.ll').read_text()
    data=bitcode(source) if binary else source
    with native_vector(tmp_path,source,function='histogram_pointer_bytes') as native,font(tmp_path,data,function='histogram_pointer_bytes',pointer_model='virtual',optimize=optimize) as machine:
        for a,b in [(42,19),(0,0xffffffff),(0xffffffff,0)]:
            for mask in [(0,0),(1,0),(0,1)]:
                assert machine.invoke(a,b,*mask)==native(a,b,*mask)==(b if any(mask) else a)
        with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(42,19,1,1)
        assert machine.invoke(42,19,0,0)==42
    _,flags=evaluate(compile_ir(data,function='histogram_pointer_bytes',optimize=optimize),[42,19,1,0])
    assert 'trap.pointer_as_integer' in flags


@pytest.mark.parametrize('optimize',[False,True])
def test_histogram_other_buckets_cannot_authorize_raw_pointer_bits(optimize,tmp_path):
    source='''declare void @llvm.experimental.vector.histogram.add.v2p0.i64(<2 x ptr>,i64,<2 x i1>)
define i32 @compute(i32 %value,i64 %raw,i1 %use_raw){
%data=alloca i32,align 4
%slots=alloca [2 x i64],align 8
%second=getelementptr i64,ptr %slots,i64 1
store i32 %value,ptr %data,align 4
store ptr %data,ptr %slots,align 8
store i64 %raw,ptr %second,align 8
%p0=insertelement <2 x ptr> poison,ptr %slots,i32 0
%p=insertelement <2 x ptr> %p0,ptr %second,i32 1
call void @llvm.experimental.vector.histogram.add.v2p0.i64(<2 x ptr> %p,i64 0,<2 x i1> <i1 true,i1 true>)
%where=select i1 %use_raw,ptr %second,ptr %slots
%after=load ptr,ptr %where,align 8
%r=load i32,ptr %after,align 4
ret i32 %r}'''
    with font(tmp_path,source,function='compute',pointer_model='virtual',optimize=optimize) as machine:
        for raw in [0,1<<32,2<<32]:
            assert machine.invoke(42,raw,0)==42
            with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(42,raw,1)
            assert machine.invoke(42,raw,0)==42


@pytest.mark.parametrize('binary',[False,True])
def test_histogram_inactive_call_ignores_poison_mask(binary,tmp_path):
    source=histogram_source().replace('i1> %mask){','i1> %mask,i1 %run){')
    source=source.replace('call void @llvm.','br i1 %run,label %access,label %done\naccess:\ncall void @llvm.')
    source=source.replace('<4 x i1> %mask)\n%r=load','<4 x i1> <i1 poison,i1 true,i1 true,i1 true>)\nbr label %done\ndone:\n%r=load')
    data=bitcode(source) if binary else source
    with font(tmp_path,data,function='compute') as machine:
        args=[7,11,13,17,0,1,2,3,5,1,1,1,1]
        assert machine.invoke(*(args+[0]))==(7,11,13,17)
        with pytest.raises(WasmTrap,match='unsupported_poison_mask'):machine.invoke(*(args+[1]))
        assert machine.invoke(*(args+[0]))==(7,11,13,17)


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_clang_scalar_histogram_reference(level,binary,optimize,tmp_path):
    clang=shutil.which('clang')
    if not clang:pytest.skip('Clang unavailable')
    base=[clang,f'-O{level}','-Xclang','-disable-lifetime-markers',str(HERE/'examples/histograms.c')]
    path=tmp_path/('histogram.bc' if binary else 'histogram.ll')
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'histogram.so'
    subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    reference=ctypes.CDLL(str(library)).histogram_word
    reference.argtypes=[ctypes.c_uint32]*4;reference.restype=ctypes.c_uint32
    rng=random.Random(931)
    with font(tmp_path,path,function='histogram_word',optimize=optimize,limits=Limits(max_steps=32)) as machine:
        for _ in range(12):
            word,indices,increment,mask=[rng.getrandbits(32) for _ in range(4)]
            values=[(word>>(i*8))&255 for i in range(4)]
            buckets=[(indices>>(i*8))&3 for i in range(4)]
            enabled=[(mask>>i)&1 for i in range(4)]
            result=oracle(values,buckets,increment,enabled,8)
            expected=sum(value<<(8*i) for i,value in enumerate(result))
            assert machine.invoke(word,indices,increment,mask)==reference(word,indices,increment,mask)==expected


HISTOGRAM_DEMOS=[d for d in DEMOS if d[1] in ('histograms.ll','histogram-addresses.ll','clang-histograms.ll')]
@pytest.mark.parametrize('name,source,function,args,expected',HISTOGRAM_DEMOS)
def test_histogram_bitcode_reproduces_bundled_fonts(name,source,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/source.replace('.ll','.bc'),function=function,**demo_options(source)) as machine:
        assert machine.invoke(*args)==expected
        bundled=HERE/'fonts'/(name+'.ttf')
        assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()
        assert (tmp_path/'test.json').read_bytes()==bundled.with_suffix('.json').read_bytes()
