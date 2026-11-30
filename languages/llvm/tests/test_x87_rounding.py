# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Floating and signed integer rounding at x87 precision."""

import pytest

from test_llvm import HERE, compile_ir, evaluate, font
from test_x87_arithmetic import HALF, MAX_FINITE, MODES, THREE, TWO
from test_x87_numeric import INF, INTEGER_BIT, ONE, QNAN, QUIET_BIT, SIGN, words
from test_x86_fpenv import INITIAL, register_chunks


EXAMPLE = HERE/'examples'/'x87-rounding.bc'
I64_MASK = (1<<64)-1
TWO_AND_HALF = TWO|(INTEGER_BIT>>2)
ONE_AND_HALF = ONE|QUIET_BIT
SIGNED_LIMIT = (0x403e<<64)|INTEGER_BIT
BELOW_SIGNED_LIMIT = (0x403d<<64)|I64_MASK

FLOAT_RESULTS = (
    (0,0,0), (SIGN,SIGN,SIGN), (1,0,0), (SIGN|1,SIGN,SIGN),
    (HALF,0,ONE), (SIGN|HALF,SIGN,SIGN|ONE), (HALF+1,ONE,ONE),
    (ONE_AND_HALF,TWO,TWO), (TWO_AND_HALF,TWO,THREE),
    (SIGN|TWO_AND_HALF,SIGN|TWO,SIGN|THREE),
    (BELOW_SIGNED_LIMIT,SIGNED_LIMIT,SIGNED_LIMIT), (MAX_FINITE,MAX_FINITE,MAX_FINITE),
    (SIGN|INF,SIGN|INF,SIGN|INF), (INF|7,QNAN,QNAN), (QNAN|5,QNAN,QNAN),
)
INTEGER_RESULTS = (
    (0,0,0), (SIGN,0,0), (1,0,0), (HALF,0,1), (SIGN|HALF,0,-1),
    (TWO_AND_HALF,2,3), (SIGN|TWO_AND_HALF,-2,-3),
    (BELOW_SIGNED_LIMIT,0,0), (BELOW_SIGNED_LIMIT-1,(1<<63)-1,(1<<63)-1),
    (SIGN|BELOW_SIGNED_LIMIT,-(1<<63),-(1<<63)), (SIGNED_LIMIT,0,0),
    (INF,0,0), (INF|7,0,0), (QNAN|5,0,0),
)


@pytest.mark.parametrize('entry,cases',[('round_integrals',FLOAT_RESULTS),('round_integers',INTEGER_RESULTS)])
def test_x87_rounding_shapes(entry,cases,tmp_path):
    source = EXAMPLE if entry=='round_integrals' else EXAMPLE.with_suffix('.ll')
    with font(tmp_path,source,function=entry,optimize=True) as machine:
        for value,even,away in cases:
            expected = ((*words(even),*words(away)) if entry=='round_integrals' else
                        (even&I64_MASK,away&I64_MASK))
            assert machine.invoke(*words(value))==expected,hex(value)


