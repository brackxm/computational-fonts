# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Exercise binary16 VP reduction rounding, extrema, and lane controls."""

from itertools import product
import math
import operator

import pytest

from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_extrema_reduce import EXTREMA
from test_floating_integer import float_bits
from test_floating_minmax import number, reference
from test_llvm import LLVMError, WasmTrap, compile_ir, evaluate, font


ARITHMETIC = {'fadd': operator.add, 'fmul': operator.mul}
OPERATIONS = (*ARITHMETIC, *EXTREMA)


def reduction_source(op, *, attributes='', flags='', call_attributes=''):
    intrinsic = f'llvm.vp.reduce.{op}.v2f16'
    return f'''declare half @{intrinsic}(half, <2 x half>, <2 x i1>, i32)
define half @compute(half %start, <2 x half> %values, <2 x i1> %mask, i32 %evl) {attributes} {{
    %result = call {flags}half @{intrinsic}(half %start, <2 x half> %values, <2 x i1> %mask, i32 %evl) {call_attributes}
    ret half %result
}}'''


def reduction_step(op, accumulator, operand):
    if op in EXTREMA:
        return reference(EXTREMA[op], accumulator, operand, 16)
    result = ARITHMETIC[op](number(accumulator, 16), number(operand, 16))
    return 0x7e00 if math.isnan(result) else float_bits(result, 16)


@pytest.mark.parametrize('op', OPERATIONS)
@pytest.mark.parametrize('binary', [False, True])
def test_vp_half_reductions_fold_enabled_lanes_in_order(op, binary, tmp_path):
    source = reduction_source(op)
    values = payloads(16)
    cases = [(start, values[-i - 1], values[i // 2]) for i, start in enumerate(values)]
    cases.extend([(0x8000, 0x8000, 0), (0, 0x8000, 0x8000), (0, 0x7c01, 0x8000)])
    if op == 'fadd':
        # Adding 1 to 2048 first rounds back to 2048.
        cases.extend([(0x6800, 0x3c00, 0xe800), (0x6800, 0xe800, 0x3c00)])
    if op == 'fmul':
        # The first multiplication can overflow or underflow before the second.
        cases.extend([(0x7bff, 0x4000, 0x3800), (0x7bff, 0x3800, 0x4000),
                      (1, 0x3800, 0x4000), (1, 0x4000, 0x3800)])
    with font(tmp_path, bitcode(source) if binary else source,
              float_entry=True, optimize=binary) as machine:
        assert machine.manifest['vp_intrinsics'] == [f'llvm.vp.reduce.{op}.v2f16']
        for start, *lanes in cases:
            for first, second, evl in product(range(2), range(2), range(3)):
                expected = start
                for lane, (value, enabled) in enumerate(zip(lanes, (first, second))):
                    if enabled and lane < evl:
                        expected = reduction_step(op, expected, value)
                args = (start, *lanes, first, second, evl)
                assert machine.invoke(*args) == expected, (op, args)


@pytest.mark.parametrize('op,mode,values,expected', [
    ('fmaximum', 'positive-zero,ieee', (0x8002, 0x8001, 0x8000), 0x8000),
    ('fmaximum', 'ieee,positive-zero', (0x8002, 0x8001, 0x8000), 0),
    ('fmul', 'positive-zero,ieee', (0x8400, 0x3800, 0x4000), 0),
    ('fmul', 'ieee,preserve-sign', (0x8400, 0x3800, 0x4000), 0x8000),
])
def test_vp_half_reduction_applies_generic_denormal_modes(op, mode, values, expected):
    attributes = f'"denormal-fp-math"="{mode}" "denormal-fp-math-f32"="dynamic"'
    program = compile_ir(reduction_source(op, attributes=attributes), float_entry=True)
    assert evaluate(program, (*values, 1, 1, 2)) == ((expected,), set())
    for start in (0x8001, 0xfc01):
        assert evaluate(program, (start, *values[1:], 0, 0, 2)) == ((start,), set())
        assert evaluate(program, (start, *values[1:], 1, 1, 0)) == ((start,), set())


@pytest.mark.parametrize('op', OPERATIONS)
def test_vp_half_reductions_ignore_disabled_poison_and_validate_controls(op, tmp_path):
    intrinsic = f'llvm.vp.reduce.{op}.v2f16'
    source = f'''declare half @{intrinsic}(half, <2 x half>, <2 x i1>, i32)
define half @compute(i1 %poison_start, i1 %enable, i1 %poison_mask, i1 %poison_length, i32 %evl) {{
  %start = select i1 %poison_start, half poison, half 2.0
  %length = select i1 %poison_length, i32 poison, i32 %evl
  %tail = select i1 %poison_mask, i1 poison, i1 %enable
  %mask = insertelement <2 x i1> <i1 true, i1 poison>, i1 %tail, i32 1
  %value = call half @{intrinsic}(half %start, <2 x half> <half 1.0, half poison>, <2 x i1> %mask, i32 %length)
  ret half %value
}}'''
    expected = reduction_step(op, 0x4000, 0x3c00)
    with font(tmp_path, bitcode(source), float_entry=True) as machine:
        assert machine.invoke(0, 1, 1, 0, 1) == expected
        assert machine.invoke(0, 0, 0, 0, 2) == expected
        assert machine.invoke(0, 1, 1, 0, 0) == 0x4000
        for args, diagnostic in [
            ((1, 0, 0, 0, 0), 'poison_result'),
            ((0, 1, 0, 0, 2), 'poison_result'),
            ((0, 1, 1, 0, 2), 'unsupported_poison_vp_control'),
            ((0, 0, 0, 1, 1), 'unsupported_poison_vp_control'),
            ((0, 0, 0, 0, 3), 'undefined_behavior'),
        ]:
            with pytest.raises(WasmTrap, match=diagnostic):
                machine.invoke(*args)


@pytest.mark.parametrize('options,error', [
    ({'attributes': 'strictfp'}, 'strictfp'),
    ({'call_attributes': 'strictfp'}, 'strictfp'),
    ({'attributes': '"denormal-fp-math"="ieee,dynamic"'}, 'dynamic input denormal mode'),
    ({'attributes': '"denormal-fp-math"="dynamic,ieee"'}, 'dynamic output denormal mode'),
    ({'flags': 'nnan '}, 'fast-math'),
])
def test_vp_half_reduction_rejects_unsupported_environment(options, error):
    source = reduction_source('fadd', **options)
    with pytest.raises(LLVMError, match=error):
        compile_ir(source, float_entry=True, optimize=True)
