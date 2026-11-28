# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Predicated binary16 extrema in native HarfBuzz."""

from itertools import product

import pytest

from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_minmax import NATIVE_OPERATIONS, reference
from test_llvm import LLVMError, WasmTrap, compile_ir, evaluate, font
from test_vp_floating_fused_selection import vector_ir


@pytest.mark.parametrize('operation', NATIVE_OPERATIONS)
@pytest.mark.parametrize('binary', [False, True])
def test_vp_half_extrema_follow_nan_and_signed_zero_rules(operation, binary, tmp_path):
    source = vector_ir(operation, 16, 2)
    values = payloads(16)
    pairs = list(zip(values, reversed(values)))
    pairs += [
        (0x7c01, 0x3c00), (0x3c00, 0xfe04), (0xfc01, 0x7e42),
        (0, 0x8000), (0x8000, 0), (0x8001, 1), (0xfc00, 0x7c00),
    ]
    with font(tmp_path, bitcode(source) if binary else source, optimize=binary) as machine:
        assert machine.manifest['vp_intrinsics'] == [f'llvm.vp.{operation}.v2f16']
        for first, second in zip(pairs, reversed(pairs)):
            operands = tuple(value for pair in zip(first, second) for value in pair)
            results = tuple(reference(operation, *pair, 16) for pair in (first, second))
            for mask, evl in product(product(range(2), repeat=2), range(3)):
                expected = tuple(result if i < evl and mask[i] else 0
                                 for i, result in enumerate(results))
                assert machine.invoke(*operands, *mask, evl) == expected


@pytest.mark.parametrize('modes,expected', [
    ('ieee', (0x8001, 1)),
    ('ieee,preserve-sign', (0x8000, 0)),
    ('ieee,positive-zero', (0, 0)),
    ('preserve-sign,ieee', (0x8000, 0)),
    ('positive-zero,ieee', (0, 0)),
])
def test_vp_half_extrema_use_generic_denormal_modes(modes, expected):
    attrs = f'"denormal-fp-math"="{modes}" "denormal-fp-math-f32"="dynamic"'
    program = compile_ir(vector_ir('minimum', 16, 2, attributes=attrs))
    assert evaluate(program, (0x8001, 1, 0x3c00, 0x3c00, 1, 1, 2)) == (expected, set())


def test_vp_half_minnum_keeps_poison_lane_local(tmp_path):
    source = '''declare <2 x half> @llvm.vp.minnum.v2f16(<2 x half>, <2 x half>, <2 x i1>, i32)
define half @compute(i1 %lane, i1 %enable, i1 %poison_mask, i1 %poison_length, i32 %evl) {
  %tail = select i1 %poison_mask, i1 poison, i1 %enable
  %mask = insertelement <2 x i1> <i1 true, i1 poison>, i1 %tail, i32 1
  %length = select i1 %poison_length, i32 poison, i32 %evl
  %extreme = call <2 x half> @llvm.vp.minnum.v2f16(<2 x half> <half 0xH7C01, half poison>,
      <2 x half> <half 1.0, half 2.0>, <2 x i1> %mask, i32 %length)
  %selected = extractelement <2 x half> %extreme, i1 %lane
  ret half %selected
}'''
    with font(tmp_path, bitcode(source), float_entry=True) as machine:
        assert machine.invoke(0, 1, 1, 0, 1) == 0x3c00
        assert machine.invoke(0, 1, 0, 0, 2) == 0x3c00
        for args, trap in [
            ((1, 1, 1, 0, 1), 'poison_result'),
            ((1, 0, 0, 0, 2), 'poison_result'),
            ((1, 1, 0, 0, 2), 'poison_result'),
            ((0, 1, 1, 0, 2), 'unsupported_poison_vp_control'),
            ((0, 1, 0, 1, 2), 'unsupported_poison_vp_control'),
            ((0, 0, 0, 0, 3), 'undefined_behavior'),
        ]:
            with pytest.raises(WasmTrap, match=trap):
                machine.invoke(*args)


@pytest.mark.parametrize('attributes,error', [
    ('strictfp', 'strictfp VP maximum'),
    ('"denormal-fp-math"="ieee,dynamic"', 'dynamic input denormal mode'),
    ('"denormal-fp-math"="dynamic,ieee"', 'dynamic output denormal mode'),
])
def test_vp_half_extrema_reject_unsupported_environment(attributes, error):
    source = vector_ir('maximum', 16, 2, attributes=attributes)
    with pytest.raises(LLVMError, match=error):
        compile_ir(source, optimize=True)
