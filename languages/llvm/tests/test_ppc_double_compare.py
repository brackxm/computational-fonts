# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Numerical comparisons and classes for PowerPC double-double."""

import math
import struct
from itertools import product

import pytest

from test_llvm import HERE, compile_ir, evaluate, font


EXAMPLE = HERE/'examples'/'ppc-double-compare.bc'
SIGN = 1<<63
ONE = 0x3ff0000000000000
TWO = 0x4000000000000000
HALF_ULP = 0x3ca0000000000000
ULP = 0x3cb0000000000000
INF = 0x7ff0000000000000
QNAN = INF|(1<<51)
SNAN = INF|1
CASES = ((0,0),(SIGN,SIGN),(1,0),(SIGN|1,0),(0x10000000000000,0),(ONE,0),
         (ONE,HALF_ULP),(ONE|1,SIGN|HALF_ULP),(ONE,ULP),(ONE,1),(ONE,QNAN|7),(ONE,SNAN),
         (SIGN|ONE,SIGN|HALF_ULP),(SIGN|ONE,SIGN|1),(TWO,SIGN|ULP),(0,ONE),
         (INF,0),(SIGN|INF,1),(QNAN|4,ONE),(SNAN,0),(SIGN|SNAN,0))
PREDICATES = 'false oeq ogt oge olt ole one ord uno ueq ugt uge ult ule une true'.split()


def words(pair,endian='e'):
    return pair if endian=='e' else pair[::-1]


def binary64(raw):
    return struct.unpack('>d',raw.to_bytes(8,'big'))[0]


def class_index(pair):
    high,low = pair
    magnitude = high&(SIGN-1)
    sign = bool(high&SIGN)
    absolute_low = low&(SIGN-1)
    if magnitude>INF: return int(bool(high&(1<<51)))
    if magnitude==INF: return 2 if sign else 9
    if not magnitude: return 5 if sign else 6
    denormal = (magnitude<1<<52 or 0<absolute_low<1<<52 or
                binary64(high)+binary64(low)!=binary64(high))
    if sign: return 4 if denormal else 3
    return 7 if denormal else 8


def comparison(left,right):
    for a,b in zip(map(binary64,left),map(binary64,right)):
        if math.isnan(a) or math.isnan(b): return None
        if a<b: return -1
        if a>b: return 1
    return 0


def compare_reference(left,right,predicate):
    cmp = comparison(left,right)
    if predicate in ('false','true'): return int(predicate=='true')
    if cmp is None: return int(predicate.startswith('u'))
    if predicate=='ord': return 1
    if predicate=='uno': return 0
    return int(cmp in {'eq':(0,), 'ne':(-1,1), 'lt':(-1,), 'le':(-1,0), 'gt':(1,), 'ge':(0,1)}[predicate[1:]])


def test_double_double_comparisons_shape_from_bitcode(tmp_path):
    with font(tmp_path,EXAMPLE,function='compare',optimize=True) as machine:
        for a,b in zip(CASES,reversed(CASES)):
            expected = tuple(compare_reference(a,b,op) for op in ('oeq','olt','uno'))
            assert machine.invoke(*words(a),*words(b))==expected


def test_double_double_classification_shapes_from_big_endian_text(tmp_path):
    source = EXAMPLE.with_suffix('.ll').read_text().replace('e-p:64:64','E-p:64:64')
    with font(tmp_path,source,function='classes',optimize=True) as machine:
        for pair in CASES:
            index = class_index(pair)
            expected = (int(index==0),int(index in (4,7)),int(index in (3,8)),int(index==5))
            assert machine.invoke(*words(pair,'E'))==expected,pair


@pytest.mark.parametrize('endian',['e','E'])
def test_double_double_all_comparison_predicates(endian):
    uses = '\n'.join(f'  %b{i} = fcmp {predicate} ppc_fp128 %left,%right' for i,predicate in enumerate(PREDICATES))
    values = '\n'.join(
        f'  %v{i} = insertelement <16 x i1> {f"%v{i-1}" if i else "poison"}, i1 %b{i}, i32 {i}'
        for i in range(16))
    program = compile_ir(f'''
    target datalayout = "{endian}-p:64:64"
    define <16 x i1> @compute(i128 %a,i128 %b) {{
      %left = bitcast i128 %a to ppc_fp128
      %right = bitcast i128 %b to ppc_fp128
      {uses}
      {values}
      ret <16 x i1> %v15
    }}''')
    for a,b in product(CASES,repeat=2):
        expected = tuple(compare_reference(a,b,op) for op in PREDICATES)
        assert evaluate(program,(*words(a,endian),*words(b,endian)))==(expected,set()),(a,b)


