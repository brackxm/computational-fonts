# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""x87 extrema, full reductions, and floating partial reductions."""

from itertools import product

import pytest

from test_llvm import HERE, WasmTrap, compile_ir, evaluate, font
from test_x87_arithmetic import THREE, TWO
from test_x87_numeric import CASES, INF, INTEGER_BIT, MIN_NORMAL, ONE, QNAN, QUIET_BIT, SIGN, canonicalize, classify, words


EXAMPLE = HERE/'examples'/'x87-extrema.bc'
VALUES = CASES+tuple(SIGN|value for value in CASES)


def extrema_reference(left,right,operation):
    left_nan,right_nan = classify(left)<2,classify(right)<2
    if left_nan or right_nan:
        if left_nan and right_nan or operation in ('minimum','maximum'):
            return QNAN
        return canonicalize(right if left_nan else left)
    left,right = canonicalize(left),canonicalize(right)

    def sort_key(value):
        return ~value if value&SIGN else value+SIGN

    select = max if operation.startswith('max') else min
    return select(left,right,key=sort_key)


def test_x87_scalar_extrema_shape(tmp_path):
    with font(tmp_path,EXAMPLE,function='extrema',optimize=True) as machine:
        for left,right in ((1,MIN_NORMAL),(SIGN,0),(ONE,QNAN|5),(INF|7,ONE),
                           (SIGN|ONE,INF),(INTEGER_BIT|3,1),(SIGN|INF,QNAN)):
            expected = (*words(extrema_reference(left,right,'minimum')),
                        *words(extrema_reference(left,right,'maximumnum')))
            assert machine.invoke(*words(left),*words(right))==expected


def test_x87_extrema_reduction_shapes(tmp_path):
    with font(tmp_path,EXAMPLE.with_suffix('.ll'),function='reduce',optimize=True) as machine:
        for left,right in ((SIGN,0),(ONE,QNAN|5),(SIGN|2,SIGN|1),(SIGN|INF,INF)):
            least = extrema_reference(left,right,'minimum')
            for on_left,on_right,evl in product((0,1),(0,1),(0,1,2)):
                greatest = SIGN|INF
                if on_left and evl>0:
                    greatest = extrema_reference(greatest,left,'maxnum')
                if on_right and evl>1:
                    greatest = extrema_reference(greatest,right,'maxnum')
                args = (*words(left),*words(right),on_left,on_right,evl)
                assert machine.invoke(*args)==(*words(least),*words(greatest))
        with pytest.raises(WasmTrap,match='undefined_behavior'):
            machine.invoke(*words(0),*words(0),1,1,3)


def test_x87_extrema_reductions_flush_only_the_selected_output():
    source = EXAMPLE.with_suffix('.ll').read_text().replace(
        'i32 %evl) {','i32 %evl) "denormal-fp-math"="positive-zero,ieee" {')
    program = compile_ir(source,function='reduce')
    args = (*words(SIGN|1),*words(SIGN),1,1,2)
    assert evaluate(program,args)==((*words(0),*words(SIGN)),set())


@pytest.mark.parametrize('operation',['minimum','maximum','minnum','maxnum','minimumnum','maximumnum'])
def test_x87_scalar_extrema_orders_normalized_encodings(operation):
    program = compile_ir(f'''
    declare x86_fp80 @llvm.{operation}.f80(x86_fp80,x86_fp80)
    define i80 @compute(i80 %raw_a,i80 %raw_b) {{
      %a = bitcast i80 %raw_a to x86_fp80
      %b = bitcast i80 %raw_b to x86_fp80
      %r = call x86_fp80 @llvm.{operation}.f80(x86_fp80 %a,x86_fp80 %b)
      %bits = bitcast x86_fp80 %r to i80
      ret i80 %bits
    }}''')
    for left,right in product(VALUES,repeat=2):
        expected = words(extrema_reference(left,right,operation))
        assert evaluate(program,(*words(left),*words(right)))==(expected,set())


