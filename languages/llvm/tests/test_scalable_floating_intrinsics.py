# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Floating-point intrinsics over scalable vectors with a proven entry scale."""

import pytest

from test_bits_hints import bitcode
from test_floating_integer import float_bits
from test_llvm import LLVMError, ResourceLimit, WasmTrap, font, compile_ir


@pytest.mark.parametrize('op,width,operands,expected', [
    ('fadd',16,((1.5,-2.0),(2.0,4.0)),(3.5,2.0)),
    ('fsub',32,((1.0,4.0),(2.0,8.0)),(-1.0,-4.0)),
    ('fmul',16,((1.0,4.0),(2.0,8.0)),(2.0,32.0)),
    ('fdiv',16,((1.0,-4.0),(2.0,8.0)),(0.5,-0.5)),
    ('frem',16,((7.0,-9.0),(2.0,4.0)),(1.0,-1.0)),
    ('fma',16,((1.0,4.0),(2.0,8.0),(3.0,5.0)),(5.0,37.0)),
    ('fmuladd',32,((1.0,4.0),(2.0,8.0),(3.0,5.0)),(5.0,37.0)),
    ('sqrt',32,((4.0,9.0),),(2.0,3.0)),
    ('fabs',64,((-2.0,-0.0),),(2.0,0.0)),
    ('copysign',64,((-2.0,0.0),(1.0,-0.0)),(2.0,-0.0)),
    ('minimum',32,((0.0,4.0),(-0.0,-5.0)),(-0.0,-5.0)),
])
def test_scalable_vp_math_uses_the_scaled_lane_count(op,width,operands,expected,tmp_path):
    element = {16:'half',32:'float',64:'double'}[width]
    integer = f'i{width}'
    raw,values,mask = (f'<vscale x 1 x {typ}>' for typ in (integer,element,'i1'))
    name = f'@llvm.vp.{op}.nxv1f{width}'
    registers = [f'a{i}' for i in range(len(operands))]
    signature = ', '.join([values]*len(operands)+[mask,'i32'])
    parameters = ', '.join([f'{raw} %{r}' for r in registers]+[f'{mask} %mask','i32 %evl','i1 %lane'])
    casts = '\n'.join(f'  %{r}_fp = bitcast {raw} %{r} to {values}' for r in registers)
    arguments = ', '.join([f'{values} %{r}_fp' for r in registers]+[f'{mask} %mask','i32 %evl'])
    source = f'''declare {values} {name}({signature})
define {integer} @compute({parameters}) vscale_range(2) {{
{casts}
  %result = call {values} {name}({arguments})
  %bits = bitcast {values} %result to {raw}
  %selected = extractelement {raw} %bits, i1 %lane
  ret {integer} %selected
}}'''
    inputs = tuple(float_bits(value,width) for operand in operands for value in operand)
    with font(tmp_path,bitcode(source) if width!=16 else source,optimize=width!=16) as machine:
        assert machine.manifest['scalable_vector_scale']==2
        assert machine.manifest['vp_intrinsics']==[name[1:]]
        for lane,value in enumerate(expected):
            assert machine.invoke(*inputs,1,1,2,lane)==float_bits(value,width)
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(*inputs,1,0,2,1)
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(*inputs,1,1,1,1)
        with pytest.raises(WasmTrap,match='undefined_behavior'):
            machine.invoke(*inputs,1,1,3,0)


