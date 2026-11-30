# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""x87 numeric interpretation of all 80-bit encoding classes."""

from itertools import product

import pytest

from test_fp128_numeric import words
from test_llvm import HERE, WasmTrap, compile_ir, evaluate, font


EXAMPLE = HERE/'examples'/'x87-numeric.bc'
SIGN = 1<<79
INTEGER_BIT = 1<<63
QUIET_BIT = 1<<62
INF = (0x7fff<<64)|INTEGER_BIT
ONE = (0x3fff<<64)|INTEGER_BIT
MIN_NORMAL = (1<<64)|INTEGER_BIT
MAX_SUBNORMAL = INTEGER_BIT-1
QNAN = INF|QUIET_BIT
INDEFINITE = SIGN|QNAN
CASES = (0,1,MAX_SUBNORMAL,INTEGER_BIT,INTEGER_BIT|3,MIN_NORMAL,ONE,ONE|3,INF,INF|1,QNAN|5,
         1<<64,(5<<64)|3,(5<<64)|QUIET_BIT,0x7fff<<64,(0x7fff<<64)|9,(0x7fff<<64)|QUIET_BIT|5)


def components(bits):
    sign = int(bool(bits&SIGN))
    exponent = (bits>>64)&0x7fff
    integer = int(bool(bits&INTEGER_BIT))
    fraction = bits&(INTEGER_BIT-1)
    return sign,exponent,integer,fraction


def classify(bits):
    sign,exponent,integer,fraction = components(bits)
    if exponent and (not integer or exponent==0x7fff and fraction):
        return 1 if fraction&QUIET_BIT else 0
    if exponent==0x7fff:
        return 2 if sign else 9
    if exponent or integer:
        return 3 if sign else 8
    if fraction:
        return 4 if sign else 7
    return 5 if sign else 6


def canonicalize(bits):
    sign,exponent,integer,fraction = components(bits)
    if exponent and not integer:
        return INDEFINITE
    if exponent==0x7fff and fraction:
        return bits|QUIET_BIT
    if not exponent and integer:
        return bits|(1<<64)
    return bits


def comparison(left,right):
    if min(classify(left),classify(right))<2:
        return 0,0,0

    def ordered_integer(value):
        normalized = canonicalize(value)
        magnitude = normalized&(SIGN-1)
        return -magnitude if normalized&SIGN else magnitude

    a,b = ordered_integer(left),ordered_integer(right)
    return 1,int(a==b),int(a<b)


@pytest.mark.parametrize('extension',['ll','bc'])
def test_x87_numeric_comparison_shapes(extension,tmp_path):
    source = EXAMPLE.with_suffix('.'+extension)
    cases = CASES+tuple(SIGN|bits for bits in CASES)
    with font(tmp_path,source,function='compare',optimize=True) as machine:
        for a,b in product(cases,cases):
            assert machine.invoke(*words(a),*words(b))==comparison(a,b),(hex(a),hex(b))


def test_x87_canonicalization_and_classification_shape(tmp_path):
    with font(tmp_path,EXAMPLE,function='canonicalize',optimize=True) as machine:
        for bits,sign in product(CASES,(0,SIGN)):
            value = bits|sign
            category = classify(value)
            flags = int(category==0),int(category==1),int(category in (3,8))
            assert machine.invoke(*words(value))==(*words(canonicalize(value)),*flags),hex(value)


@pytest.mark.parametrize('mask',[1,2,4,8,16,32,64,128,256,512,0,1023])
def test_x87_vector_classes_ignore_denormal_modes(mask):
    program = compile_ir(f'''
    declare <2 x i1> @llvm.is.fpclass.v2f80(<2 x x86_fp80>, i32 immarg)
    define <2 x i1> @compute(<2 x i80> %bits) "denormal-fp-math"="positive-zero" {{
      %values = bitcast <2 x i80> %bits to <2 x x86_fp80>
      %r = call <2 x i1> @llvm.is.fpclass.v2f80(<2 x x86_fp80> %values, i32 {mask})
      ret <2 x i1> %r
    }}''')
    for a,b in zip(CASES,reversed(CASES)):
        expected = tuple(int(bool(mask&(1<<classify(bits)))) for bits in (a,SIGN|b))
        assert evaluate(program,(*words(a),*words(SIGN|b)))==(expected,set())


