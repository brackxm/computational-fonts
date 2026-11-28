# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Binary16 VP square root, lane controls and denormal modes."""
import math

import pytest

from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_integer import float_bits
from test_floating_minmax import number
from test_llvm import LLVMError, WasmTrap, compile_ir, evaluate, font


def sqrt_source(attributes='', flags='', call_attributes=''):
    return f'''declare <2 x half> @llvm.vp.sqrt.v2f16(<2 x half>, <2 x i1>, i32)
define half @compute(<2 x half> %values, <2 x i1> %mask, i32 %evl, i1 %lane) {attributes} {{
    %root = call {flags}<2 x half> @llvm.vp.sqrt.v2f16(<2 x half> %values, <2 x i1> %mask, i32 %evl) {call_attributes}
    %selected = extractelement <2 x half> %root, i1 %lane
    ret half %selected
}}'''


def reference(bits):
    value = number(bits, 16)
    if value < 0 or math.isnan(value):
        return 0x7e00
    return float_bits(math.sqrt(value), 16)


@pytest.mark.parametrize('binary', [False, True])
def test_vp_half_sqrt_rounds_enabled_lanes(binary, tmp_path):
    source = sqrt_source()
    inputs = payloads(16) + [0x3555, 0x3fff, 0x4000, 0x4001, 0x4800, 0x4880]
    with font(tmp_path, bitcode(source) if binary else source, float_entry=True, optimize=binary) as machine:
        assert machine.manifest['vp_intrinsics'] == ['llvm.vp.sqrt.v2f16']
        for index, left in enumerate(inputs):
            right = inputs[(index + 7) % len(inputs)]
            assert machine.invoke(left, right, 1, 1, 2, 0) == reference(left)
            assert machine.invoke(left, right, 0, 1, 2, 1) == reference(right)
            assert machine.invoke(left, right, 1, 1, 1, 0) == reference(left)


def test_vp_half_sqrt_propagates_lane_poison_and_checks_controls(tmp_path):
    source = '''declare <2 x half> @llvm.vp.sqrt.v2f16(<2 x half>, <2 x i1>, i32)
define i16 @compute(i1 %lane, i1 %enable, i1 %poison_mask, i1 %poison_length, i32 %evl) {
    %tail = select i1 %poison_mask, i1 poison, i1 %enable
    %mask = insertelement <2 x i1> <i1 true, i1 poison>, i1 %tail, i32 1
    %length = select i1 %poison_length, i32 poison, i32 %evl
    %root = call <2 x half> @llvm.vp.sqrt.v2f16(
      <2 x half> <half 2.0, half poison>, <2 x i1> %mask, i32 %length)
    %selected = extractelement <2 x half> %root, i1 %lane
    %result = bitcast half %selected to i16
    ret i16 %result
}'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0, 1, 1, 0, 1) == 0x3da8
        assert machine.invoke(0, 0, 0, 0, 2) == 0x3da8
        assert machine.invoke(0, 1, 0, 0, 2) == 0x3da8
        for inputs, trap in [
            ((0, 1, 1, 0, 0), 'poison_result'),
            ((1, 1, 0, 0, 1), 'poison_result'),
            ((1, 0, 0, 0, 2), 'poison_result'),
            ((1, 1, 0, 0, 2), 'poison_result'),
            ((0, 1, 1, 0, 2), 'unsupported_poison_vp_control'),
            ((0, 1, 0, 1, 2), 'unsupported_poison_vp_control'),
            ((0, 1, 0, 0, 3), 'undefined_behavior'),
        ]:
            with pytest.raises(WasmTrap, match=trap):
                machine.invoke(*inputs)


@pytest.mark.parametrize('mode,expected', [
    ('dynamic,ieee', (0x0c00, 0x7e00)),
    ('dynamic,preserve-sign', (0, 0x8000)),
    ('ieee,positive-zero', (0, 0)),
])
def test_vp_half_sqrt_uses_generic_input_denormal_mode(mode, expected):
    attributes = f'"denormal-fp-math"="{mode}" "denormal-fp-math-f32"="dynamic"'
    program = compile_ir(sqrt_source(attributes), float_entry=True)
    for lane, result in enumerate(expected):
        assert evaluate(program, (1, 0x8001, 1, 1, 2, lane)) == ((result,), set())


@pytest.mark.parametrize('attributes,flags,call_attributes,error', [
    ('"denormal-fp-math"="ieee,dynamic"', '', '', 'dynamic input denormal mode'),
    ('strictfp', '', '', 'strictfp VP sqrt'),
    ('', '', 'strictfp', 'strictfp VP sqrt'),
    ('', 'nnan ', '', 'fast-math'),
])
def test_vp_half_sqrt_rejects_unsupported_environment(attributes, flags, call_attributes, error):
    with pytest.raises(LLVMError, match=error):
        compile_ir(sqrt_source(attributes, flags, call_attributes), float_entry=True, optimize=True)
