# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""LLVM bfloat comparisons, classes, and precision conversions."""

import math
from struct import pack, unpack

import pytest

from test_llvm import HERE, WasmTrap, compile_ir, evaluate, font


@pytest.mark.parametrize('extension',['ll','bc'])
def test_bfloat_text_and_native_bitcode_execute_through_font(tmp_path,extension):
    source = HERE/'examples'/f'bfloat-numeric.{extension}'
    with font(tmp_path,source,function='compute',optimize=True) as machine:
        assert machine.invoke(0x0001,0x3f800001)==(0x3f81,0x00010000,1,0,1)
        assert machine.invoke(0x0080,1)==(0x0001,0x00800000,0,1,0)
        assert machine.invoke(0x7f81,0x7f800000)==(0x7f80,0x7fc00000,0,0,0)
    with font(tmp_path,source,function='vp_compute',optimize=True) as machine:
        assert machine.invoke(0x80010000,0x3f818000,1,1,2,0)==(0x80010000,1,1)
        assert machine.invoke(0x80010000,0x3f818000,1,1,2,1)==(0x3f820000,0,0)
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(0x80010000,0x3f818000,1,0,2,1)
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(0x80010000,0x3f818000,1,1,1,1)


def test_all_bfloat_comparison_predicates():
    predicates = 'false oeq ogt oge olt ole one ord ueq ugt uge ult ule une uno true'.split()
    cases = [
        (0x8000,0x0000,{'oeq','oge','ole','ord','ueq','uge','ule','true'}),
        (0x007f,0x0080,{'olt','ole','one','ord','ult','ule','une','true'}),
        (0x7f80,0x7c00,{'ogt','oge','one','ord','ugt','uge','une','true'}),
        (0x7f81,0x0080,{'ueq','ugt','uge','ult','ule','une','uno','true'}),
    ]
    for predicate in predicates:
        program = compile_ir(f'''
        define i1 @compute(i16 %x, i16 %y) {{
          %a = bitcast i16 %x to bfloat
          %b = bitcast i16 %y to bfloat
          %r = fcmp {predicate} bfloat %a, %b
          ret i1 %r
        }}''')
        for x,y,matched in cases:
            assert evaluate(program,(x,y))==((int(predicate in matched),),set())


def test_all_bfloat_classes():
    inputs = (0x7f81,0xffc1,0xff80,0x8080,0x807f,0x8000,0,1,0x0080,0x7f80)
    for i,expected in enumerate(inputs):
        program = compile_ir(f'''
        declare i1 @llvm.is.fpclass.bf16(bfloat, i32 immarg)
        define i1 @compute(i16 %bits) {{
          %value = bitcast i16 %bits to bfloat
          %r = call i1 @llvm.is.fpclass.bf16(bfloat %value, i32 {1<<i})
          ret i1 %r
        }}''')
        for bits in inputs:
            assert evaluate(program,(bits,))==((int(bits==expected),),set())


