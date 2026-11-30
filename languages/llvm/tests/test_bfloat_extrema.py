# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Bfloat extrema, reductions and canonicalization through LLVM's normal entry points."""

import pytest

from test_llvm import HERE, compile_ir, evaluate, font


@pytest.mark.parametrize('extension',['ll','bc'])
def test_bfloat_extrema_and_reduction_fixture(tmp_path,extension):
    example = HERE/'examples'/f'bfloat-extrema.{extension}'
    with font(tmp_path,example,function='compute',optimize=True) as machine:
        assert machine.invoke(0x8000,0)==(0x8000,0,0x8000)
        assert machine.invoke(0xff81,0x7c00)==(0x7fc0,0x7c00,0xffc1)
        assert machine.invoke(0x7c00,0x7f80)==(0x7c00,0x7f80,0x7c00)
    with font(tmp_path,example,function='reductions') as machine:
        assert machine.invoke(0x3b80,0xbf80,1,1,2)==(0,0x3b80,0x3b80)
        assert machine.invoke(0x3b80,0x7f81,0,1,1)==(0x7fc0,0x7fc0,0x8000)
        assert machine.invoke(0x8000,0,0,1,2)==(0x3f80,0,0)
    with font(tmp_path,example,function='atomic_minimum') as machine:
        assert machine.invoke(0xff81,0x3f80)==(0xff81,0x3f80)
        assert machine.invoke(0,0x8000)==(0,0x8000)


@pytest.mark.parametrize('operation,zero,nan_value',[
    ('minnum',0x8000,0x7c00),('maxnum',0,0x7c00),('minimum',0x8000,0x7fc0),
    ('maximum',0,0x7fc0),('minimumnum',0x8000,0x7c00),('maximumnum',0,0x7c00),
])
def test_bfloat_minmax_signed_zero_and_nan_rules(operation,zero,nan_value):
    name = f'llvm.{operation}.bf16'
    source = f'''
    declare bfloat @{name}(bfloat, bfloat)
    define i16 @compute(i16 %x, i16 %y) {{
      %a = bitcast i16 %x to bfloat
      %b = bitcast i16 %y to bfloat
      %r = call bfloat @{name}(bfloat %a, bfloat %b)
      %out = bitcast bfloat %r to i16
      ret i16 %out
    }}'''
    program = compile_ir(source)
    for values,result in (((0,0x8000),zero),((0x8000,0),zero),((0x7fc1,0x7c00),nan_value),
                          ((0x7c00,0xff81),nan_value),((0x7fc0,0xff81),0x7fc0)):
        assert evaluate(program,values)==((result,),set())


def test_constrained_bfloat_minnum_reports_signaling_nan():
    source = '''
    target triple = "x86_64-unknown-linux-gnu"
    declare bfloat @llvm.experimental.constrained.minnum.bf16(bfloat, bfloat, metadata)
    declare i32 @fetestexcept(i32)
    define {i16,i32} @compute(i16 %x) strictfp {
      %value = bitcast i16 %x to bfloat
      %min = call bfloat @llvm.experimental.constrained.minnum.bf16(
          bfloat %value, bfloat 1.0, metadata !"fpexcept.strict") strictfp
      %raw = bitcast bfloat %min to i16
      %flags = call i32 @fetestexcept(i32 -1)
      %r0 = insertvalue {i16,i32} poison, i16 %raw, 0
      %out = insertvalue {i16,i32} %r0, i32 %flags, 1
      ret {i16,i32} %out
    }'''
    program = compile_ir(source)
    assert evaluate(program,(0x7fc1,))==((0x3f80,0),set())
    assert evaluate(program,(0x7f81,))==((0x7fc0,1),set())
    assert evaluate(program,(0x8001,))==((0x8001,0),set())


def test_bfloat_canonicalize_keeps_nan_sign_and_uses_generic_denormals():
    source = '''
    declare bfloat @llvm.canonicalize.bf16(bfloat)
    define i16 @compute(i16 %bits) "denormal-fp-math"="preserve-sign,ieee" "denormal-fp-math-f32"="ieee" {
      %in = bitcast i16 %bits to bfloat
      %canonical = call bfloat @llvm.canonicalize.bf16(bfloat %in)
      %out = bitcast bfloat %canonical to i16
      ret i16 %out
    }'''
    program = compile_ir(source)
    for before,after in ((0xff85,0xffc5),(0x7f80,0x7f80),(0x8001,0x8000),(0x0080,0x0080)):
        assert evaluate(program,(before,))==((after,),set())


def test_predicated_bfloat_reduction_can_skip_poison_and_preserve_seed():
    source = '''
    declare bfloat @llvm.vp.reduce.fmul.v2bf16(bfloat, <2 x bfloat>, <2 x i1>, i32)
    define i16 @compute(i16 %seed, i16 %bits, <2 x i1> %mask, i32 %evl) {
      %start = bitcast i16 %seed to bfloat
      %value = bitcast i16 %bits to bfloat
      %vector = insertelement <2 x bfloat> poison, bfloat %value, i32 0
      %product = call bfloat @llvm.vp.reduce.fmul.v2bf16(bfloat %start, <2 x bfloat> %vector, <2 x i1> %mask, i32 %evl)
      %out = bitcast bfloat %product to i16
      ret i16 %out
    }'''
    program = compile_ir(source)
    assert evaluate(program,(0xff81,0x4000,1,1,0))==((0xff81,),set())
    assert evaluate(program,(0x4000,0x4000,1,1,1))==((0x4080,),set())
    assert evaluate(program,(0x4000,0x4000,1,0,2))==((0x4080,),set())
    assert 'trap.poison_result' in evaluate(program,(0x4000,0x4000,1,1,2))[1]