@pytest.mark.parametrize('signaling',[False,True])
@pytest.mark.parametrize('behavior',['strict','ignore'])
def test_constrained_double_double_comparison_exceptions(signaling,behavior):
    name = 'llvm.experimental.constrained.fcmp'+('s' if signaling else '')+'.ppcf128'
    program = compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare i1 @{name}(ppc_fp128,ppc_fp128,metadata,metadata)
    declare i32 @fetestexcept(i32)
    define {{i1,i32}} @compute(i128 %a,i128 %b) strictfp {{
      %left = bitcast i128 %a to ppc_fp128
      %right = bitcast i128 %b to ppc_fp128
      %ordered = call i1 @{name}(ppc_fp128 %left,ppc_fp128 %right,
          metadata !"ord",metadata !"fpexcept.{behavior}") strictfp
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i1,i32}} poison,i1 %ordered,0
      %result = insertvalue {{i1,i32}} %first,i32 %flags,1
      ret {{i1,i32}} %result
    }}''')
    for a,b in product(CASES,repeat=2):
        ordered = int(comparison(a,b) is not None)
        snan = any((raw&(SIGN-1))>INF and not raw&(1<<51) for raw in (a[0],b[0]))
        if binary64(a[0])==binary64(b[0]):
            snan |= any((raw&(SIGN-1))>INF and not raw&(1<<51) for raw in (a[1],b[1]))
        invalid = int(behavior=='strict' and (not ordered if signaling else snan))
        assert evaluate(program,(*words(a),*words(b)))==((ordered,invalid),set()),(a,b)


@pytest.mark.parametrize('mode',['ieee','preserve-sign','positive-zero'])
def test_double_double_comparison_respects_static_denormal_modes(mode):
    program = compile_ir(f'''
    define i1 @compute(i128 %raw) "denormal-fp-math"="ieee,{mode}" {{
      %value = bitcast i128 %raw to ppc_fp128
      %is_zero = fcmp oeq ppc_fp128 %value, 0xM00000000000000000000000000000000
      ret i1 %is_zero
    }}''')
    for pair in ((1,0),(SIGN|1,0),(ONE,1),(SIGN|ONE,SIGN|1),(ONE,HALF_ULP)):
        flush = mode!='ieee' and class_index(pair) in (4,7)
        assert evaluate(program,words(pair))==((int(flush),),set())


def test_double_double_class_contract_and_fast_math_use_the_high_part():
    program = compile_ir('''
    define ppc_fp128 @identity(ppc_fp128 %arg) { ret ppc_fp128 %arg }
    define i128 @compute(i128 %raw) {
      %value = bitcast i128 %raw to ppc_fp128
      %checked = call ppc_fp128 @identity(ppc_fp128 nofpclass(sub) %value)
      %sign = fneg nnan ninf ppc_fp128 %checked
      %bits = bitcast ppc_fp128 %sign to i128
      ret i128 %bits
    }''',function='compute')
    pair = ONE,HALF_ULP
    assert evaluate(program,words(pair))==(words((SIGN|ONE,SIGN|HALF_ULP)),set())
    for pair in ((ONE,1),(SNAN,0),(INF,0)):
        assert evaluate(program,words(pair))[1]=={'trap.poison_result'}


@pytest.mark.parametrize('scalable',[False,True])
def test_vp_double_double_comparison_and_classification(scalable):
    shape,count,attributes = ('nxv1','vscale x 1','vscale_range(2,2)') if scalable else ('v2','2','')
    vector,mask = f'<{count} x ppc_fp128>',f'<{count} x i1>'
    program = compile_ir(f'''
    declare {mask} @llvm.vp.fcmp.{shape}ppcf128({vector},{vector},metadata,{mask},i32)
    declare {mask} @llvm.vp.is.fpclass.{shape}ppcf128({vector},i32,{mask},i32)
    define {{i1,i1}} @compute(i128 %a,i128 %b,i1 %enabled,i32 %evl) {attributes} {{
      %left = bitcast i128 %a to ppc_fp128
      %right = bitcast i128 %b to ppc_fp128
      %x = insertelement {vector} poison,ppc_fp128 %left,i32 1
      %y = insertelement {vector} poison,ppc_fp128 %right,i32 1
      %mask = insertelement {mask} zeroinitializer,i1 %enabled,i32 1
      %compared = call {mask} @llvm.vp.fcmp.{shape}ppcf128(
          {vector} %x,{vector} %y,metadata !"olt",{mask} %mask,i32 %evl)
      %classified = call {mask} @llvm.vp.is.fpclass.{shape}ppcf128(
          {vector} %x,i32 144,{mask} %mask,i32 %evl)
      %less = extractelement {mask} %compared,i32 1
      %sub = extractelement {mask} %classified,i32 1
      %a1 = insertvalue {{i1,i1}} poison,i1 %less,0
      %result = insertvalue {{i1,i1}} %a1,i1 %sub,1
      ret {{i1,i1}} %result
    }}''')
    args = (*words((ONE,1)),*words((ONE,HALF_ULP)))
    assert evaluate(program,(*args,1,2))==((1,1),set())
    assert evaluate(program,(*args,1,1))[1]=={'trap.poison_result'}
    assert evaluate(program,(*args,0,2))[1]=={'trap.poison_result'}
