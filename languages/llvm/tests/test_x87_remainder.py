# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Exact x87 remainder with literal divisors and widened operands."""

from random import Random

import pytest

from test_floating_remainder_f64 import widened_ir
from test_fp128_remainder import NARROW_INPUTS, widen_binary32
from test_llvm import HERE, LLVMError, compile_ir, evaluate, font
from test_x87_arithmetic import MAX_FINITE, THREE
from test_x87_convert import to_x87
from test_x87_numeric import CASES, INF, ONE, QNAN, SIGN, classify, components, words


EXAMPLE = HERE/'examples'/'x87-remainder.bc'


def remainder_reference(left,right):
    if classify(left)<2 or (left&(SIGN-1))==INF or classify(right)<2 or (right&(SIGN-1))==0:
        return QNAN
    sign = left&SIGN
    _,ae,ai,af = components(left)
    _,be,bi,bf = components(right)
    a,b = (ai<<63)|af,(bi<<63)|bf
    ae,be = ae or 1,be or 1
    unit = min(ae,be)
    dividend,divisor = a<<(ae-unit),b<<(be-unit)
    residual = dividend if (right&(SIGN-1))==INF else dividend%divisor
    if residual==0: return sign
    shift = residual.bit_length()-64
    exponent = unit+shift
    if exponent<=0:
        return sign|(residual<<(unit-1))
    if shift>0:
        assert residual % (1<<shift)==0
        significand = residual>>shift
    else:
        significand = residual<<-shift
    return sign|(exponent<<64)|significand


def test_literal_x87_remainder_shapes(tmp_path):
    with font(tmp_path,EXAMPLE.with_suffix('.ll'),function='literal',optimize=True) as machine:
        for value in (*CASES,MAX_FINITE,SIGN|MAX_FINITE,SIGN|THREE,SIGN|1):
            assert machine.invoke(*words(value))==words(remainder_reference(value,SIGN|THREE)),hex(value)


def test_widened_x87_remainder_shapes(tmp_path):
    with font(tmp_path,EXAMPLE,function='widened',optimize=True) as machine:
        for a,b in NARROW_INPUTS:
            expected = remainder_reference(to_x87(widen_binary32(a)),to_x87(widen_binary32(b)))
            assert machine.invoke(a,b)==words(expected),(hex(a),hex(b))


@pytest.mark.parametrize('divisor',[0,1,3,ONE,INF,QNAN|9])
def test_literal_x87_remainder_normalizes_and_preserves_exact_subnormals(divisor):
    source = EXAMPLE.with_suffix('.ll').read_text().replace('0xKC000C000000000000000',f'0xK{divisor:020X}')
    program=compile_ir(source,function='literal')
    rng=Random(14)
    samples = CASES+tuple(SIGN|bits for bits in CASES)+tuple(rng.getrandbits(80) for _ in range(30))
    for value in samples:
        result = words(remainder_reference(value,divisor))
        assert evaluate(program,words(value))==(result,set()),hex(value)


@pytest.mark.parametrize('behavior',['strict','ignore'])
def test_constrained_x87_remainder_uses_only_the_invalid_exception(behavior):
    program=compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare x86_fp80 @llvm.experimental.constrained.frem.f80(x86_fp80,x86_fp80,metadata,metadata)
    declare i32 @fetestexcept(i32)
    define {{i80,i32}} @compute(i80 %raw) strictfp {{
      %value = bitcast i80 %raw to x86_fp80
      %r = call x86_fp80 @llvm.experimental.constrained.frem.f80(x86_fp80 %value,
          x86_fp80 0xK00000000000000000003, metadata !"round.downward", metadata !"fpexcept.{behavior}") strictfp
      %bits = bitcast x86_fp80 %r to i80
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i80,i32}} poison, i80 %bits, 0
      %result = insertvalue {{i80,i32}} %first, i32 %flags, 1
      ret {{i80,i32}} %result
    }}''')
    for value in (*CASES,MAX_FINITE,SIGN|1):
        _,exp,integer,_ = components(value)
        invalid = value==INF or classify(value)==0 or bool(exp and not integer)
        result = (*words(remainder_reference(value,3)),int(behavior=='strict' and invalid))
        assert evaluate(program,words(value))==(result,set()),hex(value)


@pytest.mark.parametrize('variant',['constrained','vp'])
def test_widened_x87_remainder_in_constrained_and_vp_forms(variant):
    program=compile_ir(widened_ir(variant,width=80))
    controls = (1,1) if variant=='vp' else ()
    for a,b in NARROW_INPUTS:
        expected = words(remainder_reference(to_x87(widen_binary32(a)),to_x87(widen_binary32(b))))
        assert evaluate(program,(a,b,*controls))==(expected,set())
    if variant=='vp':
        assert evaluate(program,(0x3f800000,0x40000000,0,1))[1]=={'trap.poison_result'}
        assert evaluate(program,(0x3f800000,0x40000000,1,0))[1]=={'trap.poison_result'}


def test_scalable_x87_vp_remainder_uses_the_literal_and_evl():
    program=compile_ir('''
    declare <vscale x 1 x x86_fp80> @llvm.vp.frem.nxv1f80(<vscale x 1 x x86_fp80>, <vscale x 1 x x86_fp80>,
                                                        <vscale x 1 x i1>, i32)
    define i80 @compute(i80 %raw,i32 %evl) vscale_range(2,2) {
      %value = bitcast i80 %raw to x86_fp80
      %x = insertelement <vscale x 1 x x86_fp80> poison, x86_fp80 %value, i32 1
      %mask = insertelement <vscale x 1 x i1> zeroinitializer, i1 true, i32 1
      %r = call <vscale x 1 x x86_fp80> @llvm.vp.frem.nxv1f80(<vscale x 1 x x86_fp80> %x,
          <vscale x 1 x x86_fp80> splat (x86_fp80 0xKC000C000000000000000), <vscale x 1 x i1> %mask, i32 %evl)
      %lane = extractelement <vscale x 1 x x86_fp80> %r, i32 1
      %bits = bitcast x86_fp80 %lane to i80
      ret i80 %bits
    }''')
    assert evaluate(program,(*words(SIGN|MAX_FINITE),2))==(words(remainder_reference(SIGN|MAX_FINITE,THREE)),set())
    assert evaluate(program,(*words(SIGN|MAX_FINITE),1))[1]=={'trap.poison_result'}


def test_x87_literal_remainder_preserves_the_output_flush_mode():
    source = EXAMPLE.with_suffix('.ll').read_text().replace(
        '@literal(i80 %raw) {','@literal(i80 %raw) "denormal-fp-math"="preserve-sign,ieee" {')
    program=compile_ir(source,function='literal')
    assert evaluate(program,words(SIGN|1))==(words(SIGN),set())
    assert evaluate(program,words(ONE))==(words(ONE),set())


def test_x87_remainder_requires_a_supported_operand_profile():
    source = '''define i80 @compute(i80 %left,i80 %right) {
      %a = bitcast i80 %left to x86_fp80
      %b = bitcast i80 %right to x86_fp80
      %r = frem x86_fp80 %a, %b
      %bits = bitcast x86_fp80 %r to i80
      ret i80 %bits
    }'''
    with pytest.raises(LLVMError,match='x86_fp80 remainder requires literal divisors or two binary32 extensions'):
        compile_ir(source)
