# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Bounded allocation faults and typed payloads for llvm.vp.load.ff."""

import pytest

from test_bits_hints import bitcode
from test_llvm import LLVMError, Limits, WasmTrap, compile_ir, font


def fault_first_source(scalable, *, alignment='align 1', poison_mask=False):
    lanes,name = ('vscale x 2','nxv2') if scalable else ('4','v4')
    data,mask = (f'<{lanes} x {typ}>' for typ in ('i8','i1'))
    result = f'{{ {data}, i32 }}'
    intrinsic = f'@llvm.vp.load.ff.{name}i8.p0'
    scale = ' vscale_range(2)' if scalable else ''
    poison = f'%poisoned = insertelement {mask} %mask, i1 poison, i32 3' if poison_mask else ''
    condition = '%poisoned' if poison_mask else '%mask'
    return f'''@data = constant [5 x i8] [i8 1, i8 2, i8 3, i8 4, i8 5], align 16
declare {result} {intrinsic}(ptr, {mask}, i32)
define {result} @compute(i64 %offset, {mask} %mask, i32 %evl){scale} {{
  %p = getelementptr i8, ptr @data, i64 %offset
  {poison}
  %r = call {result} {intrinsic}(ptr {alignment} %p, {mask} {condition}, i32 %evl)
  %defined = freeze {result} %r
  ret {result} %defined
}}'''


@pytest.mark.parametrize('scalable',[False,True])
@pytest.mark.parametrize('binary',[False,True])
def test_fault_first_reports_first_enabled_unreadable_lane(scalable,binary,tmp_path):
    source = fault_first_source(scalable)
    overload = 'nxv2' if scalable else 'v4'
    with font(tmp_path,bitcode(source) if binary else source,optimize=binary) as machine:
        assert machine.manifest['vp_intrinsics']==[f'llvm.vp.load.ff.{overload}i8.p0']
        assert machine.invoke(1,1,1,1,1,4)==(2,3,4,5,4)
        assert machine.invoke(3,1,1,1,1,4)==(4,5,0,0,2)
        assert machine.invoke(3,1,0,0,1,4)==(4,0,0,0,3)
        assert machine.invoke(3,1,1,1,1,1)==(4,0,0,0,1)
        assert machine.invoke(5,0,1,1,1,4)==(0,0,0,0,1)
        assert machine.invoke(0xffffffffffffffff,0,1,1,1,4)==(0,0,0,0,1)
        assert machine.invoke(5,0,0,0,0,4)==(0,0,0,0,4)
        assert machine.invoke(5,1,1,1,1,0)==(0,0,0,0,0)
        with pytest.raises(WasmTrap,match='invalid_memory'):
            machine.invoke(5,1,1,1,1,4)
        with pytest.raises(WasmTrap,match='undefined_behavior'):
            machine.invoke(0,1,1,1,1,5)


def test_fault_first_verifies_mask_shape_with_older_readers():
    source = fault_first_source(False).replace('<4 x i1>','<2 x i1>')
    with pytest.raises(LLVMError):
        compile_ir(source,optimize=True)


def test_fault_first_uses_base_alignment_and_stops_before_later_poison_mask(tmp_path):
    source = fault_first_source(False,alignment='',poison_mask=True)
    with font(tmp_path,source) as machine:
        assert machine.invoke(0,1,1,1,1,2)==(1,2,0,0,2)
        with pytest.raises(WasmTrap,match='invalid_memory'):
            machine.invoke(1,1,1,1,1,1)
        with pytest.raises(WasmTrap,match='unsupported_poison_vp_control'):
            machine.invoke(0,1,1,1,1,4)
    with font(tmp_path,fault_first_source(False,poison_mask=True)) as machine:
        assert machine.invoke(3,1,1,1,1,4)==(4,5,0,0,2)


