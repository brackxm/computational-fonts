# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""x87 significand decomposition and scaling over the full exponent range."""

import pytest

from test_llvm import HERE, compile_ir, evaluate, font
from test_x87_arithmetic import HALF, MAX_FINITE, MODES
from test_x87_numeric import INF, INTEGER_BIT, MIN_NORMAL, ONE, QNAN, SIGN, words
from test_x86_fpenv import INITIAL, register_chunks


EXAMPLE = HERE/'examples'/'x87-scaling.bc'
I32_MASK = (1<<32)-1
MIN_SUBNORMAL_EXPONENT = -16445

DECOMPOSITIONS = (
    (0,0,0), (1,HALF,-16444), (3,HALF|(INTEGER_BIT>>1),-16443),
    (INTEGER_BIT-1,HALF|(INTEGER_BIT-2),-16382), (INTEGER_BIT|3,HALF|3,-16381),
    (MIN_NORMAL,HALF,-16381), (ONE,HALF,1), (MAX_FINITE,HALF|(INTEGER_BIT-1),16384),
    (INF,INF,0), (INF|5,QNAN|5,0), (QNAN|7,QNAN|7,0),
)

SCALINGS = (
    (ONE,MIN_SUBNORMAL_EXPONENT,1), (ONE,MIN_SUBNORMAL_EXPONENT-1,0),
    (ONE+1,MIN_SUBNORMAL_EXPONENT-1,1), (3,-1,2),
    (INTEGER_BIT-1,1,(1<<64)|(2*INTEGER_BIT-2)),
    (INTEGER_BIT,0,MIN_NORMAL), (MIN_NORMAL,-1,INTEGER_BIT>>1),
    (MAX_FINITE,1,INF), (ONE,-(1<<31),0), (ONE,(1<<31)-1,INF),
    (0,1,0), (INF,-1,INF), (INF|5,1,INF|5), (QNAN|7,7,QNAN|7),
)


def test_x87_frexp_shapes_from_bitcode(tmp_path):
    with font(tmp_path,EXAMPLE,function='decompose',optimize=True) as machine:
        for raw,fraction,exponent in DECOMPOSITIONS:
            for sign in (0,SIGN):
                expected = (*words(sign|fraction),exponent&I32_MASK)
                assert machine.invoke(*words(sign|raw))==expected,hex(sign|raw)


def test_x87_ldexp_shapes_from_text(tmp_path):
    with font(tmp_path,EXAMPLE.with_suffix('.ll'),function='scale',optimize=True) as machine:
        for raw,exponent,result in SCALINGS:
            for sign in (0,SIGN):
                assert machine.invoke(*words(sign|raw),exponent&I32_MASK)==words(sign|result),(hex(raw),exponent)