@pytest.mark.parametrize('contract',['argument','call-argument','call-result','definition-result'])
def test_bfloat_nofpclass_uses_bfloat_exponent(tmp_path,contract):
    parameter = ' nofpclass(inf)' if contract=='argument' else ''
    argument = ' nofpclass(inf)' if contract=='call-argument' else ''
    call_result = 'nofpclass(inf) ' if contract=='call-result' else ''
    definition_result = 'nofpclass(inf) ' if contract=='definition-result' else ''
    source = f'''
    define internal {definition_result}bfloat @identity(bfloat{parameter} %value) {{
      ret bfloat %value
    }}
    define i16 @compute(i16 %bits) {{
      %value = bitcast i16 %bits to bfloat
      %result = call {call_result}bfloat @identity(bfloat{argument} %value)
      %raw = bitcast bfloat %result to i16
      ret i16 %raw
    }}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0x7c00)==0x7c00
        assert machine.invoke(0x7f81)==0x7f81
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(0x7f80)


def conversion(op,source,target,source_width,target_width,attrs=''):
    return f'''
    define i{target_width} @compute(i{source_width} %bits) {attrs} {{
      %value = bitcast i{source_width} %bits to {source}
      %cast = {op}
      %out = bitcast {target} %cast to i{target_width}
      ret i{target_width} %out
    }}'''


def test_bfloat_precision_casts_preserve_bits_and_round_once(tmp_path):
    cases = [
        (0x00008000,0), (0x00008001,1), (0x807f8000,0x8080),
        (0x3f808000,0x3f80), (0x3f808001,0x3f81), (0x3f818000,0x3f82),
        (0x7f7f8000,0x7f80), (0xffa00300,0x7fc0), (0x80000000,0x8000),
    ]
    source = conversion('fptrunc float %value to bfloat','float','bfloat',32,16)
    with font(tmp_path,source) as machine:
        for bits,expected in cases:
            assert machine.invoke(bits)==expected
    midpoint = 1+2**-8
    narrower = compile_ir(conversion('fptrunc double %value to bfloat','double','bfloat',64,16))
    wider = compile_ir(conversion('fpext bfloat %value to double','bfloat','double',16,64))
    for value,expected in ((midpoint,0x3f80),(math.nextafter(midpoint,math.inf),0x3f81),(2**-133,1),(-0.,0x8000)):
        bits = unpack('>Q',pack('>d',value))[0]
        assert evaluate(narrower,(bits,))==((expected,),set())
    for bits,expected in ((1,2**-133),(0x0080,2**-126),(0x7c00,2**121),(0x8000,-0.)):
        assert evaluate(wider,(bits,))==((unpack('>Q',pack('>d',expected))[0],),set())


@pytest.mark.parametrize('mode,positive,negative',[
    ('tonearest',0x3f80,0xbf80), ('tonearestaway',0x3f81,0xbf81),
    ('upward',0x3f81,0xbf80), ('downward',0x3f80,0xbf81), ('towardzero',0x3f80,0xbf80),
])
@pytest.mark.parametrize('constrained',[False,True])
def test_bfloat_rounding_modes(mode,positive,negative,constrained):
    intrinsic = 'llvm.experimental.constrained.fptrunc' if constrained else 'llvm.fptrunc.round'
    intrinsic += '.bf16.f32'
    signature = ', metadata' if constrained else ''
    exceptions = ', metadata !"fpexcept.ignore"' if constrained else ''
    op = f'call bfloat @{intrinsic}(float %value, metadata !"round.{mode}"{exceptions})'
    source = f'declare bfloat @{intrinsic}(float, metadata{signature})\n'
    program = compile_ir(source+conversion(op,'float','bfloat',32,16))
    assert evaluate(program,(0x3f808000,))==((positive,),set())
    assert evaluate(program,(0xbf808000,))==((negative,),set())


def test_bfloat_denormals_and_fast_math_apply_the_operand_and_result_formats():
    attrs = '"denormal-fp-math"="ieee,ieee" "denormal-fp-math-f32"="preserve-sign,ieee"'
    wider = compile_ir(conversion('fpext bfloat %value to float','bfloat','float',16,32,attrs))
    assert evaluate(wider,(0x8001,))==((0x80000000,),set())
    attrs = '"denormal-fp-math"="preserve-sign,ieee" "denormal-fp-math-f32"="ieee,ieee"'
    narrower = compile_ir(conversion('fptrunc float %value to bfloat','float','bfloat',32,16,attrs))
    assert evaluate(narrower,(0x80010000,))==((0x8000,),set())
    wider = compile_ir(conversion('fpext ninf bfloat %value to float','bfloat','float',16,32))
    assert evaluate(wider,(0x7c00,))==((0x7c000000,),set())
    assert 'trap.poison_result' in evaluate(wider,(0x7f80,))[1]
    narrower = compile_ir(conversion('fptrunc ninf float %value to bfloat','float','bfloat',32,16))
    assert 'trap.poison_result' in evaluate(narrower,(0x7f7fffff,))[1]


def test_constrained_bfloat_narrowing_reports_sticky_exceptions():
    source = '''
    target triple = "x86_64-unknown-linux-gnu"
    declare bfloat @llvm.experimental.constrained.fptrunc.bf16.f32(float, metadata, metadata)
    declare i32 @fetestexcept(i32)
    define {i16, i32} @compute(i32 %bits) strictfp {
      %value = bitcast i32 %bits to float
      %r = call bfloat @llvm.experimental.constrained.fptrunc.bf16.f32(
          float %value, metadata !"round.tonearest", metadata !"fpexcept.strict") strictfp
      %bits_out = bitcast bfloat %r to i16
      %flags = call i32 @fetestexcept(i32 -1)
      %a = insertvalue {i16, i32} poison, i16 %bits_out, 0
      %out = insertvalue {i16, i32} %a, i32 %flags, 1
      ret {i16, i32} %out
    }'''
    program = compile_ir(source)
    for raw,rounded,flags in (
        (0x3f800000,0x3f80,0), (0x3f808000,0x3f80,32), (0x00010000,1,0),
        (0x00008000,0,48), (0x007f8000,0x0080,48), (0x007fc001,0x0080,32),
        (0x7f7f8000,0x7f80,40), (0x7f800000,0x7f80,0), (0x7f800001,0x7fc0,1),
        (0x7fc00001,0x7fc0,0),
    ):
        assert evaluate(program,(raw,))==((rounded,flags),set())


@pytest.mark.parametrize('operation',['fcmp','fcmps'])
def test_constrained_bfloat_comparison_observes_the_quiet_bit(operation):
    intrinsic = f'llvm.experimental.constrained.{operation}.bf16'
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare i1 @{intrinsic}(bfloat, bfloat, metadata, metadata)
    declare i32 @fetestexcept(i32)
    define i32 @compute(i16 %bits) strictfp {{
      %x = bitcast i16 %bits to bfloat
      %cmp = call i1 @{intrinsic}(bfloat %x, bfloat 0.0,
          metadata !"uno", metadata !"fpexcept.strict") strictfp
      %flags = call i32 @fetestexcept(i32 -1)
      ret i32 %flags
    }}'''
    program = compile_ir(source)
    for bits,expected in ((0x7c00,0),(0x7f80,0),(0x7f81,1),(0x7fc0,int(operation=='fcmps'))):
        assert evaluate(program,(bits,))==((expected,),set())


