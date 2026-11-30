# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Binary128 comparisons, class contracts, and precision casts."""

import pytest

from test_llvm import HERE, WasmTrap, compile_ir, evaluate, font


SIGN = 1 << 127
INF = 0x7fff << 112
ONE = 0x3fff << 112
QNAN = INF | (1 << 111)


def words(bits):
    return bits & ((1 << 64) - 1), bits >> 64


@pytest.mark.parametrize('extension',['ll','bc'])
def test_fp128_numeric_text_and_bitcode(tmp_path,extension):
    source = HERE/'examples'/f'fp128-numeric.{extension}'
    with font(tmp_path,source,function='compare',optimize=True) as machine:
        assert machine.invoke(*words(ONE),*words(ONE+1))==(1,0,0)
        assert machine.invoke(*words(SIGN|1),*words(0))==(1,0,1)
        assert machine.invoke(*words(SIGN),*words(0))==(0,0,0)
        assert machine.invoke(*words(INF+1),*words(ONE))==(0,1,0)
    with font(tmp_path,source,function='convert') as machine:
        assert machine.invoke(1,*words(ONE+1))==(*words((16383-1074)<<112),0x3ff0000000000001)
        assert machine.invoke(0x8000000000000000,*words(1))==(*words(SIGN),1)
        assert machine.invoke(0x7ff0000000000001,*words(INF))==(*words(QNAN),0x7ff0000000000000)
    with font(tmp_path,source,function='predicated') as machine:
        pair = (*words(SIGN|1),*words(ONE+1))
        assert machine.invoke(*pair,1,1,2,0)==(*words(SIGN),1,1)
        assert machine.invoke(*pair,1,1,2,1)==(*words(ONE),0,0)
        for controls in ((1,0,2,1),(1,1,1,1)):
            with pytest.raises(WasmTrap,match='poison_result'):
                machine.invoke(*pair,*controls)


def test_fp128_all_classes_and_nofpclass_contract():
    inputs = (INF|1,SIGN|QNAN|1,SIGN|INF,SIGN|ONE,SIGN|1,SIGN,0,1,ONE,INF)
    for index,example in enumerate(inputs):
        program = compile_ir(f'''
        declare i1 @llvm.is.fpclass.f128(fp128, i32 immarg)
        define i1 @compute(i128 %bits) {{
          %value = bitcast i128 %bits to fp128
          %r = call i1 @llvm.is.fpclass.f128(fp128 %value, i32 {1<<index})
          ret i1 %r
        }}''')
        for bits in inputs:
            assert evaluate(program,words(bits))==((int(bits==example),),set())
    program = compile_ir('''
    define internal fp128 @identity(fp128 nofpclass(nan sub) %value) {
      ret fp128 %value
    }
    define i128 @compute(i128 %bits) {
      %value = bitcast i128 %bits to fp128
      %r = call fp128 @identity(fp128 %value)
      %result = bitcast fp128 %r to i128
      ret i128 %result
    }''',function='compute')
    assert evaluate(program,words(ONE+1))==(words(ONE+1),set())
    for bad in (INF+1,SIGN|QNAN,1,SIGN|1):
        assert 'trap.poison_result' in evaluate(program,words(bad))[1]


@pytest.mark.parametrize('rounding,positive,negative',[
    ('tonearest',0x3c00,0xbc00), ('tonearestaway',0x3c01,0xbc01),
    ('towardzero',0x3c00,0xbc00), ('upward',0x3c01,0xbc00), ('downward',0x3c00,0xbc01),
])
def test_fp128_direct_rounding_to_half(rounding,positive,negative):
    program = compile_ir(f'''
    declare half @llvm.fptrunc.round.f16.f128(fp128, metadata)
    define i16 @compute(i128 %bits) {{
      %value = bitcast i128 %bits to fp128
      %r = call half @llvm.fptrunc.round.f16.f128(fp128 %value, metadata !"round.{rounding}")
      %result = bitcast half %r to i16
      ret i16 %result
    }}''')
    midpoint = ONE+(1<<101)
    assert evaluate(program,words(midpoint))==((positive,),set())
    assert evaluate(program,words(SIGN|midpoint))==((negative,),set())
    if rounding=='tonearest':
        assert evaluate(program,words(midpoint+1))==((0x3c01,),set())
        assert evaluate(program,words(midpoint-1))==((0x3c00,),set())


@pytest.mark.parametrize('operation,quiet_invalid',[('fcmp',0),('fcmps',1)])
def test_constrained_fp128_comparison_raises_invalid(operation,quiet_invalid):
    program = compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare i1 @llvm.experimental.constrained.{operation}.f128(fp128, fp128, metadata, metadata)
    declare i32 @fetestexcept(i32)
    define {{i1,i32}} @compute(i128 %bits) strictfp {{
      %value = bitcast i128 %bits to fp128
      %r = call i1 @llvm.experimental.constrained.{operation}.f128(
          fp128 %value, fp128 0.0, metadata !"uno", metadata !"fpexcept.strict") strictfp
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i1,i32}} poison, i1 %r, 0
      %result = insertvalue {{i1,i32}} %first, i32 %flags, 1
      ret {{i1,i32}} %result
    }}''')
    assert evaluate(program,words(ONE))==((0,0),set())
    assert evaluate(program,words(INF|1))==((1,1),set())
    assert evaluate(program,words(QNAN))==((1,quiet_invalid),set())


def test_constrained_precision_casts_report_fp128_status():
    widen = compile_ir('''
    target triple = "x86_64-unknown-linux-gnu"
    declare fp128 @llvm.experimental.constrained.fpext.f128.f32(float, metadata)
    declare i32 @fetestexcept(i32)
    define {i128,i32} @compute(i32 %bits) strictfp "denormal-fp-math-f32"="ieee,preserve-sign" {
      %value = bitcast i32 %bits to float
      %r = call fp128 @llvm.experimental.constrained.fpext.f128.f32(
          float %value, metadata !"fpexcept.strict") strictfp
      %raw = bitcast fp128 %r to i128
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {i128,i32} poison, i128 %raw, 0
      %result = insertvalue {i128,i32} %first, i32 %flags, 1
      ret {i128,i32} %result
    }''')
    assert evaluate(widen,(0x80000001,))==((*words(SIGN),0),set())
    assert evaluate(widen,(0x7f800001,))==((*words(QNAN),1),set())
    narrow = compile_ir('''
    target triple = "x86_64-unknown-linux-gnu"
    declare double @llvm.experimental.constrained.fptrunc.f64.f128(fp128, metadata, metadata)
    declare i32 @fetestexcept(i32)
    define {i64,i32} @compute(i128 %bits) strictfp {
      %value = bitcast i128 %bits to fp128
      %r = call double @llvm.experimental.constrained.fptrunc.f64.f128(
          fp128 %value, metadata !"round.tonearest", metadata !"fpexcept.strict") strictfp
      %raw = bitcast double %r to i64
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {i64,i32} poison, i64 %raw, 0
      %result = insertvalue {i64,i32} %first, i32 %flags, 1
      ret {i64,i32} %result
    }''')
    assert evaluate(narrow,words((16383-1074)<<112))==((1,0),set())
    assert evaluate(narrow,words((16383-1075)<<112))==((0,0x30),set())
    assert evaluate(narrow,words((16383+1024)<<112))==((0x7ff0000000000000,0x28),set())
    assert evaluate(narrow,words(INF|1))==((0x7ff8000000000000,1),set())
