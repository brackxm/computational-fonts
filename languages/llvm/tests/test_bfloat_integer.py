# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Ordinary, constrained, saturating, and predicated bfloat integer casts."""

import pytest

from test_llvm import HERE, WasmTrap, compile_ir, evaluate, font


@pytest.mark.parametrize('extension',['ll','bc'])
def test_bfloat_integer_text_and_native_bitcode(tmp_path,extension):
    source = HERE/'examples'/f'bfloat-integer.{extension}'
    with font(tmp_path,source,function='compute',optimize=True) as machine:
        assert machine.invoke(0x7f80,257)==(127,255,0x4380,0x4380)
        assert machine.invoke(0xc300,(1<<32)-257)==(128,0,0xc380,0x4f80)
        assert machine.invoke(0x7f81,3)==(0,0,0x4040,0x4040)
    with font(tmp_path,source,function='directed') as machine:
        assert machine.invoke(257)==258
        assert machine.invoke((1<<32)-257)==(1<<32)-256
    with font(tmp_path,source,function='predicated') as machine:
        assert machine.invoke(3,259,1,1,2,1)==260
        assert machine.invoke(3,0xffffffff,1,1,2,0)==3
        for controls in ((1,1,2,1),(1,0,2,1),(1,1,1,1)):
            with pytest.raises(WasmTrap,match='poison_result'):
                machine.invoke(3,0xffffffff,*controls)
    with font(tmp_path,source,function='rounding') as machine:
        assert machine.invoke(0x3f00)==(0,1)
        assert machine.invoke(0xbf00)==(0x8000,0)
        assert machine.invoke(0x3fc0)==(0x4000,2)
    with font(tmp_path,source,function='predicated_round') as machine:
        assert machine.invoke(0xbf00,0x0001,1,1,2,0)==0xbf80
        assert machine.invoke(0xbf00,0x0001,1,1,2,1)==0
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(0xbf00,0x0001,1,1,1,1)


@pytest.mark.parametrize('op,cases',[
    ('fptosi',[(0xbf7f,0),(0x42ff,127),(0xc300,128),(0x4300,None),(0xc301,None)]),
    ('fptoui',[(0xbf7f,0),(0xbf80,None),(0x437f,255),(0x4380,None)]),
])
def test_bfloat_to_integer_truncates_before_checking_range(op,cases):
    source = f'''
    define i8 @compute(i16 %bits) {{
      %value = bitcast i16 %bits to bfloat
      %result = {op} bfloat %value to i8
      ret i8 %result
    }}'''
    program = compile_ir(source)
    for bits,expected in [*cases,(0x7f80,None),(0x7f81,None),(0xffc0,None)]:
        actual,flags = evaluate(program,(bits,))
        if expected is None:
            assert flags=={'trap.poison_result'}
        else:
            assert (actual,flags)==((expected,),set())


@pytest.mark.parametrize('signed',[False,True])
def test_bfloat_vector_saturation_clamps_only_defined_lanes(signed,tmp_path):
    op = 'fptosi' if signed else 'fptoui'
    intrinsic = f'llvm.{op}.sat.v2i9.v2bf16'
    source = f'''
    declare <2 x i9> @{intrinsic}(<2 x bfloat>)
    define i9 @compute(i16 %bits, i1 %lane) {{
      %value = bitcast i16 %bits to bfloat
      %pair = insertelement <2 x bfloat> poison, bfloat %value, i32 0
      %ints = call <2 x i9> @{intrinsic}(<2 x bfloat> %pair)
      %result = extractelement <2 x i9> %ints, i1 %lane
      ret i9 %result
    }}'''
    with font(tmp_path,source) as machine:
        assert machine.invoke(0x7f80,0)==(255 if signed else 511)
        assert machine.invoke(0xff80,0)==(256 if signed else 0)
        assert machine.invoke(0xff81,0)==0
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(0x7f80,1)


def wide_words(value,width):
    return tuple((value>>offset)&((1<<64)-1) for offset in range(0,width,64))