@pytest.mark.parametrize('mode',MODES)
@pytest.mark.parametrize('behavior',['ignore','strict'])
def test_constrained_x87_scaling_uses_ieee_rounding_and_flags(mode,behavior):
    program = compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare x86_fp80 @llvm.experimental.constrained.ldexp.f80.i32(x86_fp80,i32,metadata,metadata)
    declare i32 @fetestexcept(i32)
    define {{i80,i32}} @compute(i80 %raw,i32 %exponent) strictfp {{
      %value = bitcast i80 %raw to x86_fp80
      %scaled = call x86_fp80 @llvm.experimental.constrained.ldexp.f80.i32(x86_fp80 %value,i32 %exponent,
          metadata !"round.{mode}", metadata !"fpexcept.{behavior}") strictfp
      %bits = bitcast x86_fp80 %scaled to i80
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i80,i32}} poison, i80 %bits, 0
      %result = insertvalue {{i80,i32}} %first, i32 %flags, 1
      ret {{i80,i32}} %result
    }}''')
    for sign in (0,SIGN):
        away = mode==('downward' if sign else 'upward')
        halfway = int(away or mode=='tonearestaway')
        overflow = INF if away or mode.startswith('tonearest') else MAX_FINITE
        cases = ((1,-1,halfway,0x30),(MIN_NORMAL,-1,INTEGER_BIT>>1,0),(MAX_FINITE,1,overflow,0x28),
                 (INF|5,1,QNAN|5,1),(QNAN|7,1,QNAN|7,0))
        for raw,exponent,result,flags in cases:
            expected = (*words(sign|result),flags if behavior=='strict' else 0)
            assert evaluate(program,(*words(sign|raw),exponent&I32_MASK))==(expected,set())


def test_dynamic_x87_scaling_uses_the_x87_environment():
    program = compile_ir('''
    target triple = "x86_64-unknown-linux-gnu"
    declare void @llvm.set.fpenv.i256(i256)
    declare i256 @llvm.get.fpenv.i256()
    declare x86_fp80 @llvm.experimental.constrained.ldexp.f80.i32(x86_fp80,i32,metadata,metadata)
    define {i80,i16,i32} @compute(i256 %initial,i80 %raw) strictfp {
      call void @llvm.set.fpenv.i256(i256 %initial) strictfp
      %value = bitcast i80 %raw to x86_fp80
      %scaled = call x86_fp80 @llvm.experimental.constrained.ldexp.f80.i32(x86_fp80 %value,i32 -1,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %bits = bitcast x86_fp80 %scaled to i80
      %snapshot = call i256 @llvm.get.fpenv.i256() strictfp
      %status_field = lshr i256 %snapshot, 32
      %status = trunc i256 %status_field to i16
      %mxcsr_field = lshr i256 %snapshot, 224
      %mxcsr = trunc i256 %mxcsr_field to i32
      %first = insertvalue {i80,i16,i32} poison, i80 %bits, 0
      %second = insertvalue {i80,i16,i32} %first, i16 %status, 1
      %result = insertvalue {i80,i16,i32} %second, i32 %mxcsr, 2
      ret {i80,i16,i32} %result
    }''')
    initial = register_chunks((0xffff0b7f,*INITIAL[1:7],0x3f80))
    assert evaluate(program,(*initial,*words(1)))==((*words(1),0x30,0x3f80),set())


@pytest.mark.parametrize('scalable',[False,True])
def test_x87_vector_frexp_ldexp_roundtrip_preserves_lane_poison(scalable):
    shape,count,attrs = ('nxv1','vscale x 1','vscale_range(2,2)') if scalable else ('v2','2','')
    floating,integer = f'<{count} x x86_fp80>',f'<{count} x i16>'
    pair = f'{{ {floating}, {integer} }}'
    program = compile_ir(f'''
    declare {pair} @llvm.frexp.{shape}f80.{shape}i16({floating})
    declare {floating} @llvm.ldexp.{shape}f80.{shape}i16({floating},{integer})
    define i80 @compute(i80 %raw,i1 %lane) {attrs} {{
      %value = bitcast i80 %raw to x86_fp80
      %vector = insertelement {floating} poison, x86_fp80 %value, i32 1
      %split = call {pair} @llvm.frexp.{shape}f80.{shape}i16({floating} %vector)
      %fraction = extractvalue {pair} %split, 0
      %exponent = extractvalue {pair} %split, 1
      %scaled = call {floating} @llvm.ldexp.{shape}f80.{shape}i16({floating} %fraction,{integer} %exponent)
      %index = zext i1 %lane to i32
      %output = extractelement {floating} %scaled, i32 %index
      %bits = bitcast x86_fp80 %output to i80
      ret i80 %bits
    }}''')
    for value in (1,SIGN|3,SIGN|MIN_NORMAL,SIGN,MAX_FINITE):
        assert evaluate(program,(*words(value),1))==(words(value),set())
    assert evaluate(program,(*words(ONE),0))[1]=={'trap.poison_result'}


def test_x87_scaling_accepts_wide_signed_exponents_and_static_denormal_modes():
    source = EXAMPLE.with_suffix('.ll').read_text()
    source = source.replace('f80.i32','f80.i128').replace('i32','i128')
    source = source.replace('@scale(i80 %raw, i128 %exponent) {',
                            '@scale(i80 %raw, i128 %exponent) "denormal-fp-math"="positive-zero,ieee" {')
    program = compile_ir(source,function='scale')
    assert evaluate(program,(*words(SIGN|ONE),0,1<<63))==(words(SIGN),set())
    assert evaluate(program,(*words(SIGN|ONE),(1<<64)-1,(1<<63)-1))==(words(SIGN|INF),set())
    assert evaluate(program,(*words(SIGN|MIN_NORMAL),(1<<64)-1,(1<<64)-1))==(words(0),set())
