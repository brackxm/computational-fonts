# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Full-width binary128 division against an exact integer-ratio reference."""

from random import Random

import pytest

from test_fp128_numeric import INF, ONE, QNAN, SIGN, words
from test_llvm import HERE, Limits, compile_ir, evaluate, font


BIAS = 16383
FRACTION_BITS = 112
MIN_NORMAL = 1<<FRACTION_BITS
QUIET_BIT = MIN_NORMAL>>1
TWO = ONE+MIN_NORMAL
THREE = TWO+QUIET_BIT
HALF = ONE-MIN_NORMAL
MAX_FINITE = INF-1
DIVISION_LIMITS = Limits(max_gates=32000)
FIXTURE = HERE/'examples'/'fp128-divide.bc'
CASES = (
    (ONE,ONE),(ONE,THREE),(SIGN|ONE,THREE),(ONE,ONE+1),(ONE+1,ONE-1),
    (3,TWO),(1,TWO),(SIGN|1,TWO),(MIN_NORMAL,TWO),(MIN_NORMAL-1,ONE-1),
    (MAX_FINITE,HALF),(SIGN|MAX_FINITE,HALF),(MAX_FINITE,1),(1,MAX_FINITE),
    (ONE,SIGN),(SIGN|ONE,0),(SIGN,0),(SIGN,TWO),(ONE,SIGN|INF),
    (INF,0),(INF,INF),(SIGN|INF,TWO),(INF|1,ONE),(ONE,SIGN|QNAN),
)


def significand(value):
    exponent,fraction = divmod(value,MIN_NORMAL)
    return fraction+(MIN_NORMAL if exponent else 0),(exponent or 1)-BIAS


def scale_ratio(numerator,denominator,shift):
    if shift>=0:
        return numerator<<shift,denominator
    return numerator,denominator<<-shift


def divide_reference(left,right,mode='tonearest'):
    sign = (left^right)&SIGN
    a,b = left&(SIGN-1),right&(SIGN-1)
    if a>INF or b>INF:
        signaling = any(value>INF and (value&QUIET_BIT)==0 for value in (a,b))
        return QNAN,int(signaling)
    if a==b and a in (0,INF):
        return QNAN,1
    if a==INF or b==0:
        return sign|INF,4 if a!=INF else 0
    if a==0 or b==INF:
        return sign,0

    numerator,exp_a = significand(a)
    denominator,exp_b = significand(b)
    numerator,denominator = scale_ratio(numerator,denominator,exp_a-exp_b)
    exponent = numerator.bit_length()-denominator.bit_length()
    a_scaled,b_scaled = scale_ratio(numerator,denominator,-exponent)
    exponent -= a_scaled<b_scaled
    away = (mode=='downward' and sign!=0) or (mode=='upward' and sign==0)
    nearest = mode in ('tonearest','tonearestaway')

    def round_at(exp):
        n,d = scale_ratio(numerator,denominator,FRACTION_BITS-exp)
        value,rem = divmod(n,d)
        midpoint_up = 2*rem==d and (value&1 or mode=='tonearestaway')
        if rem and (away or nearest and (2*rem>d or midpoint_up)):
            value += 1
        return value,rem!=0

    rounded,lost = round_at(exponent)
    rounded_exponent = exponent+(rounded==2*MIN_NORMAL)
    if rounded_exponent>BIAS:
        return sign|(INF if nearest or away else MAX_FINITE),0x28
    if exponent<1-BIAS:
        magnitude,lost = round_at(1-BIAS)
        tiny = rounded_exponent<1-BIAS
        return sign|magnitude,(0x30 if tiny else 0x20) if lost else 0
    magnitude = ((exponent+BIAS-1)<<FRACTION_BITS)+rounded
    return sign|magnitude,0x20 if lost else 0


def test_full_dynamic_division_executes_in_harfbuzz(tmp_path):
    with font(tmp_path,FIXTURE,limits=DIVISION_LIMITS,optimize=True) as machine:
        assert machine.manifest['abi']=='wasm-gsub-registers-v2'
        for a,b in CASES:
            assert machine.invoke(*words(a),*words(b))==words(divide_reference(a,b)[0]),(hex(a),hex(b))


