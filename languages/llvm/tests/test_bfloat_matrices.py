# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Matrix and strided partial reduction support for LLVM bfloat."""

import pytest

from test_llvm import HERE, WasmTrap, compile_ir, evaluate, font


@pytest.mark.parametrize('extension',['ll','bc'])
def test_bfloat_matrices_and_partial_reduction(tmp_path,extension):
    source = HERE/'examples'/f'bfloat-matrices.{extension}'
    with font(tmp_path,source,function='multiply',optimize=True) as machine:
        assert machine.invoke(0x3f80,0x4000,0x4040,0x4080,0x40a0,0x40c0,0x40e0,0x4100)==(
            0x41b8,0x4208,0x41f8,0x4238)
        assert machine.invoke(0x8000,1,0x8000,1,0x3f80,0x3f80,0x3f80,0x3f80)==(
            0x8000,2,0x8000,2)
    with font(tmp_path,source,function='store_and_transpose') as machine:
        inputs = (0xff81,0x8000,1,0x7fc5)
        assert machine.invoke(*inputs,3)==(0xff81,1,0x8000,0x7fc5,12345)
        assert machine.invoke(*inputs,2)==(0xff81,1,0x8000,0x7fc5,1)
        with pytest.raises(WasmTrap,match='undefined_behavior'):
            machine.invoke(*inputs,1)
    with font(tmp_path,source,function='sum_groups') as machine:
        assert machine.invoke(0x4380,0x4380,0x3f80,0xc380,0xc380,0x3f80)==(0,0x3f80)
        assert machine.invoke(0,0,1,0xffff,2,0)==(3,0x7fc0)


def test_scalable_bfloat_partial_reduction_respects_denormals_and_lane_poison():
    source = '''
    declare <vscale x 1 x bfloat> @llvm.vector.partial.reduce.fadd.nxv1bf16.nxv2bf16(
        <vscale x 1 x bfloat>, <vscale x 2 x bfloat>)
    define i16 @compute(<vscale x 2 x i16> %bits) vscale_range(2,2)
        "denormal-fp-math"="ieee,preserve-sign" "denormal-fp-math-f32"="ieee" {
      %values = bitcast <vscale x 2 x i16> %bits to <vscale x 2 x bfloat>
      %poisoned = insertelement <vscale x 2 x bfloat> %values, bfloat poison, i32 1
      %sum = call <vscale x 1 x bfloat> @llvm.vector.partial.reduce.fadd.nxv1bf16.nxv2bf16(
          <vscale x 1 x bfloat> zeroinitializer, <vscale x 2 x bfloat> %poisoned)
      %value = extractelement <vscale x 1 x bfloat> %sum, i32 0
      %result = bitcast bfloat %value to i16
      ret i16 %result
    }'''
    program = compile_ir(source,optimize=True)
    assert evaluate(program,(1,0,0x3f80,0))==((0x3f80,),set())
    assert evaluate(program,(0x0080,0,0x807f,0))==((0x0080,),set())