@pytest.mark.parametrize('op,src,dst,inputs,expected', [
    ('fpext','f16','f32',(0x3e00,0x8001),(0x3fc00000,0xb3800000)),
    ('fptrunc','f64','f16',(0x3ff0020000000001,0x8000000000000000),(0x3c01,0x8000)),
    ('uitofp','i16','f16',(2049,65535),(0x6800,0x7c00)),
    ('fptosi','f16','i8',(0x3e00,0xd800),(1,128)),
])
def test_scalable_vp_conversions(op,src,dst,inputs,expected,tmp_path):
    formatted = {'f16':'half','f32':'float','f64':'double'}
    source_type,target_type = (f'<vscale x 1 x {formatted.get(t,t)}>' for t in (src,dst))
    raw_source,raw_target = (f'<vscale x 1 x i{t[1:]}>' for t in (src,dst))
    mask = '<vscale x 1 x i1>'
    name = f'@llvm.vp.{op}.nxv1{dst}.nxv1{src}'
    argument = '%bits' if src.startswith('i') else '%input'
    decode = '' if src.startswith('i') else f'  %input = bitcast {raw_source} %bits to {source_type}'
    result = '%converted' if dst.startswith('i') else '%payload'
    encode = '' if dst.startswith('i') else f'  %payload = bitcast {target_type} %converted to {raw_target}'
    source = f'''declare {target_type} {name}({source_type}, {mask}, i32)
define {raw_target} @compute({raw_source} %bits, {mask} %mask, i32 %evl) vscale_range(2) {{
{decode}
  %converted = call {target_type} {name}({source_type} {argument}, {mask} %mask, i32 %evl)
{encode}
  %defined = freeze {raw_target} {result}
  ret {raw_target} %defined
}}'''
    with font(tmp_path,bitcode(source),optimize=True) as machine:
        assert machine.invoke(*inputs,1,1,2)==expected
        assert machine.invoke(*inputs,0,1,2)==(0,expected[1])
        assert machine.invoke(*inputs,1,1,1)==(expected[0],0)


def test_scalable_vp_classification_comparison_selection_and_reduction(tmp_path):
    source = '''declare <vscale x 2 x i1> @llvm.vp.is.fpclass.nxv2f16(<vscale x 2 x half>, i32, <vscale x 2 x i1>, i32)
declare <vscale x 2 x i1> @llvm.vp.fcmp.nxv2f16(<vscale x 2 x half>, <vscale x 2 x half>, metadata, <vscale x 2 x i1>, i32)
declare <vscale x 2 x half> @llvm.vp.select.nxv2f16(<vscale x 2 x i1>, <vscale x 2 x half>, <vscale x 2 x half>, i32)
declare half @llvm.vp.reduce.fadd.nxv2f16(half, <vscale x 2 x half>, <vscale x 2 x i1>, i32)
define i16 @compute(<vscale x 2 x i16> %bits, <vscale x 2 x i1> %mask, i32 %evl) vscale_range(2) {
  %values = bitcast <vscale x 2 x i16> %bits to <vscale x 2 x half>
  %nans = call <vscale x 2 x i1> @llvm.vp.is.fpclass.nxv2f16(
      <vscale x 2 x half> %values, i32 3, <vscale x 2 x i1> %mask, i32 %evl)
  %positive = call <vscale x 2 x i1> @llvm.vp.fcmp.nxv2f16(
      <vscale x 2 x half> %values, <vscale x 2 x half> zeroinitializer,
      metadata !"ogt", <vscale x 2 x i1> %mask, i32 %evl)
  %keep = or <vscale x 2 x i1> %nans, %positive
  %selected = call <vscale x 2 x half> @llvm.vp.select.nxv2f16(
      <vscale x 2 x i1> %keep, <vscale x 2 x half> %values,
      <vscale x 2 x half> zeroinitializer, i32 %evl)
  %sum = call half @llvm.vp.reduce.fadd.nxv2f16(
      half 1.0, <vscale x 2 x half> %selected, <vscale x 2 x i1> %mask, i32 %evl)
  %result = bitcast half %sum to i16
  ret i16 %result
}'''
    values = (0x4000,0xc200,0x7c01,0x4400)
    with font(tmp_path,source) as machine:
        assert machine.invoke(*values,1,1,0,1,4)==0x4700
        assert machine.invoke(*values,1,1,0,1,2)==0x4200
        assert machine.invoke(*values,0,0,0,0,4)==0x3c00
        assert machine.invoke(*values,1,1,1,1,4)==0x7e00


