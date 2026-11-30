# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""PowerPC double-double integer conversions, including sparse low components."""

import math
import struct

import pytest

from test_llvm import HERE, WasmTrap, compile_ir, evaluate, font
from test_ppc_double_compare import INF, ONE, QNAN, SIGN, SNAN, words
from test_x87_arithmetic import MODES


EXAMPLE = HERE/'examples'/'ppc-double-integers.bc'
MASK64 = (1<<64)-1


def integer_words(value):
    return value&MASK64,(value>>64)&MASK64


def binary64_bits(value):
    return int.from_bytes(struct.pack('>d',value),'big')


def integer_components(value,mode='tonearest'):
    high = int(float(value))
    exact_low = value-high
    rounded_low = int(float(exact_low))
    if exact_low!=rounded_low:
        direction = math.inf if exact_low>rounded_low else -math.inf
        neighbor = int(math.nextafter(float(rounded_low),direction))
        prefer_neighbor = ((mode=='upward' and neighbor>rounded_low) or
                           (mode=='downward' and neighbor<rounded_low) or
                           (mode=='towardzero' and abs(high+neighbor)<abs(high+rounded_low)) or
                           (mode=='tonearestaway' and abs(neighbor-exact_low)==abs(rounded_low-exact_low)
                            and abs(high+neighbor)>abs(high+rounded_low)))
        if prefer_neighbor: rounded_low = neighbor
    total = high+rounded_low
    head = float(total)
    return binary64_bits(head),binary64_bits(float(total-int(head))),int(total!=value)


UNSIGNED_INPUTS = (0,1,(1<<53)+1,(1<<64)-1,(1<<126)+1,
                   (1<<125)+(1<<70)+(1<<17),(1<<128)-1)
SIGNED_CASES = (
    ((0,SNAN),0),((ONE,SIGN|1),0),((SIGN|ONE,1),0),
    ((0x47d0000000000000,ONE),(1<<126)+1),
    ((0x47e0000000000000,SIGN|ONE),(1<<127)-1),
    ((0xc7e0000000000000,ONE),-(1<<127)+1),
    ((0x43e0000000000000,SIGN|ONE),(1<<63)-1),
)


def test_ppc_double_unsigned_i128_cast_shapes(tmp_path):
    with font(tmp_path,EXAMPLE,function='from_unsigned',optimize=True) as machine:
        for value in UNSIGNED_INPUTS:
            high,low,_ = integer_components(value)
            assert machine.invoke(*integer_words(value))==(high,low)


def test_ppc_double_signed_i128_conversion_shapes(tmp_path):
    with font(tmp_path,EXAMPLE.with_suffix('.ll'),function='to_signed',optimize=True) as machine:
        for pair,expected in SIGNED_CASES:
            assert machine.invoke(*words(pair))==integer_words(expected)
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(*words((0xc7e0000000000000,SIGN|ONE)))


@pytest.mark.parametrize('mode',MODES)
@pytest.mark.parametrize('signed',[False,True])
def test_constrained_ppc_double_integer_rounding_uses_total_sign(mode,signed):
    op = 'sitofp' if signed else 'uitofp'
    name = f'@llvm.experimental.constrained.{op}.ppcf128.i128'
    program = compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare ppc_fp128 {name}(i128,metadata,metadata)
    declare i32 @fetestexcept(i32)
    define {{i128,i32}} @compute(i128 %value) strictfp {{
      %converted = call ppc_fp128 {name}(i128 %value,metadata !"round.{mode}",metadata !"fpexcept.strict") strictfp
      %raw = bitcast ppc_fp128 %converted to i128
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i128,i32}} poison,i128 %raw,0
      %result = insertvalue {{i128,i32}} %first,i32 %flags,1
      ret {{i128,i32}} %result
    }}''')
    base,error = 1<<125,(1<<70)+(1<<17)
    values = (base+error,base-error,base+error+1,base+(1<<72)-1,(1<<126)+1)
    if signed: values += tuple(-value for value in values)
    for value in values:
        high,low,inexact = integer_components(value,mode)
        assert evaluate(program,integer_words(value))==((high,low,0x20*inexact),set()),(mode,value)


def test_ppc_double_integer_cast_uses_dynamic_rounding():
    program = compile_ir('''
    target triple = "x86_64-unknown-linux-gnu"
    declare void @llvm.set.rounding(i32)
    declare ppc_fp128 @llvm.experimental.constrained.sitofp.ppcf128.i128(i128,metadata,metadata)
    define i128 @compute(i128 %value,i32 %mode) strictfp {
      call void @llvm.set.rounding(i32 %mode) strictfp
      %r = call ppc_fp128 @llvm.experimental.constrained.sitofp.ppcf128.i128(i128 %value,
          metadata !"round.dynamic",metadata !"fpexcept.ignore") strictfp
      %bits = bitcast ppc_fp128 %r to i128
      ret i128 %bits
    }''')
    base,error = 1<<125,(1<<70)+(1<<17)
    for mode,policy in enumerate(('towardzero','tonearest','upward','downward','tonearestaway')):
        for value in (base-error,base+error,-base-error,-base+error):
            high,low,_ = integer_components(value,policy)
            assert evaluate(program,(*integer_words(value),mode))==((high,low),set())


@pytest.mark.parametrize('behavior',['strict','ignore'])
def test_constrained_ppc_double_to_integer_preserves_sparse_fractional_bits(behavior):
    program = compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare i64 @llvm.experimental.constrained.fptosi.i64.ppcf128(ppc_fp128,metadata)
    declare i32 @fetestexcept(i32)
    define {{i64,i32}} @compute(i128 %bits) strictfp {{
      %value = bitcast i128 %bits to ppc_fp128
      %result = call i64 @llvm.experimental.constrained.fptosi.i64.ppcf128(
          ppc_fp128 %value,metadata !"fpexcept.{behavior}") strictfp
      %defined = freeze i64 %result
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i64,i32}} poison,i64 %defined,0
      %out = insertvalue {{i64,i32}} %first,i32 %flags,1
      ret {{i64,i32}} %out
    }}''')
    cases = (((ONE,SIGN|1),0,0x20),((ONE,1),1,0x20),((SIGN|ONE,1),0,0x20),
             ((0,SNAN),0,0),((0x43e0000000000000,SIGN|ONE),(1<<63)-1,0),
             ((0x43e0000000000000,0),0,1),((INF,0),0,1),((ONE,QNAN),0,1))
    for raw,expected,flags in cases:
        assert evaluate(program,words(raw))==((expected,flags if behavior=='strict' else 0),set())


