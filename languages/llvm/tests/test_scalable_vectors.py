# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Scalable vectors with an exact entry vscale_range."""

import re

import pytest

from test_bits_hints import bitcode
from test_llvm import LLVMError, Limits, ResourceLimit, WasmTrap, compile_ir, font
from test_vector_structure import directional_bitcode, structure_ir


@pytest.mark.parametrize('scale',[1,2,4])
@pytest.mark.parametrize('optimize',[False,True])
def test_scalable_registers_across_internal_calls(scale,optimize,tmp_path):
    source = f'''define <vscale x 2 x i8> @helper(<vscale x 2 x i8> %input) {{
  %first = shufflevector <vscale x 2 x i8> %input, <vscale x 2 x i8> poison, <vscale x 2 x i32> zeroinitializer
  %choose = icmp ugt <vscale x 2 x i8> %input, %first
  %plus = add <vscale x 2 x i8> %input, splat (i8 7)
  %result = select <vscale x 2 x i1> %choose, <vscale x 2 x i8> %plus, <vscale x 2 x i8> %input
  ret <vscale x 2 x i8> %result
}}
define <vscale x 2 x i8> @compute(<vscale x 2 x i8> %input) vscale_range({scale}) {{
  %result = call <vscale x 2 x i8> @helper(<vscale x 2 x i8> %input)
  ret <vscale x 2 x i8> %result
}}'''
    inputs = (4,250,3,5,12,0,254,1)[:2*scale]
    expected = tuple((x+7)&255 if x>inputs[0] else x for x in inputs)
    with font(tmp_path,bitcode(source) if optimize else source,function='compute',optimize=optimize) as machine:
        assert machine.invoke(*inputs)==expected
        assert machine.manifest['scalable_vector_scale']==scale


def test_scalable_half_bitcasts_preserve_payloads(tmp_path):
    source = '''define <vscale x 2 x i16> @compute(<vscale x 2 x i16> %bits) vscale_range(2) {
  %value = bitcast <vscale x 2 x i16> %bits to <vscale x 2 x half>
  %negated = fneg <vscale x 2 x half> %value
  %result = bitcast <vscale x 2 x half> %negated to <vscale x 2 x i16>
  ret <vscale x 2 x i16> %result
}'''
    with font(tmp_path,source) as machine:
        assert machine.invoke(0x7c01,0x8000,0xfe55,0x0001)==(0xfc01,0,0x7e55,0x8001)


@pytest.mark.parametrize('optimize',[False,True])
def test_scalable_alloca_and_gep_scale_the_padded_minimum_stride(optimize,tmp_path):
    source = '''target datalayout = "e-p:64:64-v96:128"
define {i32, i32, i8} @compute(i32 %input) vscale_range(4) {
  %array = alloca <vscale x 3 x i32>, i32 2, align 16
  %gap = getelementptr i8, ptr %array, i64 48
  store i8 91, ptr %gap
  %next = getelementptr <vscale x 3 x i32>, ptr %array, i64 1
  %first = insertelement <vscale x 3 x i32> zeroinitializer, i32 %input, i32 0
  %payload = insertelement <vscale x 3 x i32> %first, i32 7, i32 11
  store <vscale x 3 x i32> %payload, ptr %next, align 16
  %second = getelementptr i8, ptr %array, i64 64
  %loaded = load <vscale x 3 x i32>, ptr %second, align 16
  %low = extractelement <vscale x 3 x i32> %loaded, i32 0
  %high = extractelement <vscale x 3 x i32> %loaded, i32 11
  %gap_after = load i8, ptr %gap
  %a = insertvalue {i32, i32, i8} poison, i32 %low, 0
  %b = insertvalue {i32, i32, i8} %a, i32 %high, 1
  %r = insertvalue {i32, i32, i8} %b, i8 %gap_after, 2
  ret {i32, i32, i8} %r
}'''
    with font(tmp_path,bitcode(source) if optimize else source,optimize=optimize,
              limits=Limits(max_memory_bytes=128)) as machine:
        for value in (2,0xffffffff):
            assert machine.invoke(value)==(value,7,91)