def test_bfloat_vector_widening_propagates_poison_by_lane(tmp_path):
    source = '''
    declare <2 x float> @llvm.experimental.constrained.fpext.v2f32.v2bf16(<2 x bfloat>, metadata)
    define i32 @compute(i16 %bits, i1 %lane) strictfp {
      %value = bitcast i16 %bits to bfloat
      %pack = insertelement <2 x bfloat> poison, bfloat %value, i32 0
      %wide = call <2 x float> @llvm.experimental.constrained.fpext.v2f32.v2bf16(
          <2 x bfloat> %pack, metadata !"fpexcept.ignore") strictfp
      %result = extractelement <2 x float> %wide, i1 %lane
      %raw = bitcast float %result to i32
      ret i32 %raw
    }'''
    with font(tmp_path,source) as machine:
        assert machine.invoke(0x807f,0)==0x807f0000
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(0x807f,1)


@pytest.mark.parametrize('operation,expected',[
    ('fneg',(0x7f81,0x8000)), ('fabs',(0x7f81,0)), ('copysign',(0xff81,0x8000)),
    ('select',(0xff81,0x8001)), ('merge',(0xff81,0x8001)),
])
def test_predicated_bfloat_sign_and_selection(operation,expected):
    vector,mask = '<2 x bfloat>','<2 x i1>'
    selection = operation in ('select','merge')
    operands = [(vector,'%a')]
    if selection or operation=='copysign':
        operands.append((vector,'%b'))
    if selection:
        operands.insert(0,(mask,'%mask'))
    else:
        operands.append((mask,'%mask'))
    operands.append(('i32','%evl'))
    signature = ', '.join(typ for typ,_ in operands)
    typed_operands = ', '.join(f'{typ} {value}' for typ,value in operands)
    intrinsic = f'llvm.vp.{operation}.v2bf16'
    source = f'''
    declare {vector} @{intrinsic}({signature})
    define <2 x i16> @compute(<2 x i16> %left, <2 x i16> %right, <2 x i1> %mask, i32 %evl) {{
      %a = bitcast <2 x i16> %left to {vector}
      %b = bitcast <2 x i16> %right to {vector}
      %selected = call {vector} @{intrinsic}({typed_operands})
      %out = bitcast {vector} %selected to <2 x i16>
      ret <2 x i16> %out
    }}'''
    program = compile_ir(source)
    if selection:
        assert evaluate(program,(0xff81,0,0xffff,0x8001,1,0,2))==(expected,set())
    else:
        assert evaluate(program,(0xff81,0,0xffff,0x8001,1,1,2))==(expected,set())
