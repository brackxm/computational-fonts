# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Binary128 rounding, extrema, and canonicalization through LLVM IR."""

import pytest

from test_fp128_numeric import INF, ONE, QNAN, SIGN, words
from test_llvm import HERE, WasmTrap, compile_ir, evaluate, font


HALF = ONE-(1<<112)
TWO = ONE+(1<<112)
ONE_AND_HALF = ONE|(1<<111)
TWO_AND_HALF = TWO|(1<<110)


@pytest.mark.parametrize('extension',['ll','bc'])
def test_fp128_rounding_extrema_and_canonicalization_fixture(tmp_path,extension):
    source = HERE/'examples'/f'fp128-round-extrema.{extension}'
    with font(tmp_path,source,function='round_and_select',optimize=True) as machine:
        assert machine.invoke(*words(TWO_AND_HALF),*words(ONE))==(
            *words(TWO),*words(TWO_AND_HALF),*words(TWO_AND_HALF))
        assert machine.invoke(*words(SIGN|INF|1),*words(ONE))==(
            *words(QNAN),*words(ONE),*words(SIGN|QNAN|1))
        assert machine.invoke(*words(SIGN|HALF),*words(0))==(
            *words(SIGN),*words(0),*words(SIGN|HALF))
    with font(tmp_path,source,function='reduce') as machine:
        assert machine.invoke(*words(SIGN),*words(0),1,1,2)==(*words(0),*words(SIGN))
        assert machine.invoke(*words(ONE),*words(QNAN),1,1,1)==(*words(QNAN),*words(ONE))
        assert machine.invoke(*words(ONE),*words(0),1,1,0)==(*words(ONE),*words(INF))
    with font(tmp_path,source,function='predicated') as machine:
        args = (*words(SIGN|ONE_AND_HALF),*words(TWO_AND_HALF+1))
        assert machine.invoke(*args,1,1,2,0)==0xfffffffe
        assert machine.invoke(*args,1,1,2,1)==2
        for controls in ((1,0,2,1),(1,1,1,1)):
            with pytest.raises(WasmTrap,match='poison_result'):
                machine.invoke(*args,*controls)
    with font(tmp_path,source,function='atomic_max') as machine:
        assert machine.invoke(*words(INF|1),*words(ONE))==(*words(INF|1),*words(ONE))
        assert machine.invoke(*words(SIGN),*words(0))==(*words(SIGN),*words(0))


@pytest.mark.parametrize('mode,positive,negative',[
    ('tonearest',0,SIGN),('tonearestaway',ONE,SIGN|ONE),
    ('upward',ONE,SIGN),('downward',0,SIGN|ONE),('towardzero',0,SIGN),
])
def test_constrained_fp128_rint_reports_inexact(mode,positive,negative):
    program = compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare fp128 @llvm.experimental.constrained.rint.f128(fp128, metadata, metadata)
    declare i32 @fetestexcept(i32)
    define {{i128,i32}} @compute(i128 %raw) strictfp {{
      %x = bitcast i128 %raw to fp128
      %r = call fp128 @llvm.experimental.constrained.rint.f128(
          fp128 %x, metadata !"round.{mode}", metadata !"fpexcept.strict") strictfp
      %result = bitcast fp128 %r to i128
      %flags = call i32 @fetestexcept(i32 -1)
      %a = insertvalue {{i128,i32}} poison, i128 %result, 0
      %out = insertvalue {{i128,i32}} %a, i32 %flags, 1
      ret {{i128,i32}} %out
    }}''')
    assert evaluate(program,words(HALF))==((*words(positive),32),set())
    assert evaluate(program,words(SIGN|HALF))==((*words(negative),32),set())
    assert evaluate(program,words(INF|1))==((*words(QNAN),1),set())
    assert evaluate(program,words(ONE))==((*words(ONE),0),set())


@pytest.mark.parametrize('operation,metadata,rounded,flags',[
    ('llround','',3,0),('llrint','metadata !"round.tonearest", ',2,32),
])
def test_constrained_fp128_integer_rounding(operation,metadata,rounded,flags):
    name = 'llvm.experimental.constrained.'+operation+'.i64.f128'
    extra = ', metadata' if metadata else ''
    program = compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare i64 @{name}(fp128, metadata{extra})
    declare i32 @fetestexcept(i32)
    define {{i64,i32}} @compute(i128 %raw) strictfp {{
      %x = bitcast i128 %raw to fp128
      %r = call i64 @{name}(fp128 %x, {metadata}metadata !"fpexcept.strict") strictfp
      %flags = call i32 @fetestexcept(i32 -1)
      %a = insertvalue {{i64,i32}} poison, i64 %r, 0
      %out = insertvalue {{i64,i32}} %a, i32 %flags, 1
      ret {{i64,i32}} %out
    }}''')
    assert evaluate(program,words(TWO_AND_HALF))==((rounded,flags),set())
    assert evaluate(program,words(INF))==((0,1),set())


def test_fp128_canonicalize_flushes_output_subnormals_preserving_sign():
    program = compile_ir('''
    declare fp128 @llvm.canonicalize.f128(fp128)
    define i128 @compute(i128 %raw) "denormal-fp-math"="preserve-sign,ieee" "denormal-fp-math-f32"="ieee" {
      %x = bitcast i128 %raw to fp128
      %r = call fp128 @llvm.canonicalize.f128(fp128 %x)
      %bits = bitcast fp128 %r to i128
      ret i128 %bits
    }''')
    assert evaluate(program,words(SIGN|1))==(words(SIGN),set())
    assert evaluate(program,words(1<<112))==(words(1<<112),set())
    assert evaluate(program,words(SIGN|INF|257))==(words(SIGN|QNAN|257),set())


def test_constrained_fp128_minnum_signaling_nan_sets_invalid():
    program = compile_ir('''
    target triple = "x86_64-unknown-linux-gnu"
    declare fp128 @llvm.experimental.constrained.minnum.f128(fp128, fp128, metadata)
    declare i32 @fetestexcept(i32)
    define {i128,i32} @compute(i128 %raw) strictfp {
      %x = bitcast i128 %raw to fp128
      %r = call fp128 @llvm.experimental.constrained.minnum.f128(
          fp128 %x, fp128 1.0, metadata !"fpexcept.strict") strictfp
      %bits = bitcast fp128 %r to i128
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {i128,i32} poison, i128 %bits, 0
      %result = insertvalue {i128,i32} %first, i32 %flags, 1
      ret {i128,i32} %result
    }''')
    assert evaluate(program,words(QNAN|17))==((*words(ONE),0),set())
    assert evaluate(program,words(INF|17))==((*words(QNAN),1),set())
    assert evaluate(program,words(SIGN|1))==((*words(SIGN|1),0),set())
