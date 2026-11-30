# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Binary128 addition and subtraction through LLVM text and bitcode."""

import pytest

from test_fp128_numeric import INF, ONE, QNAN, SIGN, words
from test_llvm import HERE, compile_ir, evaluate, font


HALF_ULP = (16383-113)<<112
LARGE = (16383+113)<<112
MIN_NORMAL = 1<<112


@pytest.mark.parametrize('extension',['ll','bc'])
def test_fp128_add_sub_and_reductions_fixture(tmp_path,extension):
    source = HERE/'examples'/f'fp128-add-sub.{extension}'
    with font(tmp_path,source,function='add',optimize=True) as machine:
        assert machine.invoke(*words(ONE),*words(HALF_ULP))==words(ONE)
        assert machine.invoke(*words(ONE),*words(HALF_ULP+1))==words(ONE+1)
        assert machine.invoke(*words(INF),*words(SIGN|INF))==words(QNAN)
    predicated = compile_ir(source,function='subtract')
    inputs = (*words(MIN_NORMAL),*words(ONE+1),*words(MIN_NORMAL-1),*words(ONE))
    assert evaluate(predicated,(*inputs,1,1,2,0))==(words(1),set())
    assert evaluate(predicated,(*inputs,1,1,2,1))==(words((16383-112)<<112),set())
    assert 'trap.poison_result' in evaluate(predicated,(*inputs,1,0,2,1))[1]
    assert 'trap.poison_result' in evaluate(predicated,(*inputs,1,1,1,1))[1]
    reduce = compile_ir(source,function='ordered')
    assert evaluate(reduce,(*words(LARGE),*words(ONE),*words(SIGN|LARGE)))==(words(0),set())
    assert evaluate(reduce,(*words(LARGE),*words(SIGN|LARGE),*words(ONE)))==(words(ONE),set())
    predicated_reduce = compile_ir(source,function='masked_sum')
    assert evaluate(predicated_reduce,(*words(ONE),*words(ONE),*words(INF|1),1,1,1))==(
        words(ONE+(1<<112)),set())
    assert evaluate(predicated_reduce,(*words(INF|1),*words(ONE),*words(ONE),1,1,0))==(words(INF|1),set())
    atomic = compile_ir(source,function='atomic_add')
    assert evaluate(atomic,(*words(MIN_NORMAL-1),*words(1)))==(
        (*words(MIN_NORMAL-1),*words(MIN_NORMAL)),set())


@pytest.mark.parametrize('operation',['fadd','fsub'])
@pytest.mark.parametrize('rounding,upper',[
    ('tonearest',0),('tonearestaway',1),('towardzero',0),('upward',1),('downward',0),
])
def test_constrained_fp128_add_sub_rounding_and_exceptions(operation,rounding,upper):
    name = 'llvm.experimental.constrained.'+operation+'.f128'
    program = compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare fp128 @{name}(fp128, fp128, metadata, metadata)
    declare i32 @fetestexcept(i32)
    define {{i128,i32}} @compute(i128 %left, i128 %right) strictfp {{
      %a = bitcast i128 %left to fp128
      %b = bitcast i128 %right to fp128
      %r = call fp128 @{name}(fp128 %a, fp128 %b, metadata !"round.{rounding}", metadata !"fpexcept.strict") strictfp
      %bits = bitcast fp128 %r to i128
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i128,i32}} poison, i128 %bits, 0
      %result = insertvalue {{i128,i32}} %first, i32 %flags, 1
      ret {{i128,i32}} %result
    }}''')
    negate = SIGN if operation=='fsub' else 0
    opposite = SIGN^negate
    assert evaluate(program,(*words(ONE),*words(HALF_ULP|negate)))==((*words(ONE+upper),32),set())
    cancellation = SIGN if rounding=='downward' else 0
    assert evaluate(program,(*words(ONE),*words(ONE|opposite)))==((*words(cancellation),0),set())
    assert evaluate(program,(*words(MIN_NORMAL),*words((MIN_NORMAL-1)|opposite)))==((*words(1),0),set())
    overflow = INF-1 if rounding in ('towardzero','downward') else INF
    assert evaluate(program,(*words(INF-1),*words((INF-1)|negate)))==((*words(overflow),40),set())
    assert evaluate(program,(*words(INF),*words(INF|opposite)))==((*words(QNAN),1),set())


def test_scalable_fp128_partial_sum_preserves_order_and_ignores_unselected_poison():
    program = compile_ir('''
    declare <vscale x 1 x fp128> @llvm.vector.partial.reduce.fadd.nxv1f128.nxv2f128(
        <vscale x 1 x fp128>, <vscale x 2 x fp128>)
    define i128 @compute(<vscale x 1 x i128> %seed, <vscale x 2 x i128> %values) vscale_range(2,2) {
      %start = bitcast <vscale x 1 x i128> %seed to <vscale x 1 x fp128>
      %v = bitcast <vscale x 2 x i128> %values to <vscale x 2 x fp128>
      %input = insertelement <vscale x 2 x fp128> %v, fp128 poison, i32 1
      %sum = call <vscale x 1 x fp128> @llvm.vector.partial.reduce.fadd.nxv1f128.nxv2f128(
          <vscale x 1 x fp128> %start, <vscale x 2 x fp128> %input)
      %first = extractelement <vscale x 1 x fp128> %sum, i32 0
      %result = bitcast fp128 %first to i128
      ret i128 %result
    }''')
    initial = (*words(LARGE),*words(0))
    assert evaluate(program,(*initial,*words(ONE),*words(0),*words(SIGN|LARGE),*words(0)))==(words(0),set())
    assert evaluate(program,(*initial,*words(SIGN|LARGE),*words(0),*words(ONE),*words(0)))==(words(ONE),set())