@pytest.mark.parametrize('width',[128,256])
def test_bfloat_wide_integer_boundaries(width):
    source = f'''
    define i16 @unsigned(i{width} %value) {{
      %float = uitofp i{width} %value to bfloat
      %result = bitcast bfloat %float to i16
      ret i16 %result
    }}
    define i{width} @signed(i16 %bits) {{
      %float = bitcast i16 %bits to bfloat
      %result = fptosi bfloat %float to i{width}
      ret i{width} %result
    }}'''
    maximum = (1<<128)-(1<<120)
    nearest_overflow = maximum+(1<<119)
    unsigned = compile_ir(source,function='unsigned')
    signed = compile_ir(source,function='signed')
    for value,expected in ((maximum,0x7f7f),(nearest_overflow-1,0x7f7f),(nearest_overflow,0x7f80)):
        assert evaluate(unsigned,wide_words(value,width))==((expected,),set())
    if width==256:
        assert evaluate(unsigned,wide_words(1<<128,width))==((0x7f80,),set())
        assert evaluate(signed,(0x7f7f,))==(wide_words(maximum,width),set())
    else:
        assert 'trap.poison_result' in evaluate(signed,(0x7f7f,))[1]
    assert evaluate(signed,(0xff00,))==(wide_words(-(1<<127),width),set())


@pytest.mark.parametrize('mode,positive,negative',[
    ('tonearest',0x4380,0xc380), ('tonearestaway',0x4381,0xc381),
    ('towardzero',0x4380,0xc380), ('upward',0x4381,0xc380), ('downward',0x4380,0xc381),
])
def test_constrained_integer_to_bfloat_obeys_rounding_and_inexact(mode,positive,negative):
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare bfloat @llvm.experimental.constrained.sitofp.bf16.i17(i17, metadata, metadata)
    declare i32 @fetestexcept(i32)
    define {{i16,i32}} @compute(i17 %value) strictfp {{
      %float = call bfloat @llvm.experimental.constrained.sitofp.bf16.i17(
          i17 %value, metadata !"round.{mode}", metadata !"fpexcept.strict") strictfp
      %bits = bitcast bfloat %float to i16
      %flags = call i32 @fetestexcept(i32 -1)
      %a = insertvalue {{i16,i32}} poison, i16 %bits, 0
      %out = insertvalue {{i16,i32}} %a, i32 %flags, 1
      ret {{i16,i32}} %out
    }}'''
    program = compile_ir(source)
    assert evaluate(program,(257,))==((positive,32),set())
    assert evaluate(program,((1<<17)-257,))==((negative,32),set())
    assert evaluate(program,(256,))==((0x4380,0),set())


def test_constrained_bfloat_integer_input_modes_distinguish_subnormals():
    source = '''
    target triple = "x86_64-unknown-linux-gnu"
    declare i32 @llvm.experimental.constrained.fptosi.i32.bf16(bfloat, metadata)
    declare i32 @fetestexcept(i32)
    define i32 @compute(i16 %bits) strictfp "denormal-fp-math"="ieee,preserve-sign" {
      %value = bitcast i16 %bits to bfloat
      %out = call i32 @llvm.experimental.constrained.fptosi.i32.bf16(
          bfloat %value, metadata !"fpexcept.strict") strictfp
      %flags = call i32 @fetestexcept(i32 -1)
      ret i32 %flags
    }'''
    program = compile_ir(source)
    for bits,flags in ((1,0),(0x0080,32),(0x7c00,1),(0x7f80,1),(0x7f81,1),(0x8000,0)):
        assert evaluate(program,(bits,))==((flags,),set())
    ieee = compile_ir(source.replace('ieee,preserve-sign','ieee'))
    assert evaluate(ieee,(1,))==((32,),set())


def test_bfloat_integer_to_float_contract_uses_the_result_format():
    source = '''
    define i16 @compute(i128 %input) {
      %float = uitofp ninf i128 %input to bfloat
      %bits = bitcast bfloat %float to i16
      ret i16 %bits
    }'''
    program = compile_ir(source)
    assert evaluate(program,wide_words(1<<121,128))==((0x7c00,),set())
    assert 'trap.poison_result' in evaluate(program,wide_words((1<<128)-1,128))[1]
    nonnegative = compile_ir(source.replace('uitofp ninf','uitofp nneg'))
    assert 'trap.poison_result' in evaluate(nonnegative,wide_words(1<<127,128))[1]


@pytest.mark.parametrize('operation,positive_tie,negative_tie,positive_sub,negative_sub',[
    ('floor',0,0xbf80,0,0xbf80), ('ceil',0x3f80,0x8000,0x3f80,0x8000),
    ('trunc',0,0x8000,0,0x8000), ('round',0x3f80,0xbf80,0,0x8000),
    ('roundeven',0,0x8000,0,0x8000), ('rint',0,0x8000,0,0x8000),
    ('nearbyint',0,0x8000,0,0x8000),
])
def test_bfloat_rounding_distinguishes_ties_and_subnormals(
        operation,positive_tie,negative_tie,positive_sub,negative_sub):
    name = f'llvm.{operation}.bf16'
    source = f'''
    declare bfloat @{name}(bfloat)
    define i16 @compute(i16 %bits) {{
      %value = bitcast i16 %bits to bfloat
      %r = call bfloat @{name}(bfloat %value)
      %result = bitcast bfloat %r to i16
      ret i16 %result
    }}'''
    program = compile_ir(source)
    for bits,expected in (
        (0x3f00,positive_tie), (0xbf00,negative_tie), (1,positive_sub), (0x8001,negative_sub),
        (0x7f80,0x7f80), (0x7c00,0x7c00), (0x7f81,0x7fc0), (0x8000,0x8000),
    ):
        assert evaluate(program,(bits,))==((expected,),set())


@pytest.mark.parametrize('operation,expected',[('rint',32),('nearbyint',0)])
def test_constrained_bfloat_integral_rounding_reports_flags(operation,expected):
    name = f'llvm.experimental.constrained.{operation}.bf16'
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare bfloat @{name}(bfloat, metadata, metadata)
    declare i32 @fetestexcept(i32)
    define {{i16, i32}} @compute(i16 %bits) strictfp {{
      %value = bitcast i16 %bits to bfloat
      %rounded = call bfloat @{name}(bfloat %value, metadata !"round.downward",
          metadata !"fpexcept.strict") strictfp
      %raw = bitcast bfloat %rounded to i16
      %flags = call i32 @fetestexcept(i32 -1)
      %a = insertvalue {{i16, i32}} poison, i16 %raw, 0
      %out = insertvalue {{i16, i32}} %a, i32 %flags, 1
      ret {{i16, i32}} %out
    }}'''
    program = compile_ir(source)
    assert evaluate(program,(0x8001,))==((0xbf80,expected),set())
    assert evaluate(program,(0x7f81,))==((0x7fc0,1),set())
    assert evaluate(program,(0x7c00,))==((0x7c00,0),set())


