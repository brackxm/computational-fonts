# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Search, partial reductions, and histogram updates at an exact entry scale."""

import re

import pytest

from test_bits_hints import bitcode
from test_floating_integer import float_bits
from test_histograms import histogram_source
from test_llvm import LLVMError, ResourceLimit, WasmTrap, compile_ir, font


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('vp',[False,True])
def test_scalable_trailing_zero_elements(binary,vp,tmp_path):
    data,mask = '<vscale x 2 x i8>','<vscale x 2 x i1>'
    prefix = 'vp' if vp else 'experimental'
    name = f'llvm.{prefix}.cttz.elts.i8.nxv2i8'
    vp_params = f', {mask}, i32' if vp else ''
    vp_args = f', {mask} %mask, i32 %evl' if vp else ''
    source = f'''declare i8 @{name}({data}, i1{vp_params})
define i8 @compute({data} %data{vp_args}) vscale_range(2) {{
  %result = call i8 @{name}({data} %data, i1 false{vp_args})
  ret i8 %result
}}'''
    with font(tmp_path,bitcode(source) if binary else source,optimize=binary) as machine:
        assert machine.manifest['vector_search_intrinsics']==[name]
        if vp:
            assert machine.invoke(0,4,0,6,0,0,1,1,4)==3
            assert machine.invoke(0,4,0,6,0,0,1,1,3)==3
            assert machine.invoke(0,4,0,6,1,1,1,1,0)==0
            with pytest.raises(WasmTrap,match='undefined_behavior'):
                machine.invoke(0,4,0,6,1,1,1,1,5)
        else:
            assert machine.invoke(0,0,0,6)==3
            assert machine.invoke(0,0,0,0)==4


def test_scalable_trailing_zero_count_requires_space_for_all_lanes():
    source = '''declare i2 @llvm.experimental.cttz.elts.i2.nxv2i8(<vscale x 2 x i8>, i1)
define i2 @compute(<vscale x 2 x i8> %input) vscale_range(2) {
  %result = call i2 @llvm.experimental.cttz.elts.i2.nxv2i8(<vscale x 2 x i8> %input, i1 false)
  ret i2 %result
}'''
    with pytest.raises(LLVMError,match='represent the source lane count'):
        compile_ir(source)


def test_scalable_last_active_preserves_binary16_payload(tmp_path):
    source = '''declare half @llvm.experimental.vector.extract.last.active.nxv2f16(
    <vscale x 2 x half>, <vscale x 2 x i1>, half)
define i16 @compute(<vscale x 2 x i16> %bits, <vscale x 2 x i1> %mask) vscale_range(2) {
  %data = bitcast <vscale x 2 x i16> %bits to <vscale x 2 x half>
  %last = call half @llvm.experimental.vector.extract.last.active.nxv2f16(
      <vscale x 2 x half> %data, <vscale x 2 x i1> %mask, half 0xH8000)
  %result = bitcast half %last to i16
  ret i16 %result
}'''
    with font(tmp_path,bitcode(source),optimize=True) as machine:
        assert machine.invoke(0,0x3c00,0x8000,0x7c01,1,0,0,1)==0x7c01
        assert machine.invoke(0,0x3c00,0x8000,0x7c01,1,1,0,0)==0x3c00
        assert machine.invoke(0,0x3c00,0x8000,0x7c01,0,0,0,0)==0x8000


def test_scalable_vector_match_searches_the_entire_wider_operand(tmp_path):
    source = '''declare <vscale x 1 x i1> @llvm.experimental.vector.match.nxv1i8.v4i8(
    <vscale x 1 x i8>, <4 x i8>, <vscale x 1 x i1>)
define <vscale x 1 x i1> @compute(<vscale x 1 x i8> %a, <4 x i8> %b,
                                 <vscale x 1 x i1> %mask) vscale_range(2) {
  %result = call <vscale x 1 x i1> @llvm.experimental.vector.match.nxv1i8.v4i8(
      <vscale x 1 x i8> %a, <4 x i8> %b, <vscale x 1 x i1> %mask)
  ret <vscale x 1 x i1> %result
}'''
    with font(tmp_path,source) as machine:
        assert machine.invoke(6,5,0,1,5,6,1,1)==(1,1)
        assert machine.invoke(6,5,0,1,5,6,0,1)==(0,1)
        assert machine.invoke(6,5,0,1,8,6,1,1)==(1,0)


@pytest.mark.parametrize('spelling',['current','documented','legacy'])
@pytest.mark.parametrize('binary',[False,True])
def test_scalable_integer_partial_reduction(spelling,binary,tmp_path):
    prefix = 'llvm.experimental.vector' if spelling=='legacy' else 'llvm.vector'
    duplicate = '.nxv1i8' if spelling=='documented' else ''
    name = f'{prefix}.partial.reduce.add.nxv1i8{duplicate}.nxv3i8'
    target,source_type = '<vscale x 1 x i8>','<vscale x 3 x i8>'
    source = f'''declare {target} @{name}({target}, {source_type})
define {target} @compute({target} %start, {source_type} %values) vscale_range(2) {{
  %result = call {target} @{name}({target} %start, {source_type} %values)
  ret {target} %result
}}'''
    with font(tmp_path,bitcode(source) if binary else source,optimize=binary) as machine:
        assert machine.invoke(3,5,7,11,13,17,19,23)==(42,56)
        assert machine.invoke(250,252,4,0,8,0,0,0)==(6,252)
    with pytest.raises(LLVMError,match='exact entry vscale_range'):
        compile_ir(source.replace(' vscale_range(2)',''))
    with pytest.raises(ResourceLimit,match='16 lanes'):
        compile_ir(source.replace('vscale_range(2)','vscale_range(8)'))


