# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Predicated binary16 fused arithmetic in native HarfBuzz."""

from itertools import product
import random

import pytest

from test_bits_hints import bitcode
from test_floating_fma import half_fma_reference
from test_llvm import LLVMError, WasmTrap, compile_ir, font
from test_vp_floating_fused_selection import FUSED, vector_ir


@pytest.mark.parametrize('op,binary', [('fma', False), ('fmuladd', True)])
def test_vp_half_fused_rounds_once_per_enabled_lane(op, binary, tmp_path):
    source = vector_ir(op, 16, 2)
    cases = [
        (0x3c01, 0x3bfe, 0xbc00),  # Cancellation exposes the low product bits.
        (0x7bff, 0x4000, 0xfbff),  # The exact product alone would overflow.
        (0x3c01, 0x3e00, 1),       # Subnormal addend tips a halfway product.
        (1, 0x3800, 1),            # Subnormal halfway result rounds to even.
        (0x8001, 0x3800, 0),       # Negative halfway result rounds to -0.
        (0x8000, 0x3c00, 0x8000),
        (0x7c00, 0, 0x3c00),
        (0x7c00, 0x3c00, 0xfc00),
        (0xfc01, 0x3c00, 0),
        (0x3c00, 0x3c00, 0x7e43),
        (0xfc00, 0x3c00, 0),
    ]
    rng = random.Random(417)
    cases += [tuple(rng.getrandbits(16) for _ in range(3)) for _ in range(32)]
    with font(tmp_path, bitcode(source) if binary else source, optimize=binary) as machine:
        assert machine.manifest['vp_intrinsics'] == [f'llvm.vp.{op}.v2f16']
        for lane0, lane1 in zip(cases, reversed(cases)):
            args = tuple(value for pair in zip(lane0, lane1) for value in pair)
            results = [half_fma_reference(*lane) for lane in (lane0, lane1)]
            for mask in product(range(2), repeat=2):
                for evl in range(3):
                    expected = tuple(value if mask[lane] and lane < evl else 0
                                     for lane, value in enumerate(results))
                    assert machine.invoke(*args, *mask, evl) == expected, (op, args, mask, evl)


@pytest.mark.parametrize('op', FUSED)
def test_vp_half_fused_uses_generic_denormal_modes(op, tmp_path):
    attributes = '"denormal-fp-math"="preserve-sign,positive-zero" "denormal-fp-math-f32"="dynamic,dynamic"'
    source = vector_ir(op, 16, 2, attributes=attributes)
    with font(tmp_path, bitcode(source)) as machine:
        # The first lane flushes its two subnormal operands. The second lane
        # computes a negative subnormal from two normal operands and flushes its result.
        assert machine.invoke(1, 0x8400, 0x3800, 0x3800, 1, 0, 1, 1, 2) == (0, 0x8000)


@pytest.mark.parametrize('op', FUSED)
def test_vp_half_fused_poison_obeys_mask_and_vector_length(op, tmp_path):
    intrinsic = f'@llvm.vp.{op}.v2f16'
    source = f'''declare <2 x half> {intrinsic}(<2 x half>, <2 x half>, <2 x half>, <2 x i1>, i32)
define i16 @compute(i1 %lane, i1 %enable, i1 %poison_mask, i1 %poison_length, i32 %evl) {{
  %second_enabled = select i1 %poison_mask, i1 poison, i1 %enable
  %mask = insertelement <2 x i1> <i1 true, i1 poison>, i1 %second_enabled, i32 1
  %length = select i1 %poison_length, i32 poison, i32 %evl
  %value = call <2 x half> {intrinsic}(<2 x half> <half 0xH3C01, half 1.0>,
      <2 x half> <half 0xH3BFE, half 1.0>, <2 x half> <half -1.0, half poison>,
      <2 x i1> %mask, i32 %length)
  %selected = extractelement <2 x half> %value, i1 %lane
  %bits = bitcast half %selected to i16
  ret i16 %bits
}}'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0, 1, 1, 0, 1) == 0x8010
        assert machine.invoke(0, 0, 0, 0, 2) == 0x8010
        assert machine.invoke(0, 1, 0, 0, 2) == 0x8010
        for args, diagnostic in [
            ((0, 1, 0, 0, 0), 'poison_result'),
            ((1, 1, 0, 0, 1), 'poison_result'),
            ((1, 0, 0, 0, 2), 'poison_result'),
            ((1, 1, 0, 0, 2), 'poison_result'),
            ((0, 1, 1, 0, 2), 'unsupported_poison_vp_control'),
            ((0, 1, 0, 1, 2), 'unsupported_poison_vp_control'),
            ((0, 1, 0, 0, 3), 'undefined_behavior'),
        ]:
            with pytest.raises(WasmTrap, match=diagnostic):
                machine.invoke(*args)


@pytest.mark.parametrize('op', FUSED)
@pytest.mark.parametrize('attributes,call_flags,call_attributes,error', [
    ('strictfp', '', '', 'strictfp'),
    ('', '', ' strictfp', 'strictfp'),
    ('"denormal-fp-math"="ieee,dynamic"', '', '', 'dynamic input denormal mode'),
    ('"denormal-fp-math"="dynamic,ieee"', '', '', 'dynamic output denormal mode'),
    ('', 'nnan nsz ', '', 'fast-math'),
])
def test_vp_half_fused_rejects_unsupported_environment(op, attributes, call_flags, call_attributes, error):
    source = vector_ir(op, 16, 2, attributes=attributes)
    source = source.replace('%value = call ', f'%value = call {call_flags}')
    source = source.replace('i32 %evl)\n', f'i32 %evl){call_attributes}\n')
    with pytest.raises(LLVMError, match=error):
        compile_ir(source, optimize=True)


@pytest.mark.parametrize('op', FUSED)
def test_vp_half_fused_rejects_mismatched_mask_lanes(op):
    intrinsic = f'@llvm.vp.{op}.v2f16'
    source = f'''declare <2 x half> {intrinsic}(<2 x half>, <2 x half>, <2 x half>, <1 x i1>, i32)
define void @compute() {{
  %value = call <2 x half> {intrinsic}(<2 x half> zeroinitializer, <2 x half> zeroinitializer,
      <2 x half> zeroinitializer, <1 x i1> zeroinitializer, i32 2)
  ret void
}}'''
    with pytest.raises(LLVMError, match='incorrect argument type|matching data, mask and result shapes'):
        compile_ir(source, optimize=True)
