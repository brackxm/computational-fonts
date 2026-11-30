# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Bfloat exponent handling through the circuit and font execution paths."""

import pytest

from test_llvm import HERE, compile_ir, evaluate, font


@pytest.mark.parametrize('extension',['ll','bc'])
def test_bfloat_exponent_fixture(tmp_path,extension):
    source = HERE/'examples'/f'bfloat-exponents.{extension}'
    with font(tmp_path,source,function='decompose',optimize=True) as machine:
        assert machine.invoke(0xc0b0)==(0xbf30,3)
        assert machine.invoke(0x0001)==(0x3f00,(-132)&0xffff)
        assert machine.invoke(0x7f7f)==(0x3f7f,128)
        assert machine.invoke(0x8000)==(0x8000,0)
        assert machine.invoke(0xff81)==(0xffc1,0)
    with font(tmp_path,source,function='rescale') as machine:
        assert machine.invoke(0x0001,0x8001,7,0xffff)==(0x0080,0x8000)
        assert machine.invoke(0x7f7f,0xff81,0x7fff,0x8000)==(0x7f80,0xff81)
    with font(tmp_path,source,function='rescale_down') as machine:
        assert machine.invoke(0x8001,0xffffffff)==0x8001
        assert machine.invoke(0x0001,0xffffffff)==0


@pytest.mark.parametrize('rounding,positive,negative',[
    ('tonearest',0,0x8000), ('tonearestaway',1,0x8001),
    ('upward',1,0x8000), ('downward',0,0x8001), ('towardzero',0,0x8000),
])
def test_constrained_bfloat_ldexp_rounding_and_exceptions(rounding,positive,negative):
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare bfloat @llvm.experimental.constrained.ldexp.bf16.i32(bfloat, i32, metadata, metadata)
    declare i32 @fetestexcept(i32)
    define {{i16, i32}} @compute(i16 %raw, i32 %power) strictfp {{
      %value = bitcast i16 %raw to bfloat
      %scaled = call bfloat @llvm.experimental.constrained.ldexp.bf16.i32(
          bfloat %value, i32 %power, metadata !"round.{rounding}", metadata !"fpexcept.strict") strictfp
      %bits = bitcast bfloat %scaled to i16
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i16, i32}} poison, i16 %bits, 0
      %result = insertvalue {{i16, i32}} %first, i32 %flags, 1
      ret {{i16, i32}} %result
    }}'''
    program = compile_ir(source)
    assert evaluate(program,(1,0xffffffff))==((positive,0x30),set())
    assert evaluate(program,(0x8001,0xffffffff))==((negative,0x30),set())
    assert evaluate(program,(2,0xffffffff))==((1,0),set())
    overflow = 0x7f7f if rounding in ('downward','towardzero') else 0x7f80
    assert evaluate(program,(0x7f7f,1))==((overflow,0x28),set())
    assert evaluate(program,(0xff89,0x80000000))==((0xffc9,1),set())
    assert evaluate(program,(0x7fc9,0x7fffffff))==((0x7fc9,0),set())


def test_bfloat_exponent_operations_use_generic_denormal_modes():
    source = '''
    declare {bfloat, i16} @llvm.frexp.bf16.i16(bfloat)
    declare bfloat @llvm.ldexp.bf16.i16(bfloat, i16)
    define {i16, i16} @compute(i16 %raw, i16 %power)
        "denormal-fp-math"="positive-zero,preserve-sign" "denormal-fp-math-f32"="ieee" {
      %input = bitcast i16 %raw to bfloat
      %parts = call {bfloat, i16} @llvm.frexp.bf16.i16(bfloat %input)
      %fraction = extractvalue {bfloat, i16} %parts, 0
      %scaled = call bfloat @llvm.ldexp.bf16.i16(bfloat %input, i16 %power)
      %first = bitcast bfloat %fraction to i16
      %last = bitcast bfloat %scaled to i16
      %partial = insertvalue {i16, i16} poison, i16 %first, 0
      %result = insertvalue {i16, i16} %partial, i16 %last, 1
      ret {i16, i16} %result
    }'''
    program = compile_ir(source)
    assert evaluate(program,(0x8001,7))==((0x8000,0x8000),set())
    assert evaluate(program,(0x8080,0xffff))==((0xbf00,0),set())
