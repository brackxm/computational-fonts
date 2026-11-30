# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""PowerPC double-double exponent decomposition and scaling."""

import pytest

from test_llvm import HERE, compile_ir, evaluate, font
from test_ppc_double_compare import HALF_ULP, INF, ONE, QNAN, SIGN, SNAN, TWO, words
from test_x87_arithmetic import MODES


EXAMPLE = HERE/'examples'/'ppc-double-exponents.bc'
I32 = (1<<32)-1
HALF = 0x3fe0000000000000
QUARTER_ULP = 0x3c90000000000000
TOP_POWER_OF_TWO = 0x7fe0000000000000
MIN_NORMAL = 0x0010000000000000
MAX_RESIDUAL = 0x7c8ffffffffffffe
DECOMPOSITIONS = (
    ((0,0),(0,0),0),((SIGN,0),(SIGN,0),0),
    ((1,0),(HALF,0),-1073),((3,0),(0x3fe8000000000000,0),-1072),
    ((ONE,HALF_ULP),(HALF,QUARTER_ULP),1),
    ((ONE,SIGN|QUARTER_ULP),(ONE,SIGN|QUARTER_ULP),0),
    ((SIGN|ONE,QUARTER_ULP),(SIGN|ONE,QUARTER_ULP),0),
    ((TWO,SIGN|HALF_ULP),(ONE,SIGN|QUARTER_ULP),1),
    ((TOP_POWER_OF_TWO,SIGN|1),(HALF,SIGN),1024),
    ((SIGN|INF,0),(SIGN|INF,0),0),((SIGN|SNAN|0x20,0),(SIGN|QNAN|0x21,0),0),
)
SCALINGS = (
    ((ONE,HALF_ULP),1,(TWO,0x3cb0000000000000)),
    ((ONE,1),-1,(HALF,0)),((ONE,SIGN|1),-1,(HALF,SIGN)),
    ((ONE,1),-1075,(0,0)),((3,0),-1,(2,0)),
    ((TOP_POWER_OF_TWO,ONE),1,(INF,0)),((ONE,1),I32>>1,(INF,0)),
    ((SIGN|ONE,SIGN|1),-(1<<31),(SIGN,SIGN)),
    ((SIGN|SNAN|0x20,0),7,(SIGN|QNAN|0x21,0)),
    ((SIGN|INF,0),-20,(SIGN|INF,0)),
    ((ONE|1,HALF_ULP-1),-1021,(2*MIN_NORMAL+2,SIGN|1)),
    ((0x4010000000000000,1),0,(0x4010000000000000,1)),
)


def test_ppc_double_frexp_shapes_from_bitcode(tmp_path):
    with font(tmp_path,EXAMPLE,function='decompose',optimize=True) as machine:
        for raw,fraction,exponent in DECOMPOSITIONS:
            assert machine.invoke(*raw)==(*fraction,exponent&I32),raw


def test_ppc_double_ldexp_shapes_from_text(tmp_path):
    with font(tmp_path,EXAMPLE.with_suffix('.ll'),function='scale',optimize=True) as machine:
        for raw,scale,expected in SCALINGS:
            assert machine.invoke(*raw,scale&I32)==expected,(raw,scale)


@pytest.mark.parametrize('endian',['e','E'])
def test_ppc_double_exponents_use_both_components_in_both_byte_orders(endian):
    source = EXAMPLE.with_suffix('.ll').read_text().replace('"e"',f'"{endian}"')
    decomposition = compile_ir(source,function='decompose')
    scaling = compile_ir(source,function='scale')
    for raw,fraction,exponent in DECOMPOSITIONS:
        assert evaluate(decomposition,words(raw,endian))==((*words(fraction,endian),exponent&I32),set())
    for raw,scale,expected in SCALINGS:
        assert evaluate(scaling,(*words(raw,endian),scale&I32))==(words(expected,endian),set())


