# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Binary128 conversions to and from signed and unsigned integers."""

import pytest

from test_fp128_numeric import INF, ONE, QNAN, SIGN, words
from test_llvm import HERE, WasmTrap, compile_ir, evaluate, font


@pytest.mark.parametrize('extension',['ll','bc'])
def test_fp128_integer_casts_text_and_bitcode(tmp_path,extension):
    source = HERE/'examples'/f'fp128-numeric.{extension}'
    with font(tmp_path,source,function='integers',optimize=True) as machine:
        start = 1<<113
        rounded = (16383+113)<<112
        assert machine.invoke(*words(start+1),*words(INF))==(*words(rounded),32767,65535)
        assert machine.invoke(*words(start+3),*words(SIGN|INF))==(*words(rounded+2),32768,0)
        assert machine.invoke(*words(0),*words(QNAN))==(0,0,0,0)
        assert machine.invoke(*words(1),*words(ONE|SIGN))==(*words(ONE),65535,0)
    with font(tmp_path,source,function='vp_integer_roundtrip') as machine:
        lanes = (*words(SIGN),*words((1<<113)+1))
        assert machine.invoke(*lanes,1,1,2,0)==words(SIGN)
        assert machine.invoke(*lanes,1,1,2,1)==words(1<<113)
        for controls in ((1,0,2,1),(1,1,1,1)):
            with pytest.raises(WasmTrap,match='poison_result'):
                machine.invoke(*lanes,*controls)


@pytest.mark.parametrize('operation',['fptoui','fptosi'])
def test_fp128_integer_conversion_checks_truncated_bounds(operation):
    program = compile_ir(f'''
    define i32 @compute(i128 %bits) {{
      %value = bitcast i128 %bits to fp128
      %r = {operation} fp128 %value to i32
      ret i32 %r
    }}''')
    assert evaluate(program,words(SIGN|1))==((0,),set())
    if operation=='fptosi':
        limit = (16383+31)<<112
        assert evaluate(program,words(SIGN|limit))==((0x80000000,),set())
        assert 'trap.poison_result' in evaluate(program,words(limit))[1]
    else:
        limit = (16383+32)<<112
        assert evaluate(program,words(limit-1))==((0xffffffff,),set())
        assert 'trap.poison_result' in evaluate(program,words(limit))[1]
        assert 'trap.poison_result' in evaluate(program,words(SIGN|ONE))[1]
    for invalid in (INF,QNAN):
        assert 'trap.poison_result' in evaluate(program,words(invalid))[1]


@pytest.mark.parametrize('rounding,increment',[
    ('tonearest',0),('tonearestaway',1),('upward',1),('downward',0),('towardzero',0),
])
def test_constrained_uint_to_fp128_rounding_and_inexact(rounding,increment):
    program = compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare fp128 @llvm.experimental.constrained.uitofp.f128.i128(i128, metadata, metadata)
    declare i32 @fetestexcept(i32)
    define {{i128,i32}} @compute(i128 %input) strictfp {{
      %value = call fp128 @llvm.experimental.constrained.uitofp.f128.i128(
          i128 %input, metadata !"round.{rounding}", metadata !"fpexcept.strict") strictfp
      %bits = bitcast fp128 %value to i128
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i128,i32}} poison, i128 %bits, 0
      %result = insertvalue {{i128,i32}} %first, i32 %flags, 1
      ret {{i128,i32}} %result
    }}''')
    lower = (16383+113)<<112
    assert evaluate(program,words((1<<113)+1))==((*words(lower+increment),32),set())
    assert evaluate(program,words(1<<113))==((*words(lower),0),set())


def test_constrained_fp128_to_int_status_respects_input_denormals():
    source = '''
    target triple = "x86_64-unknown-linux-gnu"
    declare i32 @llvm.experimental.constrained.fptosi.i32.f128(fp128, metadata)
    declare i32 @fetestexcept(i32)
    define {i32,i32} @compute(i128 %bits) strictfp ATTRS {
      %value = bitcast i128 %bits to fp128
      %raw = call i32 @llvm.experimental.constrained.fptosi.i32.f128(
          fp128 %value, metadata !"fpexcept.strict") strictfp
      %r = freeze i32 %raw
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {i32,i32} poison, i32 %r, 0
      %result = insertvalue {i32,i32} %first, i32 %flags, 1
      ret {i32,i32} %result
    }'''
    for attrs,subnormal_flags in (('',32),('"denormal-fp-math"="ieee,preserve-sign"',0)):
        program = compile_ir(source.replace('ATTRS',attrs))
        assert evaluate(program,words(SIGN|1))==((0,subnormal_flags),set())
        assert evaluate(program,words(ONE|(1<<111)))==((1,32),set())
        assert evaluate(program,words(INF+1))==((0,1),set())