@pytest.mark.parametrize('packed',[False,True])
def test_homogeneous_scalable_aggregate_storage(packed,tmp_path):
    pair = '{ <vscale x 1 x i16>, <vscale x 1 x i16> }'
    if packed: pair = '<'+pair+'>'
    source = f'''target datalayout = "e-p:64:64-v16:64-a:128"
%Pair = type {pair}
define i16 @compute(i16 %x) vscale_range(2) {{
  %p = alloca %Pair
  %v = insertelement <vscale x 1 x i16> zeroinitializer, i16 %x, i32 1
  %payload = insertvalue %Pair zeroinitializer, <vscale x 1 x i16> %v, 1
  store %Pair %payload, ptr %p
  %second_lane = getelementptr i8, ptr %p, i64 18
  %value = load i16, ptr %second_lane, align 1
  ret i16 %value
}}'''
    with font(tmp_path,bitcode(source)) as machine:
        assert machine.invoke(0xbeef)==0xbeef


@pytest.mark.parametrize('op',['reverse','splice','interleave3','deinterleave3','insert','extract'])
def test_scalable_vector_wiring(op,tmp_path):
    index = -1 if op=='splice' else 2
    source,inputs,_ = structure_ir(op,'i8',count=2,index=index)
    source = re.sub(r'<(\d+) x ',r'<vscale x \1 x ',source)
    source = re.sub(r'\.v(\d+)',r'.nxv\1',source).replace(') {',') vscale_range(2) {')
    values = tuple(range(1,2*sum(inputs)+1))
    if op=='reverse':
        expected = values[::-1]
    elif op=='splice':
        expected = values[3:7]
    elif op=='interleave3':
        expected = tuple(values[4*i+lane] for lane in range(4) for i in range(3))
    elif op=='deinterleave3':
        expected = values[::3]+values[1::3]+values[2::3]
    elif op=='insert':
        expected = values[:4]+values[8:]
    else:
        expected = values[4:8]
    with font(tmp_path,source) as machine:
        assert machine.invoke(*values)==expected


@pytest.mark.parametrize('op,index,start',[('splice.left',3,3),('splice.right',1,3),('splice.right',0,4)])
def test_scalable_directional_splice_uses_lane_immediates(op,index,start,tmp_path):
    source,_,_ = structure_ir(op,'i8',count=2,index=index)
    source = source.replace('<2 x i8>','<vscale x 2 x i8>').replace('.v2i8','.nxv2i8')
    source = source.replace(') {',') vscale_range(2) {')
    values = (10,11,12,13,20,21,22,23)
    with font(tmp_path,directional_bitcode(source)) as machine:
        assert machine.invoke(*values)==values[start:start+4]


def test_scalable_directional_splice_uses_its_own_functions_minimum_scale():
    source = '''declare <vscale x 2 x i8> @llvm.vector.splice.left.nxv2i8(
        <vscale x 2 x i8>, <vscale x 2 x i8>, i32)
    define <vscale x 2 x i8> @helper(<vscale x 2 x i8> %a, <vscale x 2 x i8> %b) {
        %r = call <vscale x 2 x i8> @llvm.vector.splice.left.nxv2i8(
            <vscale x 2 x i8> %a, <vscale x 2 x i8> %b, i32 3)
        ret <vscale x 2 x i8> %r
    }
    define <vscale x 2 x i8> @compute(<vscale x 2 x i8> %a, <vscale x 2 x i8> %b) vscale_range(2) {
        %r = call <vscale x 2 x i8> @helper(<vscale x 2 x i8> %a, <vscale x 2 x i8> %b)
        ret <vscale x 2 x i8> %r
    }'''
    with pytest.raises(LLVMError,match=r'vector splice\.left index must be in|splice index exceeds the range'):
        compile_ir(source,function='compute')


