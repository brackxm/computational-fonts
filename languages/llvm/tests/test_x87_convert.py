# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Precision and integer conversions for the explicit x87 significand."""

import pytest

from test_fp128_numeric import INF as QUAD_INF, ONE as QUAD_ONE, QNAN as QUAD_NAN, SIGN as QUAD_SIGN
from test_llvm import HERE, WasmTrap, compile_ir, evaluate, font
from test_x87_numeric import CASES, INF, INTEGER_BIT, MIN_NORMAL, ONE, QNAN, QUIET_BIT, SIGN, classify, components, words


EXAMPLE = HERE/'examples'/'x87-convert.bc'
MODES = ('tonearest','tonearestaway','upward','downward','towardzero')
I128_MASK = (1<<128)-1
BINARY64_ONE = 0x3ff0000000000000
BINARY64_INF = 0x7ff0000000000000
BINARY64_NAN = BINARY64_INF|(1<<51)


def round_bits(magnitude,discard,mode,negative):
    retained,tail = divmod(magnitude,1<<discard)
    if not tail:
        return retained
    if mode in ('tonearest','tonearestaway'):
        half = 1<<(discard-1)
        return retained+int(tail>half or tail==half and (mode=='tonearestaway' or retained&1))
    return retained+int((not negative and mode=='upward') or (negative and mode=='downward'))


def to_x87(quad,mode='tonearest'):
    negative = bool(quad&QUAD_SIGN)
    sign = SIGN if negative else 0
    mag = quad&(QUAD_SIGN-1)
    if mag>QUAD_INF:
        return QNAN
    rounded = round_bits(mag,49,mode,negative)
    exponent,fraction = divmod(rounded,INTEGER_BIT)
    return sign|(exponent<<64)|(INTEGER_BIT if exponent else 0)|fraction


def from_x87(bits):
    if classify(bits)<2:
        return QUAD_NAN
    negative,exponent,integer,fraction = components(bits)
    exponent = exponent or integer
    return (negative<<127)|(exponent<<112)|(fraction<<49)


def from_integer(integer,mode='tonearest'):
    if integer==0:
        return 0
    negative = integer<0
    magnitude = abs(integer)
    exponent = magnitude.bit_length()-1
    shift = exponent-63
    significand = round_bits(magnitude,shift,mode,negative) if shift>0 else magnitude<<-shift
    if significand==1<<64:
        exponent += 1
        significand >>= 1
    return (SIGN if negative else 0)|((16383+exponent)<<64)|significand


def test_x87_precision_conversions_shape(tmp_path):
    cases = ((0,0,0),(SIGN,0x8000000000000000,QUAD_SIGN),
             (1,0,1<<48),(INTEGER_BIT,0,(1<<112)-1),(MIN_NORMAL,0,1<<49),
             (ONE|1024,BINARY64_ONE,QUAD_ONE+(1<<48)),(ONE|1025,BINARY64_ONE+1,QUAD_ONE+(1<<48)+1),
             (INF,BINARY64_INF,QUAD_INF-1),(INF|5,BINARY64_NAN,QUAD_INF|5),(0x7fff<<64,BINARY64_NAN,QUAD_INF))
    with font(tmp_path,EXAMPLE,function='precision',optimize=True) as machine:
        for x87,double,quad in cases:
            result = (*words(from_x87(x87)),double,*words(to_x87(quad)))
            assert machine.invoke(*words(x87),*words(quad))==result,(hex(x87),hex(quad))


def test_x87_integer_and_binary64_extensions_shape(tmp_path):
    cases = ((0,0,0),(1,0x8000000000000000,SIGN),(2**64+1,BINARY64_ONE,ONE),
             (2**64+3,BINARY64_ONE+1,ONE|2048),((1<<127),1,((16383-1074)<<64)|INTEGER_BIT),
             (I128_MASK,BINARY64_INF,INF),(I128_MASK-1,BINARY64_NAN,QNAN))
    with font(tmp_path,EXAMPLE.with_suffix('.ll'),function='from_int_and_double') as machine:
        for raw,double,x87 in cases:
            signed = raw if raw<1<<127 else raw-(1<<128)
            expected = (*words(from_integer(signed)),*words(from_integer(raw)),*words(x87))
            assert machine.invoke(*words(raw),double)==expected,(hex(raw),hex(double))


