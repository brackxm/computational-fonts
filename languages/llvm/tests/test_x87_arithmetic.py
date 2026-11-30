# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Arithmetic at x87 precision, including the separate x86 FP environment."""

from math import isqrt

import pytest

from test_llvm import HERE, compile_ir, evaluate, font
from test_x87_numeric import INF, INTEGER_BIT, MIN_NORMAL, ONE, QNAN, QUIET_BIT, SIGN, words
from test_x86_fpenv import INITIAL, register_chunks


EXAMPLE = HERE/'examples'/'x87-arithmetic.bc'
ONE_MINUS_ULP = (0x3ffe<<64)|((1<<64)-2)
HALF = (0x3ffe<<64)|INTEGER_BIT
TWO = (0x4000<<64)|INTEGER_BIT
THREE = TWO|QUIET_BIT
ONE_THIRD_LOW = (0x3ffd<<64)|0xaaaaaaaaaaaaaaaa
SQRT_TWO_RADICAND = 1<<127
SQRT_TWO_SIGNIFICAND = isqrt(SQRT_TWO_RADICAND)
SQRT_TWO_LOW = (0x3fff<<64)|SQRT_TWO_SIGNIFICAND
SQRT_TWO_NEAREST = SQRT_TWO_LOW+int(4*SQRT_TWO_RADICAND>(2*SQRT_TWO_SIGNIFICAND+1)**2)
HALF_ULP_AT_ONE = (0x3fbf<<64)|INTEGER_BIT
FUSED_CANCELLATION = SIGN|((0x3fff-126)<<64)|INTEGER_BIT
MAX_FINITE = (0x7ffe<<64)|((1<<64)-1)
MODES = ('tonearest','tonearestaway','upward','downward','towardzero')


SHAPING_CASES = {
    'add_sub': (((ONE,ONE),(TWO,0)),((ONE,HALF_ULP_AT_ONE),(ONE,ONE_MINUS_ULP+1)),
                ((INTEGER_BIT,1),(MIN_NORMAL|1,INTEGER_BIT-1)),((SIGN|ONE,INF),(INF,SIGN|INF))),
    'multiply': (((ONE|QUIET_BIT,ONE+1),(ONE|QUIET_BIT|2,)),((1,TWO),(2,)),
                 ((SIGN,ONE),(SIGN,)),((0,INF),(QNAN,))),
    'divide': (((ONE,THREE),(ONE_THIRD_LOW+1,)),((SIGN,ONE),(SIGN,)),
               ((1,TWO),(0,)),((ONE,SIGN),(SIGN|INF,)),((INF,INF),(QNAN,))),
    'square_root': (((TWO,),(SQRT_TWO_NEAREST,)),((SIGN,),(SIGN,)),((SIGN|ONE,),(QNAN,)),
                    ((INTEGER_BIT,),(0x2000<<64|INTEGER_BIT,))),
    'fused': (((ONE+1,ONE_MINUS_ULP,SIGN|ONE),(FUSED_CANCELLATION,FUSED_CANCELLATION)),
              ((TWO,THREE,ONE),((0x4001<<64)|0xe000000000000000,)*2)),
}


@pytest.mark.parametrize('entry',SHAPING_CASES)
def test_ordinary_x87_arithmetic_shapes(entry,tmp_path):
    source = EXAMPLE.with_suffix('.ll') if entry in ('divide','fused') else EXAMPLE
    with font(tmp_path,source,function=entry,optimize=True) as machine:
        for inputs,results in SHAPING_CASES[entry]:
            args = tuple(word for value in inputs for word in words(value))
            expected = tuple(word for value in results for word in words(value))
            assert machine.invoke(*args)==expected,(entry,tuple(map(hex,inputs)))


