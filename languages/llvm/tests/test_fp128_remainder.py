# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Exact binary128 remainder with literal divisors and widened operands."""

from random import Random

import pytest

from test_floating_remainder_f64 import widened_ir
from test_fp128_divide import BIAS, HALF, MIN_NORMAL, THREE, significand
from test_fp128_numeric import INF, ONE, QNAN, SIGN, words
from test_llvm import HERE, LLVMError, compile_ir, evaluate, font


FIXTURE = HERE/'examples'/'fp128-remainder.bc'
WIDE_INPUTS = (0,SIGN,1,SIGN|1,3,MIN_NORMAL-1,MIN_NORMAL,HALF,ONE,THREE,SIGN|THREE,
               THREE+1,SIGN|(THREE+1),INF-1,SIGN|(INF-1),INF,SIGN|INF,INF|1,QNAN|11)
NARROW_INPUTS = ((0,0),(0x40e00000,0xc0000000),(0xc0800000,0x40000000),
                 (0x7f7fffff,3),(0x00800000,0x007fffff),(0x80000007,3),
                 (0xc0500000,0x7f800000),(0x7f800000,0x3f800000),(0x3f800000,0x7f800001))


def remainder_reference(left,right):
    sign = left&SIGN
    a,b = left&(SIGN-1),right&(SIGN-1)
    if a>=INF or b>INF or b==0:
        return QNAN
    if a<b:
        return left
    sa,ea = significand(a)
    sb,eb = significand(b)
    unit = min(ea,eb)
    residue = (sa<<(ea-unit)) % (sb<<(eb-unit))
    if residue==0:
        return sign
    exponent = unit+residue.bit_length()-113
    if exponent<1-BIAS:
        return sign | (residue<<(unit-(1-BIAS)))
    shift = residue.bit_length()-113
    if shift>0:
        assert (residue&((1<<shift)-1))==0
        mantissa = residue>>shift
    else:
        mantissa = residue<<-shift
    return sign | (((exponent+BIAS-1)<<112)+mantissa)


def widen_binary32(bits):
    sign = (bits>>31)<<127
    exp,fraction = divmod(bits&0x7fffffff,1<<23)
    if exp==255:
        return sign|INF|(fraction<<89)
    if exp:
        return sign|((exp-127+BIAS)<<112)|(fraction<<89)
    if not fraction:
        return sign
    msb = fraction.bit_length()-1
    return sign|((msb-149+BIAS)<<112)|((fraction<<(112-msb))&(MIN_NORMAL-1))


def test_binary128_remainder_with_literal_divisor_shapes(tmp_path):
    with font(tmp_path,FIXTURE.with_suffix('.ll'),function='literal',optimize=True) as machine:
        for bits in WIDE_INPUTS:
            assert machine.invoke(*words(bits))==words(remainder_reference(bits,SIGN|THREE)),hex(bits)


def test_binary128_remainder_of_two_widened_binary32_values_shapes(tmp_path):
    with font(tmp_path,FIXTURE,function='widened',optimize=True) as machine:
        for a,b in NARROW_INPUTS:
            expected = remainder_reference(widen_binary32(a),widen_binary32(b))
            assert machine.invoke(a,b)==words(expected),(hex(a),hex(b))


@pytest.mark.parametrize('variant',['constrained','vp'])
def test_widened_binary128_remainder_in_constrained_and_vp_forms(variant):
    attributes = '"denormal-fp-math"="positive-zero" "denormal-fp-math-f32"="ieee"'
    program=compile_ir(widened_ir(variant,attributes,width=128))
    controls = (1,1) if variant=='vp' else ()
    for a,b in NARROW_INPUTS:
        result = words(remainder_reference(widen_binary32(a),widen_binary32(b)))
        assert evaluate(program,(a,b,*controls))==(result,set()),(hex(a),hex(b))


@pytest.mark.parametrize('divisor',[1,3,INF,0,0x400A11E0000000000000000000000000])
def test_literal_binary128_remainder_preserves_exact_subnormals_and_sign(divisor):
    source=FIXTURE.with_suffix('.ll').read_text().replace('-3.0',f'f0x{divisor:032X}')
    program=compile_ir(source,function='literal')
    random=Random(17)
    cases=WIDE_INPUTS+tuple(random.getrandbits(128) for _ in range(18))
    for bits in cases:
        assert evaluate(program,words(bits))==(words(remainder_reference(bits,divisor)),set()),hex(bits)


def test_constrained_fp128_remainder_raises_only_invalid():
    program=compile_ir('''
    target triple = "x86_64-unknown-linux-gnu"
    declare fp128 @llvm.experimental.constrained.frem.f128(fp128,fp128,metadata,metadata)
    declare i32 @fetestexcept(i32)
    define {i128,i32} @compute(i128 %bits) strictfp {
      %value = bitcast i128 %bits to fp128
      %remainder = call fp128 @llvm.experimental.constrained.frem.f128(fp128 %value,fp128 f0x00000000000000000000000000000003,
          metadata !"round.downward", metadata !"fpexcept.strict") strictfp
      %raw = bitcast fp128 %remainder to i128
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {i128,i32} poison, i128 %raw, 0
      %both = insertvalue {i128,i32} %first, i32 %flags, 1
      ret {i128,i32} %both
    }''')
    for bits in WIDE_INPUTS:
        invalid = bits in (INF,SIGN|INF,INF|1)
        assert evaluate(program,words(bits))==((*words(remainder_reference(bits,3)),int(invalid)),set())


def test_vp_binary128_remainder_obeys_mask_and_evl():
    program=compile_ir('''
    declare <2 x fp128> @llvm.vp.frem.v2f128(<2 x fp128>, <2 x fp128>, <2 x i1>, i32)
    define i128 @compute(i128 %bits, i1 %enabled, i32 %length) {
      %value = bitcast i128 %bits to fp128
      %lanes = insertelement <2 x fp128> poison, fp128 %value, i32 0
      %mask = insertelement <2 x i1> zeroinitializer, i1 %enabled, i32 0
      %remainder = call <2 x fp128> @llvm.vp.frem.v2f128(<2 x fp128> %lanes,
          <2 x fp128> <fp128 -3.0, fp128 poison>, <2 x i1> %mask, i32 %length)
      %lane = extractelement <2 x fp128> %remainder, i32 0
      %raw = bitcast fp128 %lane to i128
      ret i128 %raw
    }''')
    args=words(SIGN|(INF-1))
    assert evaluate(program,(*args,1,1))==(words(remainder_reference(SIGN|(INF-1),THREE)),set())
    assert evaluate(program,(*args,0,1))[1]=={'trap.poison_result'}
    assert evaluate(program,(*args,1,0))[1]=={'trap.poison_result'}


def test_binary128_remainder_checks_runtime_operand_profile():
    source=FIXTURE.with_suffix('.ll').read_text().replace('frem fp128 %value, -3.0','frem fp128 %value, %value')
    with pytest.raises(LLVMError,match='binary128 remainder requires literal divisors or two binary32 extensions'):
        compile_ir(source,function='literal',optimize=True)