@pytest.mark.parametrize('mode',MODES)
def test_x87_directed_narrowing_at_both_ends_of_the_exponent_range(mode):
    program=compile_ir(f'''
    declare x86_fp80 @llvm.fptrunc.round.f80.f128(fp128,metadata)
    define i80 @compute(i128 %bits) {{
      %q = bitcast i128 %bits to fp128
      %x = call x86_fp80 @llvm.fptrunc.round.f80.f128(fp128 %q,metadata !"round.{mode}")
      %r = bitcast x86_fp80 %x to i80
      ret i80 %r
    }}''')
    cases = (0,1,1<<48,(1<<48)+1,1<<49,(1<<112)-1,QUAD_ONE+(1<<48),
             QUAD_ONE+(3<<48),QUAD_INF-1,QUAD_INF,QUAD_NAN|9)
    for bits in cases:
        for sign in (0,QUAD_SIGN):
            value = bits|sign
            assert evaluate(program,words(value))==(words(to_x87(value,mode)),set()),hex(value)


@pytest.mark.parametrize('mode',MODES)
def test_constrained_integer_cast_to_x87_rounds_and_reports_inexact(mode):
    program=compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare x86_fp80 @llvm.experimental.constrained.sitofp.f80.i128(i128,metadata,metadata)
    declare i32 @fetestexcept(i32)
    define {{i80,i32}} @compute(i128 %value) strictfp {{
      %x = call x86_fp80 @llvm.experimental.constrained.sitofp.f80.i128(i128 %value,
          metadata !"round.{mode}", metadata !"fpexcept.strict") strictfp
      %bits = bitcast x86_fp80 %x to i80
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i80,i32}} poison, i80 %bits, 0
      %result = insertvalue {{i80,i32}} %first, i32 %flags, 1
      ret {{i80,i32}} %result
    }}''')
    for value in (0,1,2**64+1,-(2**64+1),2**64+3,-(2**64+3),-(1<<127),(1<<127)-1):
        discarded = max(0,abs(value).bit_length()-64)
        inexact = bool(value&((1<<discarded)-1))
        assert evaluate(program,words(value&I128_MASK))==((*words(from_integer(value,mode)),0x20 if inexact else 0),set())


def test_constrained_x87_extension_reports_invalid_for_unsupported_encodings():
    program=compile_ir('''
    target triple = "x86_64-unknown-linux-gnu"
    declare fp128 @llvm.experimental.constrained.fpext.f128.f80(x86_fp80,metadata)
    declare i32 @fetestexcept(i32)
    define {i128,i32} @compute(i80 %raw) strictfp {
      %x = bitcast i80 %raw to x86_fp80
      %q = call fp128 @llvm.experimental.constrained.fpext.f128.f80(x86_fp80 %x,
          metadata !"fpexcept.strict") strictfp
      %bits = bitcast fp128 %q to i128
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {i128,i32} poison, i128 %bits, 0
      %result = insertvalue {i128,i32} %first, i32 %flags, 1
      ret {i128,i32} %result
    }''')
    for value in CASES:
        _,exp,integer,_ = components(value)
        invalid = classify(value)==0 or bool(exp and not integer)
        assert evaluate(program,words(value))==((*words(from_x87(value)),int(invalid)),set()),hex(value)


def test_constrained_quad_to_x87_narrowing_updates_exception_flags():
    program=compile_ir('''
    target triple = "x86_64-unknown-linux-gnu"
    declare x86_fp80 @llvm.experimental.constrained.fptrunc.f80.f128(fp128,metadata,metadata)
    declare i32 @fetestexcept(i32)
    define {i80,i32} @compute(i128 %raw) strictfp {
      %q = bitcast i128 %raw to fp128
      %x = call x86_fp80 @llvm.experimental.constrained.fptrunc.f80.f128(fp128 %q,
          metadata !"round.tonearest", metadata !"fpexcept.strict") strictfp
      %bits = bitcast x86_fp80 %x to i80
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {i80,i32} poison, i80 %bits, 0
      %result = insertvalue {i80,i32} %first, i32 %flags, 1
      ret {i80,i32} %result
    }''')
    cases = ((QUAD_ONE,0),(QUAD_ONE+(1<<48),0x20),(1<<49,0),(QUAD_SIGN|(1<<48),0x30),
             (QUAD_INF-1,0x28),(QUAD_INF,0),(QUAD_INF|1,1),(QUAD_NAN|5,0))
    for value,flags in cases:
        assert evaluate(program,words(value))==((*words(to_x87(value)),flags),set()),hex(value)


def test_x87_to_quad_applies_distinct_input_and_output_denormal_modes():
    source = '''
    define i128 @compute(i80 %raw) "denormal-fp-math"="positive-zero,ieee" {
      %x = bitcast i80 %raw to x86_fp80
      %q = fpext x86_fp80 %x to fp128
      %r = bitcast fp128 %q to i128
      ret i128 %r
    }'''
    output_flush=compile_ir(source)
    input_flush=compile_ir(source.replace('positive-zero,ieee','ieee,preserve-sign'))
    assert evaluate(output_flush,words(SIGN|1))==(words(0),set())
    assert evaluate(input_flush,words(SIGN|1))==(words(QUAD_SIGN),set())
    for program in (output_flush,input_flush):
        assert evaluate(program,words(SIGN|INTEGER_BIT))==(words(QUAD_SIGN|(1<<112)),set())


def test_x87_integer_conversion_truncates_and_saturates(tmp_path):
    ordinary=compile_ir('''define i32 @compute(i80 %bits) {
      %x = bitcast i80 %bits to x86_fp80
      %result = fptosi x86_fp80 %x to i32
      ret i32 %result
    }''')
    half = (0x3ffe<<64)|INTEGER_BIT
    for value,result in ((ONE|QUIET_BIT,1),(SIGN|ONE|QUIET_BIT,0xffffffff),(SIGN|half,0),
                         (from_integer(-(1<<31)),0x80000000),(INTEGER_BIT,0)):
        assert evaluate(ordinary,words(value))==((result,),set())
    for value in (INF,QNAN,(5<<64)|QUIET_BIT,from_integer(1<<31)):
        assert evaluate(ordinary,words(value))[1]=={'trap.poison_result'}
    with font(tmp_path,EXAMPLE,function='saturate') as machine:
        assert machine.invoke(*words(from_integer((1<<32)-1)))==(0x7fffffff,0xffffffff)
        assert machine.invoke(*words(INF))==(0x7fffffff,0xffffffff)
        assert machine.invoke(*words(SIGN|INF))==(0x80000000,0)
        assert machine.invoke(*words(0x7fff<<64))==(0,0)


def test_constrained_x87_to_integer_distinguishes_invalid_and_inexact():
    program=compile_ir('''
    target triple = "x86_64-unknown-linux-gnu"
    declare i32 @llvm.experimental.constrained.fptosi.i32.f80(x86_fp80,metadata)
    declare i32 @fetestexcept(i32)
    define {i32,i32} @compute(i80 %raw,i1 %use) strictfp {
      %x = bitcast i80 %raw to x86_fp80
      %int = call i32 @llvm.experimental.constrained.fptosi.i32.f80(x86_fp80 %x,
          metadata !"fpexcept.strict") strictfp
      %kept = select i1 %use, i32 %int, i32 0
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {i32,i32} poison, i32 %kept, 0
      %result = insertvalue {i32,i32} %first, i32 %flags, 1
      ret {i32,i32} %result
    }''')
    for value,integer,flags in ((SIGN,0,0),(ONE,1,0),(ONE|QUIET_BIT,1,0x20),(INTEGER_BIT,0,0x20)):
        assert evaluate(program,(*words(value),1))==((integer,flags),set()),hex(value)
    for value in (INF,QNAN,(5<<64)|QUIET_BIT):
        assert evaluate(program,(*words(value),0))==((0,1),set()),hex(value)


@pytest.mark.parametrize('scalable',[False,True])
def test_x87_vp_precision_and_integer_casts_obey_both_controls(tmp_path,scalable):
    source = '''
    declare <2 x x86_fp80> @llvm.vp.sitofp.v2f80.v2i64(<2 x i64>,<2 x i1>,i32)
    declare <2 x double> @llvm.vp.fptrunc.v2f64.v2f80(<2 x x86_fp80>,<2 x i1>,i32)
    define i64 @compute(i64 %value,i1 %enabled,i32 %evl) {
      %ints = insertelement <2 x i64> poison, i64 %value, i32 0
      %mask = insertelement <2 x i1> zeroinitializer, i1 %enabled, i32 0
      %x = call <2 x x86_fp80> @llvm.vp.sitofp.v2f80.v2i64(<2 x i64> %ints,<2 x i1> %mask,i32 %evl)
      %d = call <2 x double> @llvm.vp.fptrunc.v2f64.v2f80(<2 x x86_fp80> %x,<2 x i1> %mask,i32 %evl)
      %lanes = bitcast <2 x double> %d to <2 x i64>
      %result = extractelement <2 x i64> %lanes, i32 0
      ret i64 %result
    }'''
    if scalable:
        source = source.replace('<2 x ','<vscale x 1 x ').replace('.v2','.nxv1')
        source = source.replace('i32 %evl) {','i32 %evl) vscale_range(2,2) {')
    with font(tmp_path,source) as machine:
        assert machine.invoke(-3,1,2)==0xc008000000000000
        assert machine.invoke(1,1,1)==BINARY64_ONE
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(1,0,2)
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(1,1,0)