@pytest.mark.parametrize('mode,exceptions',[
    ('tonearest','strict'),('tonearestaway','strict'),('upward','strict'),
    ('downward','strict'),('towardzero','strict'),('upward','ignore'),
])
def test_fp128_constrained_division_rounds_and_reports_flags(mode,exceptions):
    program=compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare fp128 @llvm.experimental.constrained.fdiv.f128(fp128,fp128,metadata,metadata)
    declare i32 @fetestexcept(i32)
    define {{i128,i32}} @compute(i128 %left, i128 %right) strictfp {{
      %a = bitcast i128 %left to fp128
      %b = bitcast i128 %right to fp128
      %quotient = call fp128 @llvm.experimental.constrained.fdiv.f128(fp128 %a,fp128 %b,
          metadata !"round.{mode}", metadata !"fpexcept.{exceptions}") strictfp
      %bits = bitcast fp128 %quotient to i128
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i128,i32}} poison, i128 %bits, 0
      %both = insertvalue {{i128,i32}} %first, i32 %flags, 1
      ret {{i128,i32}} %both
    }}''',limits=DIVISION_LIMITS)
    random = Random(192)
    cases = CASES+tuple((random.getrandbits(128),random.getrandbits(128)) for _ in range(24))
    for a,b in cases:
        expected,flags = divide_reference(a,b,mode)
        observed_flags = flags if exceptions=='strict' else 0
        assert evaluate(program,(*words(a),*words(b)))==((*words(expected),observed_flags),set()),(hex(a),hex(b))


def test_full_dynamic_division_applies_static_denormal_modes():
    source = FIXTURE.with_suffix('.ll').read_text().replace(
        'i128 %right) {','i128 %right) "denormal-fp-math"="positive-zero,preserve-sign" {')
    program = compile_ir(source,limits=DIVISION_LIMITS)
    assert evaluate(program,(*words(SIGN|1),*words(1)))==(words(QNAN),set())
    assert evaluate(program,(*words(ONE),*words(SIGN|1)))==(words(SIGN|INF),set())
    assert evaluate(program,(*words(SIGN|MIN_NORMAL),*words(TWO)))==(words(0),set())


def test_fp128_self_division_fits_the_default_gate_limit():
    source = FIXTURE.with_suffix('.ll').read_text().replace('fdiv fp128 %a, %b','fdiv fp128 %a, %a')
    program = compile_ir(source)
    for a,expected in ((1,ONE),(SIGN|MAX_FINITE,ONE),(SIGN,QNAN),(INF,QNAN),(INF|1,QNAN)):
        assert evaluate(program,(*words(a),*words(0)))==(words(expected),set())


@pytest.mark.parametrize('scalable',[False,True])
def test_fp128_predicated_division_obeys_mask_and_evl(scalable):
    shape,lanes,attrs = ('nxv1','vscale x 1',' vscale_range(2,2)') if scalable else ('v2','2','')
    vector,mask = f'<{lanes} x fp128>',f'<{lanes} x i1>'
    intrinsic = f'@llvm.vp.fdiv.{shape}f128'
    program=compile_ir(f'''
    declare {vector} {intrinsic}({vector},{vector},{mask},i32)
    define i128 @compute(i128 %left, i128 %right, i1 %enabled, i32 %length){attrs} {{
      %a = bitcast i128 %left to fp128
      %b = bitcast i128 %right to fp128
      %x = insertelement {vector} poison, fp128 %a, i32 0
      %y = insertelement {vector} poison, fp128 %b, i32 0
      %mask = insertelement {mask} zeroinitializer, i1 %enabled, i32 0
      %quotients = call {vector} {intrinsic}({vector} %x,{vector} %y,{mask} %mask,i32 %length)
      %value = extractelement {vector} %quotients, i32 0
      %bits = bitcast fp128 %value to i128
      ret i128 %bits
    }}''',limits=DIVISION_LIMITS)
    args = (*words(ONE),*words(THREE))
    assert evaluate(program,(*args,1,2))==(words(divide_reference(ONE,THREE)[0]),set())
    assert evaluate(program,(*args,0,2))[1]=={'trap.poison_result'}
    assert evaluate(program,(*args,1,0))[1]=={'trap.poison_result'}