def constrained_ir(operation,mode,behavior='strict'):
    arity = 1 if operation=='sqrt' else 3 if operation in ('fma','fmuladd') else 2
    signature = ','.join(['x86_fp80']*arity)
    params = ','.join(f'i80 %raw{i}' for i in range(arity))
    args = ','.join(f'x86_fp80 %arg{i}' for i in range(arity))
    conversions = '\n'.join(f'  %arg{i} = bitcast i80 %raw{i} to x86_fp80' for i in range(arity))
    return f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare x86_fp80 @llvm.experimental.constrained.{operation}.f80({signature},metadata,metadata)
    declare i32 @fetestexcept(i32)
    define {{i80,i32}} @compute({params}) strictfp {{
      {conversions}
      %x = call x86_fp80 @llvm.experimental.constrained.{operation}.f80({args},
          metadata !"round.{mode}", metadata !"fpexcept.{behavior}") strictfp
      %bits = bitcast x86_fp80 %x to i80
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i80,i32}} poison, i80 %bits, 0
      %result = insertvalue {{i80,i32}} %first, i32 %flags, 1
      ret {{i80,i32}} %result
    }}'''


@pytest.mark.parametrize('operation',['fadd','fsub','fmul','fdiv','sqrt','fma','fmuladd'])
@pytest.mark.parametrize('mode',MODES)
def test_constrained_x87_arithmetic_uses_static_rounding_and_status(operation,mode):
    program=compile_ir(constrained_ir(operation,mode))
    if operation=='sqrt':
        roots = {'tonearest':SQRT_TWO_NEAREST,'tonearestaway':SQRT_TWO_NEAREST,'upward':SQRT_TWO_LOW+1}
        assert evaluate(program,words(TWO))==((*words(roots.get(mode,SQRT_TWO_LOW)),0x20),set())
        assert evaluate(program,words(SIGN|ONE))==((*words(QNAN),1),set())
        return
    if operation in ('fadd','fsub'):
        left,right,low,nearest = ONE,HALF_ULP_AT_ONE,ONE,False
        if operation=='fsub': right |= SIGN
    elif operation=='fdiv':
        left,right,low,nearest = ONE,THREE,ONE_THIRD_LOW,True
    else:
        left,right,low,nearest = ONE+1,ONE|QUIET_BIT,(ONE|QUIET_BIT)+1,True
    for sign in (0,SIGN):
        a,b = (left|sign,right^sign) if operation in ('fadd','fsub') else (left|sign,right)
        away = mode=='downward' if sign else mode=='upward'
        high = away or mode=='tonearestaway' or mode=='tonearest' and nearest
        expected = sign|(low+int(high))
        addend = (0,0) if operation in ('fma','fmuladd') else ()
        args = (*words(a),*words(b),*addend)
        assert evaluate(program,args)==((*words(expected),0x20),set()),(operation,mode,hex(a),hex(b))
    # Invalid raw encodings signal even when the fraction's quiet bit is set.
    assert evaluate(program,(*words((5<<64)|QUIET_BIT),*words(ONE),*addend))==((*words(QNAN),1),set())


def test_x87_binary_exception_flags_and_ignore_behavior():
    cases = {'fmul':((1,HALF,0,0x30),(MAX_FINITE,TWO,INF,0x28),(INF,0,QNAN,1)),
             'fdiv':((ONE,0,INF,4),(0,0,QNAN,1),(MIN_NORMAL,TWO,INTEGER_BIT>>1,0))}
    for operation,inputs in cases.items():
        for behavior in ('strict','ignore'):
            program=compile_ir(constrained_ir(operation,'tonearest',behavior))
            for a,b,result,flags in inputs:
                expected = (*words(result),flags if behavior=='strict' else 0)
                assert evaluate(program,(*words(a),*words(b)))==(expected,set())


def test_constrained_x87_arithmetic_reads_and_updates_its_own_environment():
    program = compile_ir('''
    target triple = "x86_64-unknown-linux-gnu"
    declare void @llvm.set.fpenv.i256(i256)
    declare i256 @llvm.get.fpenv.i256()
    declare x86_fp80 @llvm.experimental.constrained.fadd.f80(x86_fp80,x86_fp80,metadata,metadata)
    define {i80,i16,i32} @compute(i256 %initial, i80 %raw) strictfp {
      call void @llvm.set.fpenv.i256(i256 %initial) strictfp
      %value = bitcast i80 %raw to x86_fp80
      %sum = call x86_fp80 @llvm.experimental.constrained.fadd.f80(x86_fp80 %value,
          x86_fp80 0xK3FBF8000000000000000, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %bits = bitcast x86_fp80 %sum to i80
      %snapshot = call i256 @llvm.get.fpenv.i256() strictfp
      %status_field = lshr i256 %snapshot, 32
      %status = trunc i256 %status_field to i16
      %mxcsr_field = lshr i256 %snapshot, 224
      %mxcsr = trunc i256 %mxcsr_field to i32
      %first = insertvalue {i80,i16,i32} poison, i80 %bits, 0
      %second = insertvalue {i80,i16,i32} %first, i16 %status, 1
      %result = insertvalue {i80,i16,i32} %second, i32 %mxcsr, 2
      ret {i80,i16,i32} %result
    }''')
    # x87 rounds upward and SSE rounds downward. Only x87 gets the inexact flag.
    requested = register_chunks((0xffff0b7f,*INITIAL[1:7],0x3f80))
    assert evaluate(program,(*requested,*words(ONE)))==((*words(ONE+1),0x20,0x3f80),set())
    reduced = register_chunks((0xffff0a7f,*INITIAL[1:7],0x3f80))
    assert evaluate(program,(*reduced,*words(ONE)))[1]=={'trap.unsupported_fp_control'}


@pytest.mark.parametrize('op,arity,result',[('fadd',2,TWO),('fsub',2,0),('fmul',2,ONE),('fdiv',2,ONE),
                                            ('sqrt',1,ONE),('fma',3,TWO),('fmuladd',3,TWO)])
@pytest.mark.parametrize('scalable',[False,True])
def test_vp_x87_arithmetic_respects_the_mask_and_explicit_length(op,arity,result,scalable):
    vector,mask,shape,attrs = (('<vscale x 1 x x86_fp80>','<vscale x 1 x i1>','nxv1','vscale_range(2,2)')
                              if scalable else ('<2 x x86_fp80>','<2 x i1>','v2',''))
    intrinsic = f'@llvm.vp.{op}.{shape}f80'
    signature = ','.join([vector]*arity+[mask,'i32'])
    args = ','.join([f'{vector} %x']+[f'{vector} %one']*(arity-1)+[f'{mask} %mask','i32 %evl'])
    program=compile_ir(f'''
    declare {vector} {intrinsic}({signature})
    define i80 @compute(i80 %raw, i1 %enabled, i32 %evl) {attrs} {{
      %value = bitcast i80 %raw to x86_fp80
      %x = insertelement {vector} poison, x86_fp80 %value, i32 0
      %one = insertelement {vector} poison, x86_fp80 0xK3FFF8000000000000000, i32 0
      %mask = insertelement {mask} zeroinitializer, i1 %enabled, i32 0
      %value_vector = call {vector} {intrinsic}({args})
      %lane = extractelement {vector} %value_vector, i32 0
      %bits = bitcast x86_fp80 %lane to i80
      ret i80 %bits
    }}''')
    assert evaluate(program,(*words(ONE),1,2))==(words(result),set())
    assert evaluate(program,(*words(ONE),0,2))[1]=={'trap.poison_result'}
    assert evaluate(program,(*words(ONE),1,0))[1]=={'trap.poison_result'}
