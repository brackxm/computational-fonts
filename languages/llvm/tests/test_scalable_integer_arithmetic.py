# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Fixed-point arithmetic, carry-less multiplication, comparisons, and SSA identities."""

from itertools import product

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_fixed import OPS, arithmetic, source as fixed_source
from test_llvm import LLVMError, ResourceLimit, WasmTrap, compile_ir, evaluate, font


@pytest.mark.parametrize('op',OPS)
def test_scalable_fixed_point_uses_each_scaled_lane(op,tmp_path):
    source = fixed_source(op,lanes=1).replace('<1 x ','<vscale x 1 x ').replace('.v1i8','.nxv1i8')
    source = source.replace('%b){','%b) vscale_range(2) {')
    with font(tmp_path,bitcode(source)) as machine:
        for a,b in [((7,255),(16,8)),((13,242),(11,8))]:
            expected = tuple(arithmetic(op,x,y,8,3)[0] for x,y in zip(a,b))
            assert machine.invoke(*a,*b)==expected
        a,b = 7,1 if 'div' in op else 127
        if '.sat' in op:
            expected = arithmetic(op,a,b,8,3)[0],arithmetic(op,127,b,8,3)[0]
            assert machine.invoke(a,127,b,b)==expected
        else:
            with pytest.raises(WasmTrap,match='undefined_behavior'):
                machine.invoke(a,127,b,b)
        if 'div' in op:
            with pytest.raises(WasmTrap,match='undefined_behavior'):
                machine.invoke(8,19,8,0)


def test_fixed_point_enforces_the_scale_contract(tmp_path):
    source = fixed_source('umul.fix.sat').replace('i32 3)','i32 range(i32 4, 5) 3)')
    if llvm.llvm_version_info>=(21,):
        with pytest.raises(LLVMError,match='immarg value 3 out of range'):
            compile_ir(source)
        return
    with font(tmp_path,source) as machine:
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(13,11)


@pytest.mark.parametrize('op',['scmp','ucmp'])
def test_scalable_threeway_preserves_signedness_width_and_lane_poison(op,tmp_path):
    vector,result = '<vscale x 2 x i8>','<vscale x 2 x i3>'
    name = f'@llvm.{op}.nxv2i3.nxv2i8'
    source = f'''declare {result} {name}({vector}, {vector})
define {result} @compute({vector} %a, {vector} %b, i1 %poison_high) vscale_range(2) {{
  %poisoned = insertelement {vector} %b, i8 poison, i32 3
  %right = select i1 %poison_high, {vector} %poisoned, {vector} %b
  %compared = call {result} {name}({vector} %a, {vector} %right)
  %defined = freeze {result} %compared
  ret {result} %defined
}}'''
    initial = 7 if op=='scmp' else 1
    with font(tmp_path,bitcode(source)) as machine:
        args = (255,4,0,2,1,4,1,0)
        assert machine.invoke(*args,0)==(initial,0,7,1)
        assert machine.invoke(*args,1)==(initial,0,7,0)
    with pytest.raises(LLVMError,match='exact entry vscale_range'):
        compile_ir(source.replace(' vscale_range(2)',''))
    with pytest.raises(ResourceLimit,match='16 lanes'):
        compile_ir(source.replace('vscale_range(2)','vscale_range(16)'))


@pytest.mark.parametrize('binary',[False,True])
def test_ssa_copy_preserves_floating_payload_and_aggregate_poison(binary,tmp_path):
    half = '<vscale x 1 x half>'
    raw = '<vscale x 1 x i16>'
    aggregate = '{ i16, [2 x i16] }'
    source = f'''declare {half} @llvm.ssa.copy.nxv1f16({half})
declare {aggregate} @llvm.ssa.copy.sl_i16a2i16s({aggregate})
define {{ {raw}, i16 }} @compute({raw} %input, i16 %field, i1 %index) vscale_range(2) {{
  %values = bitcast {raw} %input to {half}
  %float_copy = call {half} @llvm.ssa.copy.nxv1f16({half} %values)
  %payload = bitcast {half} %float_copy to {raw}
  %a = insertvalue {aggregate} poison, i16 %field, 1, 0
  %b = call {aggregate} @llvm.ssa.copy.sl_i16a2i16s({aggregate} %a)
  %defined = extractvalue {aggregate} %b, 1, 0
  %poison = extractvalue {aggregate} %b, 1, 1
  %field_copy = select i1 %index, i16 %poison, i16 %defined
  %first = insertvalue {{ {raw}, i16 }} poison, {raw} %payload, 0
  %result = insertvalue {{ {raw}, i16 }} %first, i16 %field_copy, 1
  ret {{ {raw}, i16 }} %result
}}'''
    with font(tmp_path,bitcode(source) if binary else source,optimize=binary) as machine:
        assert machine.invoke(0x7c01,0x8000,42,0)==(0x7c01,0x8000,42)
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(0x7c01,0x8000,42,1)


def carryless_product(a,b,width):
    value = 0
    while b:
        bit = b & -b
        value ^= a << (bit.bit_length()-1)
        b ^= bit
    return value & ((1<<width)-1)


def clmul_source(width):
    typ = f'i{width}'
    return f'''declare {typ} @llvm.clmul.{typ}({typ}, {typ})
define {typ} @compute({typ} %a, {typ} %b) {{
  %result = call {typ} @llvm.clmul.{typ}({typ} %a, {typ} %b)
  ret {typ} %result
}}'''


def test_clmul_is_exhaustive_for_i4(tmp_path):
    with font(tmp_path,clmul_source(4),optimize=True) as machine:
        for a,b in product(range(16),repeat=2):
            assert machine.invoke(a,b)==carryless_product(a,b,4)


def test_clmul_checks_its_signature_before_optimization():
    source = clmul_source(8).replace('i8, i8)', 'i8)').replace('i8 %a, i8 %b)', 'i8 %a)')
    with pytest.raises(LLVMError,match='clmul|intrinsic'):
        compile_ir(source,optimize=True)


def test_clmul_truncates_a_wide_product():
    program = compile_ir(bitcode(clmul_source(128)))
    limbs = (0xbabababadadadada,0x8000000000000001,0x8080808080808080,0xfff123456789fedc)
    a,b = (lo|(hi<<64) for lo,hi in (limbs[:2],limbs[2:]))
    expected = carryless_product(a,b,128)
    assert evaluate(program,limbs)==((expected&0xffffffffffffffff,expected>>64),set())


@pytest.mark.parametrize('scalable',[False,True])
def test_clmul_vector_lanes_keep_poison_local(scalable,tmp_path):
    vector = '<vscale x 2 x i8>' if scalable else '<4 x i8>'
    overload = 'nxv2i8' if scalable else 'v4i8'
    scale = ' vscale_range(2)' if scalable else ''
    source = f'''declare {vector} @llvm.clmul.{overload}({vector}, {vector})
define {vector} @compute({vector} %a, {vector} %b, i1 %poison_high){scale} {{
  %poisoned = insertelement {vector} %b, i8 poison, i32 3
  %right = select i1 %poison_high, {vector} %poisoned, {vector} %b
  %result = call {vector} @llvm.clmul.{overload}({vector} %a, {vector} %right)
  %defined = freeze {vector} %result
  ret {vector} %defined
}}'''
    a,b = (0x23,5,0xff,0x80),(0x45,6,0x12,0xff)
    expected = tuple(carryless_product(x,y,8) for x,y in zip(a,b))
    with font(tmp_path,bitcode(source)) as machine:
        assert machine.invoke(*a,*b,0)==expected
        assert machine.invoke(*a,*b,1)==(*expected[:3],0)
