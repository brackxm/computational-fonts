# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""PowerPC double-double canonicalization and integral rounding."""

import pytest

from test_llvm import HERE, compile_ir, evaluate, font
from test_ppc_double_compare import HALF_ULP, INF, ONE, SIGN, SNAN, TWO, words
from test_ppc_double_integers import binary64_bits
from test_x87_arithmetic import MODES


EXAMPLE = HERE/'examples'/'ppc-double-round.bc'
HALF = binary64_bits(0.5)
ONE_AND_HALF = binary64_bits(1.5)
WIDE = binary64_bits(1<<100)
QUIET = 1<<51
MAX_FINITE = INF-1
CANONICAL_CASES = (
    ((ONE,HALF_ULP),(ONE,HALF_ULP)),
    ((ONE,SIGN),(ONE,0)),
    ((ONE,1),(ONE,1)),
    ((ONE,HALF),(ONE_AND_HALF,0)),
    ((HALF,ONE),(ONE_AND_HALF,0)),
    ((ONE,SIGN|ONE),(0,0)),
    ((SIGN,ONE),(SIGN,0)),
    ((SIGN|INF,SNAN),(SIGN|INF,0)),
    ((SIGN|SNAN|0x20,ONE),(SIGN|SNAN|QUIET|0x20,0)),
    ((ONE,SIGN|SNAN),(SIGN|SNAN|QUIET,0)),
    ((MAX_FINITE,MAX_FINITE),(INF,0)),
)
NEAREST_CASES = (
    ((HALF,1),(ONE,0)),((HALF,SIGN|1),(0,0)),
    ((ONE_AND_HALF,SIGN|1),(ONE,0)),((ONE_AND_HALF,1),(TWO,0)),
    ((SIGN|HALF,1),(SIGN,0)),((SIGN|HALF,SIGN|1),(SIGN|ONE,0)),
    ((WIDE,ONE_AND_HALF),(WIDE,TWO)),((WIDE,SIGN|ONE_AND_HALF),(WIDE,SIGN|TWO)),
    ((SIGN|SNAN|0x20,ONE),(SIGN|SNAN|QUIET|0x20,0)),
)


@pytest.mark.parametrize('entry,cases', [('canonicalize',CANONICAL_CASES),('round_even',NEAREST_CASES)])
def test_ppc_double_round_shapes(tmp_path,entry,cases):
    with font(tmp_path,EXAMPLE,function=entry,optimize=True) as machine:
        for raw,expected in cases:
            assert machine.invoke(*raw)==expected


@pytest.mark.parametrize('endian',['e','E'])
@pytest.mark.parametrize('entry,cases', [
    ('canonicalize',CANONICAL_CASES),('round_even',NEAREST_CASES),
])
def test_ppc_double_round_byte_order(entry,cases,endian):
    source = EXAMPLE.with_suffix('.ll').read_text().replace('"e"',f'"{endian}"')
    program = compile_ir(source,function=entry)
    for raw,expected in cases:
        assert evaluate(program,words(raw,endian))==(words(expected,endian),set()),(entry,raw)