@pytest.mark.parametrize('scale',[2,4])
def test_extract_fixed_subvector_from_scalable_source(scale,tmp_path):
    source = f'''declare <2 x i8> @llvm.vector.extract.v2i8.nxv2i8(<vscale x 2 x i8>, i64)
define <2 x i8> @compute(<vscale x 2 x i8> %wide) vscale_range({scale}) {{
  %part = call <2 x i8> @llvm.vector.extract.v2i8.nxv2i8(<vscale x 2 x i8> %wide, i64 4)
  ret <2 x i8> %part
}}'''
    values = tuple(range(2*scale))
    with font(tmp_path,source) as machine:
        if scale==2:
            with pytest.raises(WasmTrap,match='poison_result'):
                machine.invoke(*values)
        else:
            assert machine.invoke(*values)==(4,5)


@pytest.mark.parametrize('optimize',[False,True])
def test_scalable_stepvector_active_mask_and_vp_reduction(optimize,tmp_path):
    source = '''declare <vscale x 2 x i8> @llvm.stepvector.nxv2i8()
declare <vscale x 2 x i1> @llvm.get.active.lane.mask.nxv2i1.i32(i32, i32)
declare i32 @llvm.experimental.get.vector.length.i32(i32, i32, i1)
declare <vscale x 2 x i8> @llvm.vp.add.nxv2i8(<vscale x 2 x i8>, <vscale x 2 x i8>, <vscale x 2 x i1>, i32)
declare i8 @llvm.vp.reduce.add.nxv2i8(i8, <vscale x 2 x i8>, <vscale x 2 x i1>, i32)
define i8 @compute(<vscale x 2 x i8> %input, i32 %count, i32 %limit) vscale_range(4) {
  %steps = call <vscale x 2 x i8> @llvm.stepvector.nxv2i8()
  %mask = call <vscale x 2 x i1> @llvm.get.active.lane.mask.nxv2i1.i32(i32 0, i32 %limit)
  %evl = call i32 @llvm.experimental.get.vector.length.i32(i32 %count, i32 2, i1 true)
  %added = call <vscale x 2 x i8> @llvm.vp.add.nxv2i8(
      <vscale x 2 x i8> %input, <vscale x 2 x i8> %steps, <vscale x 2 x i1> %mask, i32 %evl)
  %sum = call i8 @llvm.vp.reduce.add.nxv2i8(i8 0, <vscale x 2 x i8> %added, <vscale x 2 x i1> %mask, i32 %evl)
  ret i8 %sum
}'''
    values = (8,9,10,40,248,250,252,42)
    with font(tmp_path,bitcode(source) if optimize else source,optimize=optimize) as machine:
        for count,limit in [(0,1),(1,8),(4,2),(8,7),(0xffffffff,0xffffffff)]:
            assert machine.invoke(*values,count,limit)==sum(
                lane+i for i,lane in enumerate(values[:min(count,limit)]))&255


