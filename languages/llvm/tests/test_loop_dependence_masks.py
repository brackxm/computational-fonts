# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""LLVM dependence masks over the target pointer address space."""

import pytest

from test_bits_hints import bitcode
from test_llvm import LLVMError, ResourceLimit, WasmTrap, compile_ir, font


def dependence_source(op,width,scalable,element_size,*,integer_addresses=False):
    mask,overload = ('<vscale x 2 x i1>','nxv2i1') if scalable else ('<4 x i1>','v4i1')
    scale = ' vscale_range(2)' if scalable else ''
    name = f'llvm.loop.dependence.{op}.mask.{overload}'
    if integer_addresses:
        name += f'.i{width}'
        parameters = f'i{width}, i{width}, i{width}'
        arguments = f'i{width} %a, i{width} %b, i{width} {element_size}'
        casts,layout = '',''
    else:
        parameters = 'ptr, ptr, i64'
        arguments = f'ptr %left, ptr %right, i64 {element_size}'
        casts = f'  %left = inttoptr i{width} %a to ptr\n  %right = inttoptr i{width} %b to ptr'
        layout = f'target datalayout = "e-p:{width}:{width}"'
    return name,f'''{layout}
declare {mask} @{name}({parameters})
define {mask} @compute(i{width} %a, i{width} %b, i1 %freeze){scale} {{
{casts}
  %mask = call {mask} @{name}({arguments})
  %defined = freeze {mask} %mask
  %result = select i1 %freeze, {mask} %defined, {mask} %mask
  ret {mask} %result
}}'''


@pytest.mark.parametrize('op',['raw','war'])
@pytest.mark.parametrize('width',[32,64])
@pytest.mark.parametrize('scalable',[False,True])
@pytest.mark.parametrize('integer_addresses',[False,True])
def test_loop_dependence_mask_models_byte_distance_and_wrapping(op,width,scalable,integer_addresses,tmp_path):
    name,source = dependence_source(op,width,scalable,4,integer_addresses=integer_addresses)
    top = 1<<width
    pointer_model = 'opaque' if integer_addresses else 'virtual'
    with font(tmp_path,bitcode(source) if scalable else source,pointer_model=pointer_model) as machine:
        assert machine.manifest['vector_structure_intrinsics']==[name]
        for offset in (-17,-16,-15,-8,-3,-1,0,1,3,8,15,16,17):
            expected = tuple(int(offset==0 or op=='war' and offset<0 or i*4<abs(offset)) for i in range(4))
            assert machine.invoke(48,48+offset,0)==expected
        assert machine.invoke(4,top-4,0)==(1,1,1,1)
        assert machine.invoke(top-16,top-23,1)==(0,0,0,0)
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(top-4,top-6,0)


def test_loop_dependence_span_uses_widened_arithmetic(tmp_path):
    _,source = dependence_source('raw',64,True,1<<63)
    with font(tmp_path,source,pointer_model='virtual') as machine:
        assert machine.invoke(0,1<<63,1)==(0,0,0,0)
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(0,1<<63,0)


def test_loop_dependence_with_integer_addresses_uses_operand_width(tmp_path):
    _,source = dependence_source('raw',8,False,4,integer_addresses=True)
    with font(tmp_path,bitcode(source)) as machine:
        assert machine.invoke(120,125,0)==(1,1,0,0)
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(248,250,0)


def test_loop_dependence_with_integer_addresses_requires_immediate_element_size():
    _,source = dependence_source('raw',32,False,4,integer_addresses=True)
    source = source.replace('i1 %freeze)', 'i1 %freeze, i32 %stride)').replace('i32 4)', 'i32 %stride)')
    with pytest.raises(LLVMError,match='constant element size|immarg operand has non-immediate'):
        compile_ir(bitcode(source),optimize=True)


def test_loop_dependence_requires_exact_scale_and_numeric_pointers():
    source = '''declare <vscale x 2 x i1> @llvm.loop.dependence.war.mask.nxv2i1(ptr, ptr, i64)
define <vscale x 2 x i1> @compute() vscale_range(2) {
  %m = call <vscale x 2 x i1> @llvm.loop.dependence.war.mask.nxv2i1(ptr null, ptr null, i64 4)
  ret <vscale x 2 x i1> %m
}'''
    with pytest.raises(LLVMError,match="pointer_model='virtual'"):
        compile_ir(source)
    with pytest.raises(LLVMError,match='exact entry vscale_range'):
        compile_ir(source.replace(' vscale_range(2)',''),pointer_model='virtual')
    with pytest.raises(ResourceLimit,match='16 lanes'):
        compile_ir(source.replace('vscale_range(2)','vscale_range(16)'),pointer_model='virtual')
