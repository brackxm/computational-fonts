# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Binary128 square roots with exact integer reference rounding."""

from math import isqrt
from random import Random

import pytest

from test_fp128_numeric import INF, ONE, QNAN, SIGN, words
from test_llvm import HERE, WasmTrap, compile_ir, evaluate, font


BIAS = 16383
FRACTION_BITS = 112
FRACTION_MASK = (1<<FRACTION_BITS)-1
QUIET_BIT = 1<<(FRACTION_BITS-1)
EXAMPLE = HERE/'examples'/'fp128-sqrt.bc'
TWO = (BIAS+1)<<FRACTION_BITS
THREE = TWO+(1<<(FRACTION_BITS-1))
CASES = (0,SIGN,1,3,FRACTION_MASK,1<<FRACTION_BITS,ONE-1,ONE,ONE+1,TWO,
         INF-1,INF,SIGN|INF,INF|1,QNAN|7,SIGN|QNAN|7,SIGN|ONE,SIGN|1)


def square_root(bits,mode='tonearest'):
    magnitude = bits & (SIGN-1)
    if magnitude>INF:
        return QNAN,0 if bits&QUIET_BIT else 1
    if magnitude==0 or bits==INF:
        return bits,0
    if bits&SIGN:
        return QNAN,1
    exponent = bits>>FRACTION_BITS
    significand = (bits&FRACTION_MASK) | (1<<FRACTION_BITS if exponent else 0)
    scale = (exponent or 1)-BIAS-FRACTION_BITS
    root_exponent = (scale+significand.bit_length()-1)//2
    radicand = significand<<(scale+2*(FRACTION_BITS-root_exponent))
    root = isqrt(radicand)
    inexact = root**2 != radicand
    if mode=='upward':
        root += inexact
    elif mode in ('tonearest','tonearestaway'):
        # A half-integer squared cannot equal an integer radicand.
        root += 4*radicand>(2*root+1)**2
    return ((root_exponent+BIAS-1)<<FRACTION_BITS)+root,0x20 if inexact else 0


def test_full_width_square_root_matches_exact_reference_in_harfbuzz(tmp_path):
    random = Random(23)
    inputs = CASES+tuple(random.randrange(1,INF) for _ in range(12))
    with font(tmp_path,EXAMPLE,function='scalar_root',optimize=True) as machine:
        for bits in inputs:
            assert machine.invoke(*words(bits))==words(square_root(bits)[0]),hex(bits)


def test_vp_square_root_obeys_mask_and_scalable_length(tmp_path):
    with font(tmp_path,EXAMPLE,function='predicated_root') as machine:
        assert machine.invoke(*words(ONE+1),1,1,0)==words(ONE)
        assert machine.invoke(*words(QNAN),1,2,0)==words(QNAN)
        assert machine.invoke(*words(SIGN|ONE),0,2,1)==words(THREE)
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(*words(ONE),0,2,0)
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(*words(ONE),1,1,1)


def test_fixed_vector_roots_apply_the_static_input_denormal_mode():
    program=compile_ir('''
    declare <2 x fp128> @llvm.sqrt.v2f128(<2 x fp128>)
    define <2 x i128> @compute(i128 %bits) "denormal-fp-math"="dynamic,preserve-sign" {
      %value = bitcast i128 %bits to fp128
      %lanes = insertelement <2 x fp128> <fp128 poison, fp128 f0x40022000000000000000000000000000>,
                              fp128 %value, i32 0
      %roots = call <2 x fp128> @llvm.sqrt.v2f128(<2 x fp128> %lanes)
      %raw = bitcast <2 x fp128> %roots to <2 x i128>
      ret <2 x i128> %raw
    }''')
    assert evaluate(program,words(SIGN|1))==((*words(SIGN),*words(THREE)),set())
    assert evaluate(program,words(1))==((*words(0),*words(THREE)),set())


@pytest.mark.parametrize('mode,exceptions',[
    ('tonearest','strict'),('tonearestaway','strict'),('upward','strict'),
    ('downward','strict'),('towardzero','strict'),('upward','ignore'),
])
def test_constrained_fp128_sqrt_uses_static_rounding_and_status(mode,exceptions):
    program=compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare fp128 @llvm.experimental.constrained.sqrt.f128(fp128, metadata, metadata)
    declare i32 @fetestexcept(i32)
    define {{i128, i32}} @compute(i128 %bits) strictfp {{
      %value = bitcast i128 %bits to fp128
      %root = call fp128 @llvm.experimental.constrained.sqrt.f128(fp128 %value,
          metadata !"round.{mode}", metadata !"fpexcept.{exceptions}") strictfp
      %raw = bitcast fp128 %root to i128
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i128, i32}} poison, i128 %raw, 0
      %both = insertvalue {{i128, i32}} %first, i32 %flags, 1
      ret {{i128, i32}} %both
    }}''')
    random = Random(813)
    for bits in (*CASES,*(random.randrange(1,INF) for _ in range(16))):
        expected,flags = square_root(bits,mode)
        if exceptions=='ignore':
            flags = 0
        assert evaluate(program,words(bits))==((*words(expected),flags),set()),hex(bits)