@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('attribute_alignment',[False,True])
def test_scalable_masked_load_and_vp_store_preserve_inactive_memory(optimize,attribute_alignment,tmp_path):
    source = '''declare <vscale x 2 x i32> @llvm.masked.load.nxv2i32.p0(
    ptr, i32 immarg, <vscale x 2 x i1>, <vscale x 2 x i32>)
declare void @llvm.vp.store.nxv2i32.p0(<vscale x 2 x i32>, ptr, <vscale x 2 x i1>, i32)
declare <vscale x 2 x i1> @llvm.get.active.lane.mask.nxv2i1.i32(i32, i32)
define <vscale x 2 x i32> @compute(<vscale x 2 x i32> %input, i32 %count, i32 %limit) vscale_range(2) {
  %buffer = alloca <vscale x 2 x i32>
  store <vscale x 2 x i32> %input, ptr %buffer
  %mask = call <vscale x 2 x i1> @llvm.get.active.lane.mask.nxv2i1.i32(i32 0, i32 %limit)
  %loaded = call <vscale x 2 x i32> @llvm.masked.load.nxv2i32.p0(
      ptr %buffer, i32 4, <vscale x 2 x i1> %mask, <vscale x 2 x i32> splat (i32 100))
  %result = add <vscale x 2 x i32> %loaded, splat (i32 1)
  call void @llvm.vp.store.nxv2i32.p0(
      <vscale x 2 x i32> %result, ptr align 4 %buffer, <vscale x 2 x i1> splat (i1 true), i32 %count)
  %output = load <vscale x 2 x i32>, ptr %buffer
  ret <vscale x 2 x i32> %output
}'''
    if attribute_alignment:
        source = source.replace('ptr, i32 immarg,','ptr,').replace('ptr %buffer, i32 4,','ptr align 4 %buffer,')
    values = (15,18,30,44)
    with font(tmp_path,bitcode(source) if optimize else source,optimize=optimize) as machine:
        for count,limit in ((0,1),(3,2),(4,1),(4,4)):
            expected = tuple((value+1 if i<limit else 101) if i<count else value
                             for i,value in enumerate(values))
            assert machine.invoke(*values,count,limit)==expected


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_scalable_pointer_vector_preserves_each_lane_origin(pointer_model,tmp_path):
    source = '''declare <vscale x 1 x ptr> @llvm.vector.reverse.nxv1p0(<vscale x 1 x ptr>)
define i32 @compute(i32 %x, i32 %y, i1 %index) vscale_range(2) {
  %a = alloca i32
  %b = alloca i32
  store i32 %x, ptr %a
  store i32 %y, ptr %b
  %first = insertelement <vscale x 1 x ptr> poison, ptr %a, i32 0
  %both = insertelement <vscale x 1 x ptr> %first, ptr %b, i32 1
  %reverse = call <vscale x 1 x ptr> @llvm.vector.reverse.nxv1p0(<vscale x 1 x ptr> %both)
  %buffer = alloca <vscale x 1 x ptr>
  store <vscale x 1 x ptr> %reverse, ptr %buffer
  %loaded = load <vscale x 1 x ptr>, ptr %buffer
  %p = extractelement <vscale x 1 x ptr> %loaded, i1 %index
  %r = load i32, ptr %p
  ret i32 %r
}'''
    with font(tmp_path,source,pointer_model=pointer_model) as machine:
        assert machine.invoke(23,91,0)==91
        assert machine.invoke(23,91,1)==23


def test_scalable_vp_splat_and_compaction(tmp_path):
    source = '''declare <vscale x 2 x i8> @llvm.stepvector.nxv2i8()
declare <vscale x 2 x i8> @llvm.experimental.vp.splat.nxv2i8(i8, <vscale x 2 x i1>, i32)
declare <vscale x 2 x i8> @llvm.experimental.vector.compress.nxv2i8(
    <vscale x 2 x i8>, <vscale x 2 x i1>, <vscale x 2 x i8>)
define <vscale x 2 x i8> @compute(<vscale x 2 x i8> %input, i8 %fill) vscale_range(2) {
  %steps = call <vscale x 2 x i8> @llvm.stepvector.nxv2i8()
  %odd = trunc <vscale x 2 x i8> %steps to <vscale x 2 x i1>
  %fills = call <vscale x 2 x i8> @llvm.experimental.vp.splat.nxv2i8(
      i8 %fill, <vscale x 2 x i1> splat (i1 true), i32 4)
  %kept = call <vscale x 2 x i8> @llvm.experimental.vector.compress.nxv2i8(
      <vscale x 2 x i8> %input, <vscale x 2 x i1> %odd, <vscale x 2 x i8> %fills)
  ret <vscale x 2 x i8> %kept
}'''
    with font(tmp_path,bitcode(source)) as machine:
        assert machine.invoke(3,7,5,11,229)==(7,11,229,229)


def test_scalable_vector_requires_exact_entry_scale_and_respects_lane_limit():
    source = '''define <vscale x 2 x i8> @compute() {
  ret <vscale x 2 x i8> zeroinitializer
}'''
    for attributes in ('',' vscale_range(2,4)'):
        with pytest.raises(LLVMError,match='exact entry vscale_range'):
            compile_ir(source.replace('() {','()'+attributes+' {'))
    with pytest.raises(ResourceLimit,match='16 lanes'):
        compile_ir(source.replace('() {','() vscale_range(16) {'))