def test_ppc_double_saturation_clamps_after_truncating_the_sum():
    source = '''
    declare i8 @llvm.fptosi.sat.i8.ppcf128(ppc_fp128)
    declare i8 @llvm.fptoui.sat.i8.ppcf128(ppc_fp128)
    define {i8,i8} @compute(i128 %raw) {
      %value = bitcast i128 %raw to ppc_fp128
      %signed = call i8 @llvm.fptosi.sat.i8.ppcf128(ppc_fp128 %value)
      %unsigned = call i8 @llvm.fptoui.sat.i8.ppcf128(ppc_fp128 %value)
      %a = insertvalue {i8,i8} poison,i8 %signed,0
      %out = insertvalue {i8,i8} %a,i8 %unsigned,1
      ret {i8,i8} %out
    }'''
    program = compile_ir(source)
    cases = (((ONE,SIGN|1),(0,0)),((binary64_bits(128),SIGN|1),(127,127)),
             ((binary64_bits(129),0),(127,129)),((binary64_bits(-128),1),(129,0)),
             ((INF,0),(127,255)),((SIGN|INF,0),(128,0)),((QNAN,0),(0,0)))
    for pair,expected in cases:
        assert evaluate(program,words(pair))==(expected,set())
    source = source.replace('@compute(i128 %raw) {','@compute(i128 %raw) "denormal-fp-math"="ieee,positive-zero" {')
    program = compile_ir(source)
    assert evaluate(program,words((ONE,1)))==((0,0),set())


def test_ppc_double_unsigned_conversion_accepts_a_negative_residual():
    program = compile_ir('''
    define i64 @compute(i128 %raw) {
      %value = bitcast i128 %raw to ppc_fp128
      %r = fptoui ppc_fp128 %value to i64
      ret i64 %r
    }''')
    for exponent in (53,63,64):
        pair = binary64_bits(1<<exponent),SIGN|ONE
        assert evaluate(program,words(pair))==(((1<<exponent)-1,),set())
    assert evaluate(program,words((SIGN|ONE,0)))[1]=={'trap.poison_result'}


@pytest.mark.parametrize('scalable',[False,True])
def test_ppc_double_vp_integer_roundtrip_uses_both_components(scalable):
    shape,count,attrs = ('nxv1','vscale x 1','vscale_range(2,2)') if scalable else ('v2','2','')
    integer,floating,mask = (f'<{count} x {typ}>' for typ in ('i64','ppc_fp128','i1'))
    to_float = f'@llvm.vp.sitofp.{shape}ppcf128.{shape}i64'
    to_integer = f'@llvm.vp.fptosi.{shape}i64.{shape}ppcf128'
    program = compile_ir(f'''
    declare {floating} {to_float}({integer},{mask},i32)
    declare {integer} {to_integer}({floating},{mask},i32)
    define i64 @compute(i64 %value,i1 %enabled,i32 %evl) {attrs} {{
      %values = insertelement {integer} poison,i64 %value,i32 1
      %mask = insertelement {mask} zeroinitializer,i1 %enabled,i32 1
      %f = call {floating} {to_float}({integer} %values,{mask} %mask,i32 %evl)
      %i = call {integer} {to_integer}({floating} %f,{mask} %mask,i32 %evl)
      %r = extractelement {integer} %i,i32 1
      ret i64 %r
    }}''')
    for value in ((1<<63)-1,1<<63,MASK64):
        assert evaluate(program,(value,1,2))==((value,),set())
    assert evaluate(program,(1,1,1))[1]=={'trap.poison_result'}
    assert evaluate(program,(1,0,2))[1]=={'trap.poison_result'}