@pytest.mark.parametrize('mode,expected',[
    ('tonearest',(SIGN,0)),('tonearestaway',(SIGN,0)),('downward',(SIGN|ONE,0)),
    ('upward',(SIGN,0)),('towardzero',(SIGN,0)),
])
def test_constrained_ppc_double_round_observes_static_mode_and_flags(mode,expected):
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare ppc_fp128 @llvm.experimental.constrained.rint.ppcf128(ppc_fp128,metadata,metadata)
    declare i32 @fetestexcept(i32)
    define {{i128,i32}} @compute(i128 %bits) strictfp {{
      %value = bitcast i128 %bits to ppc_fp128
      %rounded = call ppc_fp128 @llvm.experimental.constrained.rint.ppcf128(ppc_fp128 %value,
          metadata !"round.{mode}",metadata !"fpexcept.strict") strictfp
      %raw = bitcast ppc_fp128 %rounded to i128
      %flags = call i32 @fetestexcept(i32 -1)
      %pair = insertvalue {{i128,i32}} poison,i128 %raw,0
      %result = insertvalue {{i128,i32}} %pair,i32 %flags,1
      ret {{i128,i32}} %result
    }}'''
    # A small positive tail makes the represented value greater than -0.5.
    program = compile_ir(source)
    assert evaluate(program,(SIGN|HALF,1))==((*expected,0x20),set())
    assert evaluate(program,(WIDE,ONE))==((WIDE,ONE,0),set())
    assert evaluate(program,(SIGN|SNAN,0))==((SIGN|SNAN|QUIET,0,1),set())
    # nearbyint uses the same rounding modes and suppresses inexact.
    nearby = compile_ir(source.replace('.rint.', '.nearbyint.'))
    assert evaluate(nearby,(SIGN|HALF,1))==((*expected,0),set())


def test_ppc_double_dynamic_round_keeps_low_component_and_total_sign():
    program = compile_ir('''
    target triple = "x86_64-unknown-linux-gnu"
    declare void @llvm.set.rounding(i32)
    declare ppc_fp128 @llvm.experimental.constrained.rint.ppcf128(ppc_fp128,metadata,metadata)
    define i128 @compute(i128 %bits,i32 %rounding) strictfp {
      call void @llvm.set.rounding(i32 %rounding) strictfp
      %value = bitcast i128 %bits to ppc_fp128
      %rounded = call ppc_fp128 @llvm.experimental.constrained.rint.ppcf128(ppc_fp128 %value,
          metadata !"round.dynamic",metadata !"fpexcept.ignore") strictfp
      %raw = bitcast ppc_fp128 %rounded to i128
      ret i128 %raw
    }''')
    mode_indices = dict(zip(('towardzero','tonearest','upward','downward','tonearestaway'),range(5)))
    inward = {'towardzero','downward'}
    for mode in MODES:
        expected = SIGN|ONE if mode in inward else 0
        assert evaluate(program,(WIDE,SIGN|HALF,mode_indices[mode]))==((WIDE,expected),set()),mode
    assert evaluate(program,(SIGN|ONE,1,0))==((SIGN,0),set())


def test_constrained_ppc_double_lrint_checks_bounds_and_inexact():
    program = compile_ir('''
    target triple = "x86_64-unknown-linux-gnu"
    declare i64 @llvm.experimental.constrained.lrint.i64.ppcf128(ppc_fp128,metadata,metadata)
    declare i32 @fetestexcept(i32)
    define {i64,i32} @compute(i128 %bits) strictfp {
      %value = bitcast i128 %bits to ppc_fp128
      %rounded = call i64 @llvm.experimental.constrained.lrint.i64.ppcf128(ppc_fp128 %value,
          metadata !"round.tonearest",metadata !"fpexcept.strict") strictfp
      %flags = call i32 @fetestexcept(i32 -1)
      %pair = insertvalue {i64,i32} poison,i64 %rounded,0
      %result = insertvalue {i64,i32} %pair,i32 %flags,1
      ret {i64,i32} %result
    }''')
    boundary = binary64_bits(1<<63)
    assert evaluate(program,(boundary,SIGN|ONE))==(((1<<63)-1,0),set())
    assert evaluate(program,(boundary,SIGN|HALF))==((0,1),set())
    assert evaluate(program,(SIGN|boundary,HALF))==((1<<63,0x20),set())
    assert evaluate(program,(ONE_AND_HALF,SIGN|1))==((1,0x20),set())


@pytest.mark.parametrize('mode,expected', [('ieee,preserve-sign',SIGN),('positive-zero,ieee',0)])
def test_ppc_double_canonicalize_uses_static_denormal_modes(mode,expected):
    source = EXAMPLE.with_suffix('.ll').read_text().replace(
        '@canonicalize(i128 %bits) {',f'@canonicalize(i128 %bits) "denormal-fp-math"="{mode}" {{')
    program = compile_ir(source,function='canonicalize')
    assert evaluate(program,(SIGN|ONE,SIGN|1))==((expected,0),set())


@pytest.mark.parametrize('scalable',[False,True])
@pytest.mark.parametrize('integer_result',[False,True])
def test_ppc_double_vp_rounding_and_lane_poison(scalable,integer_result):
    shape,count,attrs = ('nxv1','vscale x 1','vscale_range(2,2)') if scalable else ('v2','2','')
    source,mask = f'<{count} x ppc_fp128>',f'<{count} x i1>'
    cast = '%out = bitcast ppc_fp128 %r to i128'
    result,typ,name = source,'i128',f'llvm.vp.ceil.{shape}ppcf128'
    if integer_result:
        result,typ,name = f'<{count} x i64>','i64',f'llvm.vp.lrint.{shape}i64.{shape}ppcf128'
        cast = '%out = add i64 %r, 0'
    program = compile_ir(f'''
    declare {result} @{name}({source},{mask},i32)
    define {typ} @compute(i128 %bits,i1 %enabled,i32 %evl) {attrs} {{
      %value = bitcast i128 %bits to ppc_fp128
      %data = insertelement {source} poison,ppc_fp128 %value,i32 1
      %mask = insertelement {mask} zeroinitializer,i1 %enabled,i32 1
      %v = call {result} @{name}({source} %data,{mask} %mask,i32 %evl)
      %r = extractelement {result} %v,i32 1
      {cast}
      ret {typ} %out
    }}''')
    expected = (2,) if integer_result else (TWO,0)
    assert evaluate(program,(ONE_AND_HALF,1,1,2))==(expected,set())
    assert evaluate(program,(ONE_AND_HALF,1,0,2))[1]=={'trap.poison_result'}
    assert evaluate(program,(ONE_AND_HALF,1,1,1))[1]=={'trap.poison_result'}


@pytest.mark.parametrize('op,result', [('roundeven','ppc_fp128'),('lrint','i64')])
def test_ppc_double_rounding_fits_two_live_lanes(op,result):
    result_suffix = 'v2i64.' if result=='i64' else ''
    name = f'@llvm.{op}.{result_suffix}v2ppcf128'
    program = compile_ir(f'''
    declare <2 x {result}> {name}(<2 x ppc_fp128>)
    define <2 x {result}> @compute(<2 x ppc_fp128> %values) {{
      %rounded = call <2 x {result}> {name}(<2 x ppc_fp128> %values)
      ret <2 x {result}> %rounded
    }}''',float_entry=True)
    expected = (ONE,0,WIDE,TWO) if result=='ppc_fp128' else (1,0)
    assert evaluate(program,(ONE_AND_HALF,SIGN|1,WIDE,ONE_AND_HALF))==(expected,set())
