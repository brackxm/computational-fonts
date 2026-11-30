# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Min/max and extrema reductions for PowerPC double-double."""

from itertools import product

import pytest

from test_llvm import HERE, compile_ir, evaluate, font
from test_ppc_double_compare import CASES, HALF_ULP, INF, ONE, QNAN, SIGN, SNAN, class_index, comparison, words


EXAMPLE = HERE/'examples'/'ppc-double-extrema.bc'
OPERATIONS = ('minimum','maximum','minnum','maxnum','minimumnum','maximumnum')
PAIRS = (((0,0),(SIGN,SIGN)),((ONE,0),(ONE,HALF_ULP)),((SIGN|ONE,0),(SIGN|ONE,SIGN|HALF_ULP)),
         ((SNAN,0),(ONE,1)),((QNAN|9,0),(QNAN|8,0)),((ONE,QNAN),(ONE,HALF_ULP)),
         ((SIGN|INF,0),(ONE,0)),((SIGN|1,0),(SIGN,0)))


def select_extremum(left,right,operation):
    left_class,right_class = class_index(left),class_index(right)
    if left_class<2 or right_class<2:
        if (left_class<2 and right_class<2) or operation in ('minimum','maximum'):
            return QNAN,0
        return right if left_class<2 else left
    if {left_class,right_class}=={5,6}:
        desired_zero = 6 if operation.startswith('max') else 5
        return left if left_class==desired_zero else right
    wanted = -1 if operation.startswith('max') else 1
    return right if comparison(left,right)==wanted else left


def extrema_cases(reduce=False):
    for left,right in PAIRS:
        least = select_extremum(left,right,'minimum')
        if not reduce:
            greatest = select_extremum(left,right,'maximumnum')
            yield (*words(left,'E'),*words(right,'E')),(*words(least,'E'),*words(greatest,'E'))
            continue
        for on_left,on_right,evl in product(range(2),range(2),range(3)):
            greatest = SIGN|INF,0
            if on_left and evl>0: greatest = select_extremum(greatest,left,'maxnum')
            if on_right and evl>1: greatest = select_extremum(greatest,right,'maxnum')
            yield (*words(left,'E'),*words(right,'E'),on_left,on_right,evl),(*words(least,'E'),*words(greatest,'E'))


@pytest.mark.parametrize('entry',['extrema','reduce'])
def test_double_double_extrema_shape(entry,tmp_path):
    source = EXAMPLE if entry=='extrema' else EXAMPLE.with_suffix('.ll')
    with font(tmp_path,source,function=entry,optimize=True) as machine:
        for args,expected in extrema_cases(entry=='reduce'):
            assert machine.invoke(*args)==expected


@pytest.mark.parametrize('operation',OPERATIONS)
def test_double_double_scalar_extrema_uses_both_parts(operation):
    program = compile_ir(f'''
    declare ppc_fp128 @llvm.{operation}.ppcf128(ppc_fp128,ppc_fp128)
    define i128 @compute(i128 %raw_a,i128 %raw_b) {{
      %a = bitcast i128 %raw_a to ppc_fp128
      %b = bitcast i128 %raw_b to ppc_fp128
      %out = call ppc_fp128 @llvm.{operation}.ppcf128(ppc_fp128 %a,ppc_fp128 %b)
      %bits = bitcast ppc_fp128 %out to i128
      ret i128 %bits
    }}''')
    for a,b in product(CASES,repeat=2):
        assert evaluate(program,(*words(a),*words(b)))==(words(select_extremum(a,b,operation)),set())


@pytest.mark.parametrize('operation',['minimum','maximum','minnum','maxnum'])
@pytest.mark.parametrize('behavior',['strict','ignore'])
def test_constrained_double_double_extrema_exceptions(operation,behavior):
    intrinsic = f'@llvm.experimental.constrained.{operation}.ppcf128'
    program = compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare ppc_fp128 {intrinsic}(ppc_fp128,ppc_fp128,metadata)
    declare i32 @fetestexcept(i32)
    define {{i128,i32}} @compute(i128 %input,i128 %other) strictfp {{
      %a = bitcast i128 %input to ppc_fp128
      %b = bitcast i128 %other to ppc_fp128
      %r = call ppc_fp128 {intrinsic}(ppc_fp128 %a,ppc_fp128 %b,metadata !"fpexcept.{behavior}") strictfp
      %bits = bitcast ppc_fp128 %r to i128
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i128,i32}} poison,i128 %bits,0
      %result = insertvalue {{i128,i32}} %first,i32 %flags,1
      ret {{i128,i32}} %result
    }}''')
    other = (ONE,HALF_ULP)
    invalid = int(behavior=='strict')
    assert evaluate(program,(*words((SNAN,0)),*words(other)))==((*words((QNAN,0)),invalid),set())
    for pair,flags in (((QNAN|7,0),0),((ONE,SNAN),invalid),((SIGN,0),0)):
        expected = select_extremum(pair,other,operation)
        assert evaluate(program,(*words(pair),*words(other)))==((*words(expected),flags),set())


def test_double_double_reductions_flush_the_selected_subnormal_only():
    source = EXAMPLE.with_suffix('.ll').read_text().replace(
        'i32 %evl) {','i32 %evl) "denormal-fp-math"="positive-zero,ieee" {')
    program = compile_ir(source,function='reduce')
    args = (*words((SIGN|ONE,SIGN|1),'E'),*words((SIGN,0),'E'),1,1,2)
    assert evaluate(program,args)==((*words((0,0),'E'),*words((SIGN,0),'E')),set())


def test_scalable_double_double_extrema_respect_mask_and_length():
    program = compile_ir('''
    declare <vscale x 1 x ppc_fp128> @llvm.vp.minimum.nxv1ppcf128(
        <vscale x 1 x ppc_fp128>,<vscale x 1 x ppc_fp128>,<vscale x 1 x i1>,i32)
    declare ppc_fp128 @llvm.vp.reduce.fmax.nxv1ppcf128(
        ppc_fp128,<vscale x 1 x ppc_fp128>,<vscale x 1 x i1>,i32)
    define i128 @compute(i128 %raw,i1 %enabled,i32 %evl) vscale_range(2,2) {
      %value = bitcast i128 %raw to ppc_fp128
      %a = insertelement <vscale x 1 x ppc_fp128> poison,ppc_fp128 %value,i32 1
      %b = insertelement <vscale x 1 x ppc_fp128> poison,ppc_fp128 0xM40000000000000000000000000000000,i32 1
      %mask = insertelement <vscale x 1 x i1> zeroinitializer,i1 %enabled,i32 1
      %min = call <vscale x 1 x ppc_fp128> @llvm.vp.minimum.nxv1ppcf128(
          <vscale x 1 x ppc_fp128> %a,<vscale x 1 x ppc_fp128> %b,<vscale x 1 x i1> %mask,i32 %evl)
      %r = call ppc_fp128 @llvm.vp.reduce.fmax.nxv1ppcf128(ppc_fp128 0xM3FF00000000000000000000000000000,
          <vscale x 1 x ppc_fp128> %min,<vscale x 1 x i1> %mask,i32 %evl)
      %bits = bitcast ppc_fp128 %r to i128
      ret i128 %bits
    }''')
    pair = ONE,HALF_ULP
    assert evaluate(program,(*words(pair),1,2))==(words(pair),set())
    assert evaluate(program,(*words(pair),1,1))==(words((ONE,0)),set())
    assert evaluate(program,(*words(pair),0,2))==(words((ONE,0)),set())