@pytest.mark.parametrize('op',['fcmp','fcmps'])
@pytest.mark.parametrize('behavior',['strict','ignore'])
def test_constrained_x87_comparison_reports_invalid(op,behavior):
    program=compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare i1 @llvm.experimental.constrained.{op}.f80(x86_fp80,x86_fp80,metadata,metadata)
    declare i32 @fetestexcept(i32)
    define {{i1,i32}} @compute(i80 %left, i80 %right) strictfp {{
      %a = bitcast i80 %left to x86_fp80
      %b = bitcast i80 %right to x86_fp80
      %ordered = call i1 @llvm.experimental.constrained.{op}.f80(x86_fp80 %a,x86_fp80 %b,
          metadata !"ord", metadata !"fpexcept.{behavior}") strictfp
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i1,i32}} poison, i1 %ordered, 0
      %result = insertvalue {{i1,i32}} %first, i32 %flags, 1
      ret {{i1,i32}} %result
    }}''')
    for value in CASES:
        category = classify(value)
        _,exponent,integer,_ = components(value)
        invalid = bool(exponent and not integer) or category==0 or category==1 and op=='fcmps'
        flags = int(invalid and behavior=='strict')
        assert evaluate(program,(*words(value),*words(ONE)))==((int(category>=2),flags),set()),hex(value)


def test_scalable_x87_vp_comparison_and_classification():
    program=compile_ir('''
    declare <vscale x 1 x i1> @llvm.vp.fcmp.nxv1f80(<vscale x 1 x x86_fp80>, <vscale x 1 x x86_fp80>, metadata,
                                                  <vscale x 1 x i1>, i32)
    declare <vscale x 1 x i1> @llvm.vp.is.fpclass.nxv1f80(<vscale x 1 x x86_fp80>, i32 immarg,
                                                        <vscale x 1 x i1>, i32)
    define {i1,i1} @compute(i80 %raw, i1 %enabled, i32 %evl) vscale_range(2,2) {
      %a = bitcast i80 %raw to x86_fp80
      %data = insertelement <vscale x 1 x x86_fp80> zeroinitializer, x86_fp80 %a, i32 0
      %mask = insertelement <vscale x 1 x i1> zeroinitializer, i1 %enabled, i32 0
      %less = call <vscale x 1 x i1> @llvm.vp.fcmp.nxv1f80(<vscale x 1 x x86_fp80> %data,
          <vscale x 1 x x86_fp80> zeroinitializer, metadata !"olt", <vscale x 1 x i1> %mask, i32 %evl)
      %normal = call <vscale x 1 x i1> @llvm.vp.is.fpclass.nxv1f80(<vscale x 1 x x86_fp80> %data,
          i32 264, <vscale x 1 x i1> %mask, i32 %evl)
      %negative = extractelement <vscale x 1 x i1> %less, i32 0
      %normalized = extractelement <vscale x 1 x i1> %normal, i32 0
      %first = insertvalue {i1,i1} poison, i1 %negative, 0
      %result = insertvalue {i1,i1} %first, i1 %normalized, 1
      ret {i1,i1} %result
    }''')
    assert evaluate(program,(*words(SIGN|INTEGER_BIT),1,1))==((1,1),set())
    assert evaluate(program,(*words(INDEFINITE),1,2))==((0,0),set())
    assert evaluate(program,(*words(ONE),0,2))[1]=={'trap.poison_result'}
    assert evaluate(program,(*words(ONE),1,0))[1]=={'trap.poison_result'}


def test_x87_nofpclass_and_fast_math_keep_classification_before_flushing(tmp_path):
    source = '''
    define i1 @compute(i80 %bits) {
      %value = bitcast i80 %bits to x86_fp80
      %r = call i1 @nonzero(x86_fp80 nofpclass(nan sub) %value)
      ret i1 %r
    }
    define i1 @nonzero(x86_fp80 nofpclass(nan sub) %value) "denormal-fp-math"="positive-zero" {
      %ne = fcmp ninf one x86_fp80 %value, 0.0
      ret i1 %ne
    }'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(*words(INTEGER_BIT))==1
        assert machine.invoke(*words(ONE))==1
        assert machine.invoke(*words(0))==0
        for value in (1,INF,QNAN,(5<<64)|QUIET_BIT):
            with pytest.raises(WasmTrap,match='poison_result'):
                machine.invoke(*words(value))


@pytest.mark.parametrize('mode,expected',[('ieee',0),('preserve-sign',1),('positive-zero',1)])
def test_x87_compare_flushes_only_actual_subnormals(mode,expected):
    program = compile_ir(f'''
    define i1 @compute(i80 %bits) "denormal-fp-math"="{mode}" {{
      %value = bitcast i80 %bits to x86_fp80
      %zero = fcmp oeq x86_fp80 %value, 0.0
      ret i1 %zero
    }}''')
    assert evaluate(program,words(SIGN|1))==((expected,),set())
    assert evaluate(program,words(SIGN|INTEGER_BIT))==((0,),set())
