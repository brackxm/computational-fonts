# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Binary128 decomposition and exact exponent scaling."""

import pytest

from test_fp128_numeric import INF, ONE, QNAN, SIGN, words
from test_llvm import HERE, compile_ir, evaluate, font


HALF = ONE-(1<<112)


@pytest.mark.parametrize('extension',['ll','bc'])
def test_fp128_frexp_ldexp_roundtrip(tmp_path,extension):
    path = HERE/'examples'/f'fp128-exponents.{extension}'
    with font(tmp_path,path,optimize=True) as machine:
        assert machine.invoke(*words(SIGN|1),*words(INF-1))==(
            *words(SIGN|HALF),*words(ONE-1),(-16493)&65535,16384,
            *words(SIGN|1),*words(INF-1))
        assert machine.invoke(*words(SIGN),*words(SIGN|INF|17))==(
            *words(SIGN),*words(SIGN|QNAN|17),0,0,*words(SIGN),*words(SIGN|QNAN|17))


@pytest.mark.parametrize('mode,positive,negative',[
    ('tonearest',0,SIGN),('tonearestaway',1,SIGN|1),
    ('upward',1,SIGN),('downward',0,SIGN|1),('towardzero',0,SIGN),
])
def test_constrained_fp128_ldexp_flags(mode,positive,negative):
    program = compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare fp128 @llvm.experimental.constrained.ldexp.f128.i32(fp128, i32, metadata, metadata)
    declare i32 @fetestexcept(i32)
    define {{i128,i32}} @compute(i128 %raw, i32 %power) strictfp {{
      %x = bitcast i128 %raw to fp128
      %y = call fp128 @llvm.experimental.constrained.ldexp.f128.i32(
          fp128 %x, i32 %power, metadata !"round.{mode}", metadata !"fpexcept.strict") strictfp
      %bits = bitcast fp128 %y to i128
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i128,i32}} poison, i128 %bits, 0
      %out = insertvalue {{i128,i32}} %first, i32 %flags, 1
      ret {{i128,i32}} %out
    }}''')
    for before,after in ((1,positive),(SIGN|1,negative)):
        assert evaluate(program,(*words(before),0xffffffff))==((*words(after),0x30),set())
    assert evaluate(program,(*words(1),112))==((*words(1<<112),0),set())
    overflow = INF-1 if mode in ('downward','towardzero') else INF
    assert evaluate(program,(*words(INF-1),1))==((*words(overflow),0x28),set())
    assert evaluate(program,(*words(SIGN|INF|17),0x80000000))==((*words(SIGN|QNAN|17),1),set())


def test_fp128_ldexp_keeps_signed_i128_exponents():
    program = compile_ir('''
    declare fp128 @llvm.ldexp.f128.i128(fp128, i128)
    define i128 @compute(i128 %raw, i128 %power) {
      %x = bitcast i128 %raw to fp128
      %y = call fp128 @llvm.ldexp.f128.i128(fp128 %x, i128 %power)
      %bits = bitcast fp128 %y to i128
      ret i128 %bits
    }''')
    assert evaluate(program,(*words(SIGN|ONE),*words(SIGN)))==(words(SIGN),set())
    assert evaluate(program,(*words(ONE),*words(SIGN-1)))==(words(INF),set())
    assert evaluate(program,(*words(ONE),*words((1<<128)-1)))==(words(HALF),set())
    assert evaluate(program,(*words(SIGN|INF|17),*words(SIGN)))==(words(SIGN|INF|17),set())