def test_scalable_frexp_ldexp_and_ordinary_reduction(tmp_path):
    floating,integer = '<vscale x 1 x half>','<vscale x 1 x i32>'
    aggregate = f'{{ {floating}, {integer} }}'
    source = f'''declare {aggregate} @llvm.frexp.nxv1f16.nxv1i32({floating})
declare {floating} @llvm.ldexp.nxv1f16.nxv1i32({floating}, {integer})
declare half @llvm.vector.reduce.fmaximum.nxv1f16({floating})
define {{i16, {integer}}} @compute(<vscale x 1 x i16> %input) vscale_range(4) {{
  %value = bitcast <vscale x 1 x i16> %input to {floating}
  %parts = call {aggregate} @llvm.frexp.nxv1f16.nxv1i32({floating} %value)
  %fraction = extractvalue {aggregate} %parts, 0
  %exponent = extractvalue {aggregate} %parts, 1
  %recovered = call {floating} @llvm.ldexp.nxv1f16.nxv1i32({floating} %fraction, {integer} %exponent)
  %max = call half @llvm.vector.reduce.fmaximum.nxv1f16({floating} %recovered)
  %bits = bitcast half %max to i16
  %first = insertvalue {{i16, {integer}}} poison, i16 %bits, 0
  %result = insertvalue {{i16, {integer}}} %first, {integer} %exponent, 1
  ret {{i16, {integer}}} %result
}}'''
    with font(tmp_path,bitcode(source),optimize=True) as machine:
        assert machine.invoke(0x4600,0x8000,0x0001,0x4c00)==(0x4c00,3,0,(-23)&0xffffffff,5)


def test_scalable_ordinary_classification_rounding_and_saturating_cast(tmp_path):
    half,ints,mask,raw = (f'<vscale x 1 x {t}>' for t in ('half','i8','i1','i16'))
    aggregate = f'{{{ints}, {mask}}}'
    source = f'''declare {mask} @llvm.is.fpclass.nxv1f16({half}, i32)
declare {half} @llvm.roundeven.nxv1f16({half})
declare {ints} @llvm.fptosi.sat.nxv1i8.nxv1f16({half})
define {aggregate} @compute({raw} %bits) vscale_range(2) {{
  %value = bitcast {raw} %bits to {half}
  %nans = call {mask} @llvm.is.fpclass.nxv1f16({half} %value, i32 3)
  %rounded = call {half} @llvm.roundeven.nxv1f16({half} %value)
  %integers = call {ints} @llvm.fptosi.sat.nxv1i8.nxv1f16({half} %rounded)
  %first = insertvalue {aggregate} poison, {ints} %integers, 0
  %result = insertvalue {aggregate} %first, {mask} %nans, 1
  ret {aggregate} %result
}}'''
    with font(tmp_path,source) as machine:
        assert machine.invoke(0x3e00,0x7e01)==(2,0,0,1)
        assert machine.invoke(0x7c00,0xfc00)==(127,128,0,0)


def test_scalable_integer_result_rounding(tmp_path):
    source = '''declare <vscale x 1 x i8> @llvm.lround.nxv1i8.nxv1f16(<vscale x 1 x half>)
define <vscale x 1 x i8> @compute(<vscale x 1 x i16> %bits) vscale_range(2) {
  %values = bitcast <vscale x 1 x i16> %bits to <vscale x 1 x half>
  %result = call <vscale x 1 x i8> @llvm.lround.nxv1i8.nxv1f16(<vscale x 1 x half> %values)
  ret <vscale x 1 x i8> %result
}'''
    with font(tmp_path,bitcode(source),optimize=True) as machine:
        assert machine.invoke(0x3800,0xba00)==(1,255)
        assert machine.invoke(0x4100,0xbe00)==(3,254)