@pytest.mark.parametrize('element,suffix,negative_zero,nan', [
    ('half', 'f16', '0xH8000', '0xH7C01'),
    ('bfloat', 'bf16', '0xR8000', '0xR7F81'),
])
def test_fault_first_preserves_raw_16_bit_float_payload(tmp_path,element,suffix,negative_zero,nan):
    source = f'''@data = constant [2 x {element}] [{element} {negative_zero}, {element} {nan}], align 2
declare {{ <vscale x 2 x {element}>, i32 }} @llvm.vp.load.ff.nxv2{suffix}.p0(ptr, <vscale x 2 x i1>, i32)
define {{ <vscale x 2 x i16>, i32 }} @compute(i1 %skip_first) vscale_range(2) {{
  %offset = zext i1 %skip_first to i64
  %p = getelementptr {element}, ptr @data, i64 %offset
  %r = call {{ <vscale x 2 x {element}>, i32 }} @llvm.vp.load.ff.nxv2{suffix}.p0(
      ptr align 2 %p, <vscale x 2 x i1> splat (i1 true), i32 4)
  %data = extractvalue {{ <vscale x 2 x {element}>, i32 }} %r, 0
  %length = extractvalue {{ <vscale x 2 x {element}>, i32 }} %r, 1
  %bits = bitcast <vscale x 2 x {element}> %data to <vscale x 2 x i16>
  %defined = freeze <vscale x 2 x i16> %bits
  %first = insertvalue {{ <vscale x 2 x i16>, i32 }} poison, <vscale x 2 x i16> %defined, 0
  %result = insertvalue {{ <vscale x 2 x i16>, i32 }} %first, i32 %length, 1
  ret {{ <vscale x 2 x i16>, i32 }} %result
}}'''
    payload = int(nan[3:],16)
    with font(tmp_path,bitcode(source),optimize=True) as machine:
        assert machine.invoke(0)==(0x8000,payload,0,0,2)
        assert machine.invoke(1)==(payload,0,0,0,1)


def test_fault_first_preserves_opaque_function_pointers(tmp_path):
    source = '''@table = constant [2 x ptr] [ptr @increment, ptr @decrement], align 8
declare { <4 x ptr>, i32 } @llvm.vp.load.ff.v4p0.p0(ptr, <4 x i1>, i32)

define i8 @increment(i8 %x) {
  %r = add i8 %x, 1
  ret i8 %r
}
define i8 @decrement(i8 %x) {
  %r = sub i8 %x, 1
  ret i8 %r
}
define {i8, i32} @compute(i8 %x, i1 %lane) {
  %r = call { <4 x ptr>, i32 } @llvm.vp.load.ff.v4p0.p0(
      ptr align 8 @table, <4 x i1> <i1 true, i1 true, i1 true, i1 true>, i32 4)
  %pointers = extractvalue { <4 x ptr>, i32 } %r, 0
  %length = extractvalue { <4 x ptr>, i32 } %r, 1
  %p = extractelement <4 x ptr> %pointers, i1 %lane
  %value = call i8 %p(i8 %x)
  %first = insertvalue {i8, i32} poison, i8 %value, 0
  %result = insertvalue {i8, i32} %first, i32 %length, 1
  ret {i8, i32} %result
}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(42,0)==(43,2)
        assert machine.invoke(42,1)==(41,2)


def test_fault_first_uses_the_live_heap_extent(tmp_path):
    source = '''declare ptr @calloc(i64, i64)
declare void @free(ptr)
declare { <4 x i8>, i32 } @llvm.vp.load.ff.v4i8.p0(ptr, <4 x i1>, i32)

define { <4 x i8>, i32 } @compute(i2 %size_minus_one, i1 %release, i1 %enable_first) {
entry:
  %small = zext i2 %size_minus_one to i64
  %size = add i64 %small, 1
  %data = call ptr @calloc(i64 %size, i64 1)
  store i8 99, ptr %data
  br i1 %release, label %free, label %read
free:
  call void @free(ptr %data)
  br label %read
read:
  %mask = insertelement <4 x i1> splat (i1 true), i1 %enable_first, i32 0
  %r = call { <4 x i8>, i32 } @llvm.vp.load.ff.v4i8.p0(ptr align 1 %data, <4 x i1> %mask, i32 4)
  %defined = freeze { <4 x i8>, i32 } %r
  ret { <4 x i8>, i32 } %defined
}'''
    with font(tmp_path,bitcode(source),limits=Limits(max_heap_alloc_bytes=4)) as machine:
        for size in range(1,5):
            assert machine.invoke(size-1,0,1)==(99,0,0,0,size)
        assert machine.invoke(3,1,0)==(0,0,0,0,1)
        with pytest.raises(WasmTrap,match='invalid_memory'):
            machine.invoke(3,1,1)