def constrained_source(mode,behavior):
    return f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare void @llvm.set.rounding(i32)
    declare ppc_fp128 @llvm.experimental.constrained.ldexp.ppcf128.i32(ppc_fp128,i32,metadata,metadata)
    declare i32 @fetestexcept(i32)
    define {{i128,i32}} @compute(i128 %raw,i32 %exponent,i32 %mode) strictfp {{
      call void @llvm.set.rounding(i32 %mode) strictfp
      %value = bitcast i128 %raw to ppc_fp128
      %scaled = call ppc_fp128 @llvm.experimental.constrained.ldexp.ppcf128.i32(ppc_fp128 %value,i32 %exponent,
          metadata !"round.{mode}",metadata !"fpexcept.{behavior}") strictfp
      %bits = bitcast ppc_fp128 %scaled to i128
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i128,i32}} poison,i128 %bits,0
      %result = insertvalue {{i128,i32}} %first,i32 %flags,1
      ret {{i128,i32}} %result
    }}'''


@pytest.mark.parametrize('mode',MODES)
@pytest.mark.parametrize('exceptions',['ignore','strict'])
def test_constrained_ppc_double_scale_rounds_subnormal_residuals(mode,exceptions):
    program = compile_ir(constrained_source(mode,exceptions))
    observable = exceptions=='strict'
    for sign,directed in ((0,'upward'),(SIGN,'downward')):
        for high_sign in (0,SIGN):
            inward = high_sign!=sign
            increase = mode==directed or mode==('towardzero' if inward else 'tonearestaway')
            for units in (0,1):
                residual = sign|(units+int(increase or (mode=='tonearest' and units==1)))
                assert evaluate(program,(high_sign|ONE,sign|(2*units+1),I32,1))==(
                    (high_sign|HALF,residual,0x30*observable),set())
    assert evaluate(program,(ONE,HALF_ULP,1,1))==((TWO,0x3cb0000000000000,0),set())
    assert evaluate(program,(SIGN|SNAN,0,1,1))==((SIGN|QNAN|1,0,int(observable)),set())


def test_constrained_ppc_double_scale_uses_dynamic_rounding_and_raises_overflow():
    program = compile_ir(constrained_source('dynamic','strict'))
    for mode,expected in enumerate((0,0,1,0,1)):
        assert evaluate(program,(ONE,1,I32,mode))==((HALF,expected,0x30),set())
    for mode,expected in enumerate((1,0,0,1,0)):
        assert evaluate(program,(ONE,SIGN|1,I32,mode))==((HALF,SIGN|expected,0x30),set())
    assert evaluate(program,(ONE|1,QUARTER_ULP,-1021&I32,2))==((2*MIN_NORMAL+2,SIGN|1,0x30),set())
    for sign,outward in ((0,2),(SIGN,3)):
        for mode in range(5):
            high,low = (INF,0) if mode in (1,4,outward) else (INF-1,sign|MAX_RESIDUAL)
            expected = sign|high,low,0x28
            assert evaluate(program,(sign|ONE,sign|HALF_ULP,I32>>1,mode))==(expected,set())
            expected = sign|int(mode==outward),0,0x30
            assert evaluate(program,(sign|ONE,sign|HALF_ULP,1<<31,mode))==(expected,set())


@pytest.mark.parametrize('mode', ['towardzero','upward','downward'])
def test_constrained_ppc_double_scale_rounds_the_sum_at_the_bottom_of_the_range(mode):
    program = compile_ir(constrained_source(mode,'strict'))
    for sign,outward in ((0,'upward'),(SIGN,'downward')):
        away = mode==outward
        outward_tail = sign|1
        inward_tail = (sign^SIGN)|1
        cases = (
            (ONE,outward_tail,-1074,1+int(away)),(ONE,inward_tail,-1074,int(away)),
            (ONE,inward_tail,-1022,MIN_NORMAL-int(not away)),
            (0x3ff8000000000000,inward_tail,-1074,1+int(away)),
        )
        for high,low,exponent,expected in cases:
            assert evaluate(program,(sign|high,low,exponent&I32,1))==((sign|expected,0,0x30),set())


@pytest.mark.parametrize('mode,control', [('tonearest',1),('tonearestaway',4),('dynamic',1),('dynamic',4)])
@pytest.mark.parametrize('exceptions', ['ignore','strict'])
def test_constrained_ppc_double_nearest_scaling_resolves_underflow_midpoints(mode,control,exceptions):
    program = compile_ir(constrained_source(mode,exceptions))
    flags = 0x30 if exceptions=='strict' else 0
    midpoints = (
        (ONE,-1075,0), (0x3ff8000000000000,-1074,1), (0x3ff4000000000000,-1073,2),
        (TWO-1,-1023,MIN_NORMAL-1),
    )
    for sign in (0,SIGN):
        for high,scale,below in midpoints:
            tie = below+int(control==4 or bool(below&1))
            for tail,expected in (((sign^SIGN)|1,below),(0,tie),(sign|1,below+1)):
                assert evaluate(program,(sign|high,tail,scale&I32,control))==((sign|expected,0,flags),set())
        assert evaluate(program,(sign|ONE,sign|1,-1074&I32,control))==((sign|1,0,flags),set())
        assert evaluate(program,(sign|ONE,0,-1074&I32,control))==((sign|1,0,0),set())


def test_ppc_double_scaling_accepts_wide_exponents_and_static_denormal_modes():
    source = EXAMPLE.with_suffix('.ll').read_text().replace('i32','i128')
    source = source.replace('@scale(i128 %bits, i128 %exponent) {',
                            '@scale(i128 %bits, i128 %exponent) "denormal-fp-math"="preserve-sign,ieee" {')
    program = compile_ir(source,function='scale')
    assert evaluate(program,(SIGN|ONE,0,0,1<<63))==((SIGN,0),set())
    assert evaluate(program,(SIGN|ONE,0,(1<<64)-1,(1<<63)-1))==((SIGN|INF,0),set())
    assert evaluate(program,(SIGN|1,0,0,0))==((SIGN,0),set())
    source = source.replace('"preserve-sign,ieee"','"ieee,positive-zero"')
    program = compile_ir(source,function='scale')
    assert evaluate(program,(SIGN|ONE,SIGN|1,0,0))==((0,0),set())


def test_ppc_double_frexp_narrows_only_the_returned_exponent():
    source = EXAMPLE.with_suffix('.ll').read_text().replace('i32','i8')
    program = compile_ir(source,function='decompose')
    assert evaluate(program,(TOP_POWER_OF_TWO,SIGN|1))==((HALF,SIGN,0),set())
    assert evaluate(program,(1,0))==((HALF,0,-1073&255),set())
    source = source.replace('@decompose(i128 %bits) {',
                            '@decompose(i128 %bits) "denormal-fp-math"="ieee,preserve-sign" {')
    program = compile_ir(source,function='decompose')
    assert evaluate(program,(SIGN|ONE,SIGN|1))==((SIGN,0,0),set())


@pytest.mark.parametrize('scalable',[False,True])
def test_ppc_double_vector_exponents_keep_each_lanes_poison(scalable):
    shape,count,attrs = ('nxv1','vscale x 1','vscale_range(2,2)') if scalable else ('v2','2','')
    floating,integer = f'<{count} x ppc_fp128>',f'<{count} x i16>'
    parts = f'{{ {floating}, {integer} }}'
    program = compile_ir(f'''
    declare {parts} @llvm.frexp.{shape}ppcf128.{shape}i16({floating})
    declare {floating} @llvm.ldexp.{shape}ppcf128.{shape}i16({floating},{integer})
    define i128 @compute(i128 %raw,i1 %lane) {attrs} {{
      %value = bitcast i128 %raw to ppc_fp128
      %vector = insertelement {floating} poison,ppc_fp128 %value,i32 1
      %parts = call {parts} @llvm.frexp.{shape}ppcf128.{shape}i16({floating} %vector)
      %fraction = extractvalue {parts} %parts, 0
      %exponent = extractvalue {parts} %parts, 1
      %scaled = call {floating} @llvm.ldexp.{shape}ppcf128.{shape}i16({floating} %fraction,{integer} %exponent)
      %index = zext i1 %lane to i32
      %result = extractelement {floating} %scaled,i32 %index
      %bits = bitcast ppc_fp128 %result to i128
      ret i128 %bits
    }}''')
    for raw in ((1,0),(SIGN,0),(ONE,HALF_ULP),(ONE,SIGN|QUARTER_ULP),(TWO,SIGN|HALF_ULP)):
        assert evaluate(program,(*raw,1))==(raw,set())
    assert evaluate(program,(ONE,HALF_ULP,0))[1]=={'trap.poison_result'}


@pytest.mark.parametrize('width',[16,32,128])
def test_ppc_double_ldexp_normalizes_seven_live_lanes(width):
    exponents_type = f'<7 x i{width}>'
    intrinsic = f'@llvm.ldexp.v7ppcf128.v7i{width}'
    program = compile_ir(f'''
    declare <7 x ppc_fp128> {intrinsic}(<7 x ppc_fp128>,{exponents_type})
    define <7 x i128> @compute(<7 x i128> %raw,{exponents_type} %exponents) {{
      %input = bitcast <7 x i128> %raw to <7 x ppc_fp128>
      %scaled = call <7 x ppc_fp128> {intrinsic}(<7 x ppc_fp128> %input,{exponents_type} %exponents)
      %result = bitcast <7 x ppc_fp128> %scaled to <7 x i128>
      ret <7 x i128> %result
    }}''')
    output_gates = sum(value.width for value in program.results)+len(program.flags)
    assert program.circuit.gate_count+output_gates<=program.circuit.max_gates
    raw = (ONE|1,HALF_ULP-1,SIGN|ONE|1,SIGN|(HALF_ULP-1),ONE|1,HALF_ULP-1,ONE,HALF_ULP,
           1,0,SIGN|ONE,0,1,0)
    exponents = (-1021,-1021,-969,1,4096,-4097,2097)
    word_mask = (1<<min(width,64))-1
    exponent_words = tuple((exponent>>bit)&word_mask for exponent in exponents for bit in range(0,width,64))
    expected = (2*MIN_NORMAL+2,SIGN|1,SIGN|(2*MIN_NORMAL+2),1,
                (54<<52)+2,SIGN|MIN_NORMAL,TWO,0x3cb0000000000000,INF,0,SIGN,0,TOP_POWER_OF_TWO,0)
    assert evaluate(program,(*raw,*exponent_words))==(expected,set())
