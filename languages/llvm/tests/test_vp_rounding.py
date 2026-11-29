# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Integral rounding on enabled fixed and scalable floating-point lanes."""

import pytest

from test_bits_hints import bitcode
from test_floating_integer import float_bits
from test_llvm import LLVMError, WasmTrap, compile_ir, font


def rounding_source(op,width,scalable,*,result_width=None,attributes=''):
    element = {16:'half',32:'float',64:'double'}[width]
    over,count = ('nxv1','vscale x 1') if scalable else ('v2','2')
    floating,mask,raw = (f'<{count} x {typ}>' for typ in (element,'i1',f'i{width}'))
    result_type = f'<{count} x i{result_width}>' if result_width else floating
    result_mangle = f'{over}i{result_width}.' if result_width else ''
    name = f'llvm.vp.{op}.{result_mangle}{over}f{width}'
    scalar = f'i{result_width or width}'
    scope = 'vscale_range(2) ' if scalable else ''
    cast = '' if result_width else f'  %payload = bitcast {floating} %result to {raw}'
    output = '%result' if result_width else '%payload'
    carrier = result_type if result_width else raw
    source = f'''declare {result_type} @{name}({floating}, {mask}, i32)
define {scalar} @compute({raw} %bits, {mask} %mask, i32 %evl, i1 %lane) {scope}{attributes} {{
  %input = bitcast {raw} %bits to {floating}
  %result = call {result_type} @{name}({floating} %input, {mask} %mask, i32 %evl)
{cast}
  %selected = extractelement {carrier} {output}, i1 %lane
  ret {scalar} %selected
}}'''
    return name,source


@pytest.mark.parametrize('op,width,first,second',[
    ('ceil',16,3,-1),
    ('floor',32,2,-2),
    ('rint',64,2,-2),
    ('nearbyint',16,2,-2),
    ('round',32,3,-2),
    ('roundeven',64,2,-2),
    ('roundtozero',16,2,-1),
])
@pytest.mark.parametrize('scalable',[False,True])
def test_vp_integral_rounding_observes_only_enabled_lanes(op,width,first,second,scalable,tmp_path):
    name,source = rounding_source(op,width,scalable)
    inputs = float_bits(2.5,width),float_bits(-1.5,width)
    with font(tmp_path,bitcode(source) if scalable else source,optimize=True) as machine:
        assert machine.manifest['vp_intrinsics']==[name]
        assert machine.invoke(*inputs,1,1,2,0)==float_bits(first,width)
        assert machine.invoke(*inputs,1,1,2,1)==float_bits(second,width)
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(*inputs,1,0,2,1)
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(*inputs,1,1,1,1)
        with pytest.raises(WasmTrap,match='undefined_behavior'):
            machine.invoke(*inputs,1,1,3,0)


@pytest.mark.parametrize('op,width,result_width',[('lrint',16,8),('llrint',64,33),('llrint',32,128)])
@pytest.mark.parametrize('scalable',[False,True])
def test_vp_rounding_to_signed_integer_width(op,width,result_width,scalable,tmp_path):
    _,source = rounding_source(op,width,scalable,result_width=result_width)
    inputs = float_bits(2.5,width),float_bits(-1.5,width)
    negative = (1<<result_width)-2
    expected = (negative&0xffffffffffffffff,negative>>64) if result_width>64 else negative
    with font(tmp_path,bitcode(source),optimize=True) as machine:
        assert machine.invoke(*inputs,1,1,2,0)==((2,0) if result_width>64 else 2)
        assert machine.invoke(*inputs,1,1,2,1)==expected
        assert machine.invoke(float_bits(float('inf'),width),inputs[1],1,1,2,0)==(
            (0,0) if result_width>64 else 0)
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(*inputs,0,1,2,0)
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(*inputs,1,1,1,1)


def test_vp_rounding_uses_static_input_denormals_and_preserves_zero_sign(tmp_path):
    _,source = rounding_source('floor',16,True,attributes='"denormal-fp-math"="ieee,preserve-sign"')
    with font(tmp_path,source) as machine:
        assert machine.invoke(0x8001,0x8000,1,1,2,0)==0x8000
        assert machine.invoke(0x8001,0x8000,1,1,2,1)==0x8000
    with font(tmp_path,source.replace('ieee,preserve-sign','ieee,ieee')) as machine:
        assert machine.invoke(0x8001,0x8000,1,1,2,0)==0xbc00
        assert machine.invoke(0x8001,0x8000,1,1,2,1)==0x8000


@pytest.mark.parametrize('op,result_width',[('floor',None),('lrint',32)])
def test_vp_rounding_rejects_strictfp(op,result_width):
    _,source = rounding_source(op,32,False,result_width=result_width,attributes='strictfp')
    with pytest.raises(LLVMError,match='strictfp VP'):
        compile_ir(source,optimize=True)