def test_bfloat_integral_rounding_proves_exact_integer_roundtrips():
    source = '''
    declare i8 @llvm.experimental.constrained.lrint.i8.bf16(bfloat, metadata, metadata)
    define i8 @compute(i8 %value) strictfp "denormal-fp-math"="ieee,dynamic" {
      %float = call bfloat @llvm.experimental.constrained.sitofp.bf16.i8(
          i8 %value, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %out = call i8 @llvm.experimental.constrained.lrint.i8.bf16(
          bfloat %float, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      ret i8 %out
    }
    declare bfloat @llvm.experimental.constrained.sitofp.bf16.i8(i8, metadata, metadata)'''
    program = compile_ir(source)
    for bits in (0,1,127,128,255):
        assert evaluate(program,(bits,))==((bits,),set())


def test_vp_bfloat_round_to_integer_checks_range_after_rounding():
    source = '''
    declare <2 x i8> @llvm.vp.llrint.v2i8.v2bf16(<2 x bfloat>, <2 x i1>, i32)
    define i8 @compute(<2 x i16> %bits, i1 %lane, i32 %evl) {
      %value = bitcast <2 x i16> %bits to <2 x bfloat>
      %out = call <2 x i8> @llvm.vp.llrint.v2i8.v2bf16(<2 x bfloat> %value, <2 x i1> <i1 true, i1 true>, i32 %evl)
      %result = extractelement <2 x i8> %out, i1 %lane
      ret i8 %result
    }'''
    program = compile_ir(source)
    # -127.5 rounds to the signed minimum. +127.5 rounds outside i8.
    assert evaluate(program,(0xc2ff,0x42ff,0,2))==((128,),set())
    assert evaluate(program,(0xc2ff,0x42ff,1,2))==((0,),set())
    assert 'trap.poison_result' in evaluate(program,(0xc2ff,0x42ff,1,1))[1]
