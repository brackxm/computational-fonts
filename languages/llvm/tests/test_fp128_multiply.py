# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Full-width binary128 multiplication and fused multiply-add."""

import pytest

from test_fp128_numeric import INF, ONE, QNAN, SIGN, words
from test_llvm import HERE, Limits, compile_ir, evaluate, font


HALF = ONE-(1<<112)
HALF_ULP = (16383-113)<<112
ONE_AND_HALF = ONE|(1<<111)
FMA_LIMITS = Limits(max_gates=30000)


@pytest.mark.parametrize('entry',['multiply','fused'])
def test_full_dynamic_fp128_product_executes_in_harfbuzz(tmp_path,entry):
    bitcode = HERE/'examples'/'fp128-multiply.bc'
    source = bitcode if entry=='multiply' else bitcode.with_suffix('.ll')
    limits = Limits() if entry=='multiply' else FMA_LIMITS
    with font(tmp_path,source,function=entry,limits=limits,optimize=True) as machine:
        if entry=='multiply':
            assert machine.invoke(*words(ONE+1),*words(ONE+1))==words(ONE+2)
            assert machine.invoke(*words(3),*words(HALF))==words(2)
        else:
            # Rounded multiplication would produce 1. The fused result is -2**-224.
            cancellation = SIGN|((16383-224)<<112)
            assert machine.invoke(*words(ONE+1),*words(ONE-2),*words(SIGN|ONE))==words(cancellation)


@pytest.mark.parametrize('constant_first',[False,True])
def test_dense_fp128_literal_product_fits_default_gate_limit(constant_first):
    literal = f'f0x{ONE+(1<<112)-1:032X}'
    arguments = f'{literal}, %value' if constant_first else f'%value, {literal}'
    program = compile_ir(f'''
    define i128 @compute(i128 %raw) {{
      %value = bitcast i128 %raw to fp128
      %product = fmul fp128 {arguments}
      %bits = bitcast fp128 %product to i128
      ret i128 %bits
    }}''')
    assert evaluate(program,words(ONE+1))==(words(ONE+(1<<112)),set())


@pytest.mark.parametrize('operation',['fmul','fma','fmuladd'])
@pytest.mark.parametrize('mode,product_low,sum_high',[
    ('tonearest',False,False),('tonearestaway',False,True),('upward',False,True),
    ('downward',True,False),('towardzero',True,False),
])
def test_constrained_fp128_products_use_static_rounding_and_report_flags(operation,mode,product_low,sum_high):
    fused = operation in ('fma','fmuladd')
    name = 'llvm.experimental.constrained.'+operation+'.f128'
    signature = 'fp128, fp128, fp128' if fused else 'fp128, fp128'
    parameter = ', i128 %addend' if fused else ''
    setup = '%z = bitcast i128 %addend to fp128' if fused else ''
    addend = ', fp128 %z' if fused else ''
    program = compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare fp128 @{name}({signature}, metadata, metadata)
    declare i32 @fetestexcept(i32)
    define {{i128,i32}} @compute(i128 %left, i128 %right{parameter}) strictfp {{
      %a = bitcast i128 %left to fp128
      %b = bitcast i128 %right to fp128
      {setup}
      %value = call fp128 @{name}(
          fp128 %a, fp128 %b{addend}, metadata !"round.{mode}", metadata !"fpexcept.strict") strictfp
      %bits = bitcast fp128 %value to i128
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i128,i32}} poison, i128 %bits, 0
      %out = insertvalue {{i128,i32}} %first, i32 %flags, 1
      ret {{i128,i32}} %out
    }}''',limits=FMA_LIMITS if fused else Limits())
    if fused:
        args = (*words(ONE),*words(ONE),*words(HALF_ULP))
        assert evaluate(program,args)==((*words(ONE+int(sum_high)),32),set())
        invalid = (*words(INF),*words(ONE),*words(SIGN|INF))
    else:
        args = (*words(ONE+1),*words(ONE_AND_HALF))
        assert evaluate(program,args)==((*words(ONE_AND_HALF+(1 if product_low else 2)),32),set())
        invalid = (*words(INF),*words(0))
    assert evaluate(program,invalid)==((*words(QNAN),1),set())


@pytest.mark.parametrize('operation',['fmul','fma','fmuladd'])
def test_fp128_predicated_product_executes_only_enabled_lanes(operation):
    fused = operation in ('fma','fmuladd')
    name = f'llvm.vp.{operation}.v2f128'
    vector, raw = '<2 x fp128>','<2 x i128>'
    third_type = f', {vector}' if fused else ''
    addend = f', {vector} <fp128 -1.0, fp128 poison>' if fused else ''
    program = compile_ir(f'''
    declare {vector} @{name}({vector}, {vector}{third_type}, <2 x i1>, i32)
    define i128 @compute(i128 %left, i128 %right, i32 %evl, i1 %lane) {{
      %first = insertelement {raw} poison, i128 %left, i32 0
      %second = insertelement {raw} poison, i128 %right, i32 0
      %a = bitcast {raw} %first to {vector}
      %b = bitcast {raw} %second to {vector}
      %values = call {vector} @{name}(
          {vector} %a, {vector} %b{addend}, <2 x i1> <i1 true, i1 false>, i32 %evl)
      %bits = bitcast {vector} %values to {raw}
      %result = extractelement {raw} %bits, i1 %lane
      ret i128 %result
    }}''',limits=FMA_LIMITS if fused else Limits())
    lhs,rhs = words(ONE+1),words(ONE-2)
    expected = SIGN|((16383-224)<<112) if fused else ONE
    assert evaluate(program,(*lhs,*rhs,2,0))==(words(expected),set())
    assert 'trap.poison_result' in evaluate(program,(*lhs,*rhs,2,1))[1]
    assert 'trap.poison_result' in evaluate(program,(*lhs,*rhs,0,0))[1]


@pytest.mark.parametrize('kind',['matrix','reduce','vp_reduce'])
def test_fp128_matrix_and_ordered_products(kind):
    if kind=='matrix':
        declaration = 'declare <1 x fp128> @llvm.matrix.multiply.v1f128.v1f128.v1f128(<1 x fp128>, <1 x fp128>, i32, i32, i32)'
        operation = '''
        %left = bitcast fp128 %a to <1 x fp128>
        %matrix = call <1 x fp128> @llvm.matrix.multiply.v1f128.v1f128.v1f128(
            <1 x fp128> %left, <1 x fp128> %right, i32 1, i32 1, i32 1)
        %value = extractelement <1 x fp128> %matrix, i32 0'''
    else:
        name = 'llvm.vector.reduce.fmul.v1f128' if kind=='reduce' else 'llvm.vp.reduce.fmul.v1f128'
        signature = ', <1 x i1>, i32' if kind=='vp_reduce' else ''
        controls = ', <1 x i1> <i1 true>, i32 1' if kind=='vp_reduce' else ''
        declaration = f'declare fp128 @{name}(fp128, <1 x fp128>{signature})'
        operation = f'%value = call fp128 @{name}(fp128 %a, <1 x fp128> %right{controls})'
    program = compile_ir(declaration+f'''
    define i128 @compute(i128 %x, i128 %y) {{
      %a = bitcast i128 %x to fp128
      %right = bitcast i128 %y to <1 x fp128>
      {operation}
      %result = bitcast fp128 %value to i128
      ret i128 %result
    }}''')
    assert evaluate(program,(*words(ONE+1),*words(ONE+1)))==(words(ONE+2),set())