def constrained_ir(operation,mode='tonearest',behavior='strict'):
    integer = operation in ('lround','llround','lrint','llrint')
    reads_mode = operation in ('rint','nearbyint','lrint','llrint')
    result_type = 'i64' if integer else 'x86_fp80'
    output_type = 'i64' if integer else 'i80'
    name = f'@llvm.experimental.constrained.{operation}.'+('i64.f80' if integer else 'f80')
    mode_parameter = ',metadata' if reads_mode else ''
    rounding = f',metadata !"round.{mode}"' if reads_mode else ''
    convert = '' if integer else '%bits = bitcast x86_fp80 %rounded to i80'
    bits = '%rounded' if integer else '%bits'
    return f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare {result_type} {name}(x86_fp80{mode_parameter},metadata)
    declare i32 @fetestexcept(i32)
    define {{{output_type},i32}} @compute(i80 %raw) strictfp {{
      %value = bitcast i80 %raw to x86_fp80
      %rounded = call {result_type} {name}(x86_fp80 %value{rounding},
          metadata !"fpexcept.{behavior}") strictfp
      {convert}
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{{output_type},i32}} poison, {output_type} {bits}, 0
      %result = insertvalue {{{output_type},i32}} %first, i32 %flags, 1
      ret {{{output_type},i32}} %result
    }}'''


@pytest.mark.parametrize('operation',['rint','nearbyint','lrint','llrint'])
@pytest.mark.parametrize('mode',MODES)
@pytest.mark.parametrize('behavior',['ignore','strict'])
def test_constrained_x87_rounding_modes_and_exceptions(operation,mode,behavior):
    program = compile_ir(constrained_ir(operation,mode,behavior))
    integer = operation in ('lrint','llrint')
    inexact = 0x20 if operation!='nearbyint' and behavior=='strict' else 0
    for sign in (0,SIGN):
        away = mode==('downward' if sign else 'upward')
        ties_away = away or mode=='tonearestaway'
        cases = [(HALF,ONE if ties_away else 0,int(ties_away)),
                 (TWO_AND_HALF,THREE if ties_away else TWO,2+int(ties_away)),
                 (1,ONE if away else 0,int(away))]
        for value,floating,signed in cases:
            encoded = ((-signed if sign else signed)&I64_MASK,) if integer else words(sign|floating)
            assert evaluate(program,words(sign|value))==((*encoded,inexact),set())
    invalid = int(behavior=='strict')
    expected = (0,invalid) if integer else (*words(QNAN),invalid)
    assert evaluate(program,words(INF|7))==(expected,set())
    assert evaluate(program,words((5<<64)|QUIET_BIT))==(expected,set())
    quiet = (0,invalid) if integer else (*words(QNAN),0)
    assert evaluate(program,words(QNAN|5))==(quiet,set())
    if integer:
        assert evaluate(program,words(SIGNED_LIMIT))==((0,invalid),set())


@pytest.mark.parametrize('operation,result',[('floor',TWO),('ceil',THREE),('trunc',TWO),('round',THREE),
                                             ('roundeven',TWO),('lround',3),('llround',3)])
def test_constrained_x87_fixed_rounding_intrinsics_suppress_inexact(operation,result):
    integer = operation in ('lround','llround')
    program = compile_ir(constrained_ir(operation))
    result_bits = (result,) if integer else words(result)
    nan_bits = (0,) if integer else words(QNAN)
    assert evaluate(program,words(TWO_AND_HALF))==((*result_bits,0),set())
    assert evaluate(program,words(INF|7))==((*nan_bits,1),set())


def test_dynamic_x87_rounding_uses_its_own_control_and_status_words():
    program = compile_ir('''
    target triple = "x86_64-unknown-linux-gnu"
    declare void @llvm.set.fpenv.i256(i256)
    declare i256 @llvm.get.fpenv.i256()
    declare x86_fp80 @llvm.experimental.constrained.rint.f80(x86_fp80,metadata,metadata)
    declare i64 @llvm.experimental.constrained.lrint.i64.f80(x86_fp80,metadata,metadata)
    define {i80,i64,i16,i32} @compute(i256 %initial,i80 %raw) strictfp {
      call void @llvm.set.fpenv.i256(i256 %initial) strictfp
      %value = bitcast i80 %raw to x86_fp80
      %rounded = call x86_fp80 @llvm.experimental.constrained.rint.f80(x86_fp80 %value,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %integer = call i64 @llvm.experimental.constrained.lrint.i64.f80(x86_fp80 %value,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %bits = bitcast x86_fp80 %rounded to i80
      %snapshot = call i256 @llvm.get.fpenv.i256() strictfp
      %status_field = lshr i256 %snapshot, 32
      %status = trunc i256 %status_field to i16
      %mxcsr_field = lshr i256 %snapshot, 224
      %mxcsr = trunc i256 %mxcsr_field to i32
      %a = insertvalue {i80,i64,i16,i32} poison, i80 %bits, 0
      %b = insertvalue {i80,i64,i16,i32} %a, i64 %integer, 1
      %c = insertvalue {i80,i64,i16,i32} %b, i16 %status, 2
      %result = insertvalue {i80,i64,i16,i32} %c, i32 %mxcsr, 3
      ret {i80,i64,i16,i32} %result
    }''')
    for control,mxcsr,floating,integer in ((0xffff0b7f,0x3f80,THREE,3),(0xffff077f,0x5f80,TWO,2)):
        initial = register_chunks((control,*INITIAL[1:7],mxcsr))
        assert evaluate(program,(*initial,*words(TWO_AND_HALF)))==((*words(floating),integer,0x20,mxcsr),set())


@pytest.mark.parametrize('scalable',[False,True])
def test_constrained_x87_vector_rounding_keeps_lane_poison(scalable):
    shape,count,attrs = ('nxv1','vscale x 1','vscale_range(2,2)') if scalable else ('v2','2','')
    vector = f'<{count} x x86_fp80>'
    program = compile_ir(f'''
    declare {vector} @llvm.experimental.constrained.ceil.{shape}f80({vector},metadata)
    define i80 @compute(i80 %raw,i1 %lane) strictfp {attrs} {{
      %value = bitcast i80 %raw to x86_fp80
      %input = insertelement {vector} poison, x86_fp80 %value, i32 1
      %rounded = call {vector} @llvm.experimental.constrained.ceil.{shape}f80({vector} %input,
          metadata !"fpexcept.ignore") strictfp
      %index = zext i1 %lane to i32
      %selected = extractelement {vector} %rounded, i32 %index
      %bits = bitcast x86_fp80 %selected to i80
      ret i80 %bits
    }}''')
    assert evaluate(program,(*words(TWO_AND_HALF),1))==(words(THREE),set())
    assert evaluate(program,(*words(TWO_AND_HALF),0))[1]=={'trap.poison_result'}


@pytest.mark.parametrize('operation',['roundeven','floor','lrint','llrint'])
@pytest.mark.parametrize('scalable',[False,True])
def test_x87_vp_rounding_respects_mask_and_evl(operation,scalable):
    integer = operation in ('lrint','llrint')
    shape,count,attrs = ('nxv1','vscale x 1','vscale_range(2,2)') if scalable else ('v2','2','')
    data,mask,result = (f'<{count} x {typ}>' for typ in ('x86_fp80','i1','i64' if integer else 'x86_fp80'))
    mangled_result = f'{shape}i64.' if integer else ''
    name = f'@llvm.vp.{operation}.{mangled_result}{shape}f80'
    output = 'i64' if integer else 'i80'
    lane = 'i64' if integer else 'x86_fp80'
    convert = '' if integer else '%bits = bitcast x86_fp80 %lane to i80'
    bits = '%lane' if integer else '%bits'
    program = compile_ir(f'''
    declare {result} {name}({data},{mask},i32)
    define {output} @compute(i80 %raw,i1 %enabled,i32 %evl) {attrs} {{
      %value = bitcast i80 %raw to x86_fp80
      %vector = insertelement {data} poison, x86_fp80 %value, i32 1
      %mask = insertelement {mask} zeroinitializer, i1 %enabled, i32 1
      %rounded = call {result} {name}({data} %vector,{mask} %mask,i32 %evl)
      %lane = extractelement {result} %rounded, i32 1
      {convert}
      ret {output} {bits}
    }}''')
    assert evaluate(program,(*words(TWO_AND_HALF),1,2))==((2,) if integer else words(TWO),set())
    assert evaluate(program,(*words(TWO_AND_HALF),1,1))[1]=={'trap.poison_result'}
    assert evaluate(program,(*words(TWO_AND_HALF),0,2))[1]=={'trap.poison_result'}