@pytest.mark.parametrize('width,element',[(16,'half'),(32,'float'),(64,'double')])
@pytest.mark.parametrize('scalable',[False,True])
def test_floating_partial_reduction_preserves_grouping_and_lane_poison(width,element,scalable,tmp_path):
    shape = 'nxv1' if scalable else 'v2'
    wide_shape = 'nxv2' if scalable else 'v4'
    count,wide_count = ('vscale x 1','vscale x 2') if scalable else ('2','4')
    target,values = f'<{count} x {element}>',f'<{wide_count} x {element}>'
    integer,raw = f'i{width}',f'<{wide_count} x i{width}>'
    name = f'llvm.vector.partial.reduce.fadd.{shape}f{width}.{wide_shape}f{width}'
    scale = ' vscale_range(2)' if scalable else ''
    source = f'''declare {target} @{name}({target}, {values})
define {integer} @compute({raw} %bits, i1 %lane, i1 %poison){scale} {{
  %input = bitcast {raw} %bits to {values}
  %tainted = insertelement {values} %input, {element} poison, i32 3
  %data = select i1 %poison, {values} %tainted, {values} %input
  %result = call {target} @{name}({target} zeroinitializer, {values} %data)
  %value = extractelement {target} %result, i1 %lane
  %out = bitcast {element} %value to {integer}
  ret {integer} %out
}}'''
    inputs = [float_bits(value,width) for value in (2,3,5,11)]
    with font(tmp_path,bitcode(source) if scalable else source,optimize=True) as machine:
        assert machine.manifest['partial_reduction_intrinsics']==[name]
        assert machine.invoke(*inputs,0,0)==float_bits(7,width)
        assert machine.invoke(*inputs,1,0)==float_bits(14,width)
        assert machine.invoke(*inputs,0,1)==float_bits(7,width)
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(*inputs,1,1)


@pytest.mark.parametrize('op,expected',[
    ('add',(15,14,63,90)),
    ('uadd.sat',(255,14,63,90)),
    ('umax',(245,14,50,90)),
    ('umin',(13,14,13,90)),
])
@pytest.mark.parametrize('scalable',[False,True])
def test_histogram_updates_apply_per_enabled_occurrence(op,expected,scalable,tmp_path):
    source = histogram_source(lanes=2 if scalable else 4)
    source = source.replace('histogram.add.','histogram.'+op+'.')
    if scalable:
        source = re.sub(r'<2 x ',r'<vscale x 2 x ',source).replace('.v2p0','.nxv2p0')
        source = source.replace('){',') vscale_range(2) {',1)
    with font(tmp_path,bitcode(source),optimize=True) as machine:
        assert machine.invoke(245,14,50,90,0,0,-1,2,13,1,1,0,1)==expected
        with pytest.raises(WasmTrap,match='invalid_memory'):
            machine.invoke(245,14,50,90,0,0,-1,2,13,1,1,1,1)
        assert machine.manifest['optimization_skipped']=={'reason':'histogram-memory-effects'}


def test_scalable_ptrmask_preserves_pointer_authority_in_each_lane(tmp_path):
    source = '''target datalayout = "e-p:64:64:64:16"
declare <vscale x 1 x ptr> @llvm.ptrmask.nxv1p0.nxv1i16(<vscale x 1 x ptr>, <vscale x 1 x i16>)
define i32 @compute(i32 %a, i32 %b, i1 %lane) vscale_range(2) {
  %p = alloca i32, align 4
  %q = alloca i32, align 4
  store i32 %a, ptr %p
  store i32 %b, ptr %q
  %p.tagged = getelementptr i8, ptr %p, i16 3
  %q.tagged = getelementptr i8, ptr %q, i16 3
  %first = insertelement <vscale x 1 x ptr> poison, ptr %p.tagged, i32 0
  %both = insertelement <vscale x 1 x ptr> %first, ptr %q.tagged, i32 1
  %masked = call <vscale x 1 x ptr> @llvm.ptrmask.nxv1p0.nxv1i16(
      <vscale x 1 x ptr> %both, <vscale x 1 x i16> splat (i16 -4))
  %selected = extractelement <vscale x 1 x ptr> %masked, i1 %lane
  %result = load i32, ptr %selected
  ret i32 %result
}'''
    with font(tmp_path,bitcode(source),pointer_model='virtual',optimize=True) as machine:
        assert machine.invoke(19,42,0)==19
        assert machine.invoke(19,42,1)==42
    with pytest.raises(LLVMError,match="pointer_model='virtual'"):
        compile_ir(source)