@pytest.mark.parametrize('binary',[False,True])
def test_scalable_constrained_arithmetic_rounding_and_casts(binary,tmp_path):
    half,wide,mask,ints = (f'<vscale x 1 x {t}>' for t in ('half','float','i1','i8'))
    raw = '<vscale x 1 x i16>'
    aggregate = f'{{{ints}, {mask}, i32}}'
    name = '@llvm.experimental.constrained.'
    source = f'''target triple = "x86_64-unknown-linux-gnu"
declare {wide} {name}fpext.nxv1f32.nxv1f16({half}, metadata)
declare {wide} {name}fadd.nxv1f32({wide}, {wide}, metadata, metadata)
declare {half} {name}fptrunc.nxv1f16.nxv1f32({wide}, metadata, metadata)
declare {half} {name}rint.nxv1f16({half}, metadata, metadata)
declare {mask} {name}fcmps.nxv1f16({half}, {half}, metadata, metadata)
declare {ints} {name}fptosi.nxv1i8.nxv1f16({half}, metadata)
declare i32 @fetestexcept(i32)
define {aggregate} @compute({raw} %bits) strictfp vscale_range(2) {{
  %value = bitcast {raw} %bits to {half}
  %widened = call {wide} {name}fpext.nxv1f32.nxv1f16({half} %value, metadata !"fpexcept.ignore") strictfp
  %sum = call {wide} {name}fadd.nxv1f32({wide} %widened, {wide} splat (float 0.25),
      metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %narrowed = call {half} {name}fptrunc.nxv1f16.nxv1f32({wide} %sum,
      metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %rounded = call {half} {name}rint.nxv1f16({half} %narrowed,
      metadata !"round.tonearest", metadata !"fpexcept.strict") strictfp
  %positive = call {mask} {name}fcmps.nxv1f16({half} %rounded, {half} zeroinitializer,
      metadata !"ogt", metadata !"fpexcept.strict") strictfp
  %integers = call {ints} {name}fptosi.nxv1i8.nxv1f16({half} %rounded, metadata !"fpexcept.strict") strictfp
  %safe = freeze {ints} %integers
  %flags = call i32 @fetestexcept(i32 33) strictfp
  %first = insertvalue {aggregate} poison, {ints} %safe, 0
  %second = insertvalue {aggregate} %first, {mask} %positive, 1
  %result = insertvalue {aggregate} %second, i32 %flags, 2
  ret {aggregate} %result
}}'''
    with font(tmp_path,bitcode(source) if binary else source,optimize=binary) as machine:
        assert machine.invoke(0x3c00,0xbf00)==(1,254,1,0,32)
        assert machine.invoke(0xb400,0x3a00)==(0,1,0,1,0)
        assert machine.invoke(0x7c01,0xb400)==(0,0,0,0,1)


def test_scalable_constrained_integer_to_half_rounds_each_lane(tmp_path):
    half,raw = '<vscale x 1 x half>','<vscale x 1 x i16>'
    aggregate = f'{{{raw}, {raw}}}'
    name = '@llvm.experimental.constrained.'
    source = f'''declare {half} {name}sitofp.nxv1f16.nxv1i16({raw}, metadata, metadata)
declare {half} {name}uitofp.nxv1f16.nxv1i16({raw}, metadata, metadata)
define {aggregate} @compute({raw} %input) strictfp vscale_range(2) {{
  %signed = call {half} {name}sitofp.nxv1f16.nxv1i16({raw} %input,
      metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %unsigned = call {half} {name}uitofp.nxv1f16.nxv1i16({raw} %input,
      metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %signed_bits = bitcast {half} %signed to {raw}
  %unsigned_bits = bitcast {half} %unsigned to {raw}
  %first = insertvalue {aggregate} poison, {raw} %signed_bits, 0
  %result = insertvalue {aggregate} %first, {raw} %unsigned_bits, 1
  ret {aggregate} %result
}}'''
    with font(tmp_path,bitcode(source),optimize=True) as machine:
        assert machine.invoke(2049,(-2049)&0xffff)==tuple(
            float_bits(value,16) for value in (2048,-2050,2050,63488))
        assert machine.invoke(0,65535)==(0,0xbc00,0,0x7c00)


def test_scalable_floating_reduction_checks_entry_scale_and_lane_budget():
    source = '''declare half @llvm.vector.reduce.fadd.nxv4f16(half, <vscale x 4 x half>)
define i16 @compute() {
  %sum = call half @llvm.vector.reduce.fadd.nxv4f16(half 0.0, <vscale x 4 x half> zeroinitializer)
  %bits = bitcast half %sum to i16
  ret i16 %bits
}'''
    with pytest.raises(LLVMError,match='exact entry vscale_range'):
        compile_ir(source)
    with pytest.raises(ResourceLimit,match='16 lanes'):
        compile_ir(source.replace('define i16 @compute() {','define i16 @compute() vscale_range(8) {'))