@pytest.mark.parametrize('operation',['minimum','maximum','minnum','maxnum'])
@pytest.mark.parametrize('behavior',['strict','maytrap','ignore'])
def test_constrained_x87_extrema_distinguishes_signaling_nans(operation,behavior):
    name = f'@llvm.experimental.constrained.{operation}.f80'
    program = compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare x86_fp80 {name}(x86_fp80,x86_fp80,metadata)
    declare i32 @fetestexcept(i32)
    define {{i80,i32}} @compute(i80 %raw_a,i80 %raw_b) strictfp {{
      %a = bitcast i80 %raw_a to x86_fp80
      %b = bitcast i80 %raw_b to x86_fp80
      %r = call x86_fp80 {name}(x86_fp80 %a,x86_fp80 %b,metadata !"fpexcept.{behavior}") strictfp
      %bits = bitcast x86_fp80 %r to i80
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i80,i32}} poison, i80 %bits, 0
      %result = insertvalue {{i80,i32}} %first, i32 %flags, 1
      ret {{i80,i32}} %result
    }}''')
    invalid = int(behavior!='ignore')
    for raw in (INF|3,(2<<64)|QUIET_BIT,0x7fff<<64):
        assert evaluate(program,(*words(raw),*words(ONE)))==((*words(QNAN),invalid),set())
    result = QNAN if operation in ('minimum','maximum') else ONE
    assert evaluate(program,(*words(QNAN|7),*words(ONE)))==((*words(result),0),set())
    expected = extrema_reference(SIGN,0,operation)
    assert evaluate(program,(*words(SIGN),*words(0)))==((*words(expected),0),set())


@pytest.mark.parametrize('scalable',[False,True])
def test_predicated_x87_minimum_leaves_inactive_lanes_poison(scalable):
    shape,count,attrs = ('nxv1','vscale x 1','vscale_range(2,2)') if scalable else ('v2','2','')
    vector,mask = f'<{count} x x86_fp80>',f'<{count} x i1>'
    intrinsic = f'@llvm.vp.minimum.{shape}f80'
    program = compile_ir(f'''
    declare {vector} {intrinsic}({vector},{vector},{mask},i32)
    define i80 @compute(i80 %raw,i1 %enabled,i32 %evl) {attrs} {{
      %value = bitcast i80 %raw to x86_fp80
      %a = insertelement {vector} poison, x86_fp80 %value, i32 1
      %b = insertelement {vector} poison, x86_fp80 0xK3FFF8000000000000000, i32 1
      %mask = insertelement {mask} zeroinitializer, i1 %enabled, i32 1
      %r = call {vector} {intrinsic}({vector} %a,{vector} %b,{mask} %mask,i32 %evl)
      %lane = extractelement {vector} %r, i32 1
      %bits = bitcast x86_fp80 %lane to i80
      ret i80 %bits
    }}''')
    for raw,expected in ((TWO,ONE),(SIGN|1,SIGN|1),(INF|7,QNAN)):
        assert evaluate(program,(*words(raw),1,2))==(words(expected),set())
    assert evaluate(program,(*words(ONE),1,1))[1]=={'trap.poison_result'}
    assert evaluate(program,(*words(ONE),0,2))[1]=={'trap.poison_result'}


@pytest.mark.parametrize('operation',['fadd','fmul'])
@pytest.mark.parametrize('variant',['ordinary','vp_scalable'])
def test_x87_arithmetic_reduction_uses_lane_order_and_start(operation,variant):
    if operation=='fadd':
        # (2^64 + 1) rounds back to 2^64, and the next lane cancels it.
        start,end,input_value,result = (0x403f<<64)|INTEGER_BIT,SIGN|(0x403f<<64)|INTEGER_BIT,ONE,0
    else:
        start,end,input_value,result = ONE,TWO,ONE|QUIET_BIT,THREE
    vp = variant=='vp_scalable'
    vector = '<vscale x 1 x x86_fp80>' if vp else '<2 x x86_fp80>'
    name = f'@llvm.{"vp.reduce" if vp else "vector.reduce"}.{operation}.{"nxv1" if vp else "v2"}f80'
    mask = '<vscale x 1 x i1>'
    attrs = 'vscale_range(2,2)' if vp else ''
    test_params = ',i32 %evl' if vp else ''
    test_args = f',{mask} splat (i1 true),i32 %evl' if vp else ''
    signature = f'x86_fp80,{vector}'+(f',{mask},i32' if vp else '')
    program = compile_ir(f'''
    declare x86_fp80 {name}({signature})
    define i80 @compute(i80 %raw{test_params}) {attrs} {{
      %value = bitcast i80 %raw to x86_fp80
      %first = insertelement {vector} poison, x86_fp80 %value, i32 0
      %lanes = insertelement {vector} %first, x86_fp80 0xK{end:020X}, i32 1
      %r = call x86_fp80 {name}(x86_fp80 0xK{start:020X},{vector} %lanes{test_args})
      %bits = bitcast x86_fp80 %r to i80
      ret i80 %bits
    }}''')
    controls = (2,) if vp else ()
    assert evaluate(program,(*words(input_value),*controls))==(words(result),set())
    if vp:
        assert evaluate(program,(*words(input_value),0))==(words(start),set())
        assert evaluate(program,(*words(input_value),1))==(words(start if operation=='fadd' else input_value),set())


@pytest.mark.parametrize('scalable',[False,True])
def test_x87_partial_sum_keeps_accumulators_separate(scalable):
    target_length,source_length,shape,attrs = ('vscale x 1','vscale x 2','nxv','vscale_range(2,2)') if scalable else ('2','4','v','')
    narrow,wide = f'<{target_length} x x86_fp80>',f'<{source_length} x x86_fp80>'
    target_count,source_count = (1,2) if scalable else (2,4)
    intrinsic = f'@llvm.vector.partial.reduce.fadd.{shape}{target_count}f80.{shape}{source_count}f80'
    program = compile_ir(f'''
    declare {narrow} {intrinsic}({narrow},{wide})
    define i80 @compute(i80 %raw,i1 %choose) {attrs} {{
      %value = bitcast i80 %raw to x86_fp80
      %seed = insertelement {narrow} zeroinitializer, x86_fp80 0xK3FFF8000000000000000, i32 1
      %first = insertelement {wide} zeroinitializer, x86_fp80 %value, i32 1
      %lanes = insertelement {wide} %first, x86_fp80 0xK3FFF8000000000000000, i32 3
      %r = call {narrow} {intrinsic}({narrow} %seed,{wide} %lanes)
      %index = zext i1 %choose to i32
      %lane = extractelement {narrow} %r, i32 %index
      %bits = bitcast x86_fp80 %lane to i80
      ret i80 %bits
    }}''')
    assert evaluate(program,(*words(ONE),0))==(words(0),set())
    assert evaluate(program,(*words(ONE),1))==(words(THREE),set())
