# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Predicated fused arithmetic and bit-exact floating vector selection."""
from itertools import product
import json
import math

import pytest

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, evaluate, font
from build_examples import DEMOS, demo_options
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_integer import float_bits
from test_floating_minmax import number
from test_vectors import native_vector


FUSED = ('fma', 'fmuladd')
SELECTION = ('select', 'merge')
EXAMPLE = HERE / 'examples/vp-floating-fused-selection.ll'


def vector_ir(op, width, lanes, *, native=False, attributes=''):
    ints = f'<{lanes} x i{width}>'
    typ = {16: 'half', 32: 'float', 64: 'double'}[width]
    floats = f'<{lanes} x {typ}>'
    mask, lengths = f'<{lanes} x i1>', f'<{lanes} x i32>'
    selection = op in SELECTION
    operands = ('a', 'b', 'c') if op in FUSED else ('a', 'b')
    name = f'@llvm.vp.{op}.v{lanes}f{width}'
    parameters = [floats] * len(operands)
    args = [f'{floats} %{value}' for value in operands]
    if native:
        if selection:
            declaration = ''
            operation = f'select {mask} %mask, {", ".join(args)}'
        else:
            name = f'@llvm.{"fma" if op in FUSED else op}.v{lanes}f{width}'
            declaration = f'declare {floats} {name}({", ".join(parameters)})'
            operation = f'call {floats} {name}({", ".join(args)})'
    else:
        if selection:
            parameters.insert(0, mask)
            args.insert(0, f'{mask} %mask')
        else:
            parameters.append(mask)
            args.append(f'{mask} %mask')
        declaration = f'declare {floats} {name}({", ".join(parameters)}, i32)'
        operation = f'call {floats} {name}({", ".join(args)}, i32 %evl)'
    inputs = ', '.join(f'{ints} %{value}_bits' for value in operands)
    casts = '\n'.join(f'  %{value} = bitcast {ints} %{value}_bits to {floats}' for value in operands)
    indices = ', '.join(f'i32 {lane}' for lane in range(lanes))
    if selection:
        condition, fallback = '%within', '%b_bits' if op == 'merge' else 'zeroinitializer'
    else:
        condition, fallback = '%enabled', 'zeroinitializer'
    return f'''{declaration}
define {ints} @compute({inputs}, {mask} %mask, i32 %evl) {attributes} {{
{casts}
  %value = {operation}
  %bits = bitcast {floats} %value to {ints}
  %length_lane = insertelement {lengths} poison, i32 %evl, i32 0
  %length = shufflevector {lengths} %length_lane, {lengths} poison, {lengths} zeroinitializer
  %within = icmp ult {lengths} <{indices}>, %length
  %enabled = and {mask} %within, %mask
  %result = select {mask} {condition}, {ints} %bits, {ints} {fallback}
  ret {ints} %result
}}'''


@pytest.mark.parametrize('op,width,binary', [
    *((op, width, width == 64) for op in FUSED + ('copysign',) + SELECTION for width in (32, 64)),
    *((op, 16, binary) for op in SELECTION for binary in (False, True)),
])
def test_vp_fused_and_selection_match_native(op, width, binary, tmp_path):
    lanes = 1 if op in FUSED and width == 64 else 2
    source = vector_ir(op, width, lanes)
    source = bitcode(source) if binary else source
    bits = payloads(width)
    cases = [(value, bits[-i - 1], bits[i // 2]) for i, value in enumerate(bits)]
    if op in FUSED:
        one = float_bits(1.0, width)
        cases += [(one + 1, one - 2, float_bits(-1.0, width)), (0, bits[6], one)]
    with native_vector(tmp_path, vector_ir(op, width, lanes, native=True), link_flags=('-lm',)) as native, font(
        tmp_path, source, optimize=binary
    ) as machine:
        assert machine.manifest['vp_intrinsics'] == [f'llvm.vp.{op}.v{lanes}f{width}']
        for i, (a, b, c) in enumerate(cases):
            other_a, other_b, other_c = cases[(i + 5) % len(cases)]
            operands = (a, other_a)[:lanes] + (b, other_b)[:lanes]
            if op in FUSED:
                operands += (c, other_c)[:lanes]
            for mask in product(range(2), repeat=lanes):
                for evl in {i % (lanes + 1), lanes}:
                    args = operands + mask + (evl,)
                    expected = native(*args)
                    if op in FUSED:
                        values = (expected,) if lanes == 1 else expected
                        values = tuple(bits[8] if math.isnan(number(value, width)) else value for value in values)
                        expected = values[0] if lanes == 1 else values
                    assert machine.invoke(*args) == expected, (op, args)


@pytest.mark.parametrize('op,expected', [
    ('copysign', (0x80000001, 0x7f800001)),
    ('select', (1, 0xff800001)),
    ('merge', (1, 0xff800001)),
])
def test_vp_bit_operations_preserve_payload_through_denormal_attributes(op, expected):
    attributes = '"denormal-fp-math"="positive-zero"'
    program = compile_ir(vector_ir(op, 32, 2, attributes=attributes))
    args = (1, 0xff800001, 0x80000000, 0, 1, 1, 2)
    assert evaluate(program, args) == (expected, set())


@pytest.mark.parametrize('op', SELECTION)
def test_vp_half_selection_preserves_payload_through_denormal_attributes(op, tmp_path):
    attributes = '"denormal-fp-math"="positive-zero" "denormal-fp-math-f32"="ieee"'
    with font(tmp_path, bitcode(vector_ir(op, 16, 2, attributes=attributes))) as machine:
        assert machine.invoke(1, 0xFC01, 0x8000, 0, 1, 1, 2) == (1, 0xFC01)


@pytest.mark.parametrize('op', FUSED)
def test_vp_fused_arithmetic_applies_static_denormal_mode(op):
    attributes = '"denormal-fp-math-f32"="ieee,preserve-sign"'
    program = compile_ir(vector_ir(op, 32, 2, attributes=attributes))
    args = (1, 0x80000001, 0x4b000000, 0x4b000000, 0, 0x80000000, 1, 1, 2)
    assert evaluate(program, args) == ((0, 0x80000000), set())


@pytest.mark.parametrize('op', SELECTION)
@pytest.mark.parametrize('width,typ,one', [(16, 'half', 0x3C00), (32, 'float', 0x3F800000)])
def test_vp_selection_ignores_tail_condition_and_preserves_fallback_poison(op, width, typ, one, tmp_path):
    name = f'@llvm.vp.{op}.v2f{width}'
    floats = f'<2 x {typ}>'
    source = f'''declare {floats} {name}(<2 x i1>, {floats}, {floats}, i32)
define i{width} @compute(i1 %lane, i1 %pick, i1 %poison_fallback, i32 %evl) {{
  %condition = insertelement <2 x i1> poison, i1 %pick, i32 0
  %fallback = select i1 %poison_fallback, {typ} poison, {typ} -0.0
  %second = insertelement {floats} poison, {typ} %fallback, i32 1
  %value = call {floats} {name}(<2 x i1> %condition, {floats} <{typ} 1.0, {typ} poison>,
                                {floats} %second, i32 %evl)
  %selected = extractelement {floats} %value, i1 %lane
  %bits = bitcast {typ} %selected to i{width}
  ret i{width} %bits
}}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0, 1, 0, 1) == one
        assert machine.invoke(1, 1, 0, 1) == ((1 << (width - 1)) if op == 'merge' else 0)
        for args in ((0, 0, 0, 1), (1, 1, 0, 2)):
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(*args)
        if op == 'merge':
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(1, 1, 1, 1)
        else:
            assert machine.invoke(1, 1, 1, 1) == 0
        with pytest.raises(WasmTrap, match='unsupported_vp_pivot' if op == 'merge' else 'undefined_behavior'):
            machine.invoke(0, 1, 0, 3)


@pytest.mark.parametrize('op', SELECTION)
def test_vp_half_selection_retains_only_selected_pointer_origins(op, tmp_path):
    name = f'@llvm.vp.{op}.v2f16'
    source = f'''declare <2 x half> {name}(<2 x i1>, <2 x half>, <2 x half>, i32)
define i32 @compute(i32 %data, i1 %pick, i1 %lane, i32 %evl) {{
  %target = alloca i32
  store i32 %data, ptr %target
  %address = ptrtoint ptr %target to i64
  %high = lshr i64 %address, 32
  %id = trunc i64 %high to i16
  %materialized = bitcast i16 %id to half
  %yes = insertelement <2 x half> <half poison, half 0xH0001>, half %materialized, i32 0
  %no = insertelement <2 x half> <half 0xH0001, half poison>, half %materialized, i32 1
  %condition = insertelement <2 x i1> <i1 poison, i1 true>, i1 %pick, i32 0
  %result = call <2 x half> {name}(<2 x i1> %condition, <2 x half> %yes, <2 x half> %no, i32 %evl)
  %selected = extractelement <2 x half> %result, i1 %lane
  %bits = bitcast half %selected to i16
  %restored_high = zext i16 %bits to i64
  %restored_address = shl i64 %restored_high, 32
  %ptr = inttoptr i64 %restored_address to ptr
  %loaded = load i32, ptr %ptr
  ret i32 %loaded
}}'''
    with font(tmp_path, bitcode(source), pointer_model='virtual') as machine:
        assert machine.invoke(109, 1, 0, 2) == 109
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(109, 0, 0, 2)
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(109, 1, 1, 2)
        if op == 'merge':
            assert machine.invoke(109, 1, 1, 1) == 109
        else:
            with pytest.raises(WasmTrap, match='invalid_memory'):
                machine.invoke(109, 1, 1, 1)


@pytest.mark.parametrize('op,expected', [('fma', 0x40e00000), ('fmuladd', 0x40e00000), ('copysign', 0x40000000)])
def test_vp_arithmetic_preserves_enabled_poison_and_ignores_disabled_poison(op, expected, tmp_path):
    name = f'@llvm.vp.{op}.v2f32'
    extra_type = '<2 x float>, ' if op in FUSED else ''
    extra_arg = '<2 x float> <float 1.0, float poison>, ' if op in FUSED else ''
    source = f'''declare <2 x float> {name}(<2 x float>, <2 x float>, {extra_type}<2 x i1>, i32)
define i32 @compute(i1 %lane, i1 %tail, i32 %evl) {{
  %mask = insertelement <2 x i1> <i1 true, i1 poison>, i1 %tail, i32 1
  %value = call <2 x float> {name}(<2 x float> <float 2.0, float 4.0>, <2 x float> <float 3.0, float poison>,
                                  {extra_arg}<2 x i1> %mask, i32 %evl)
  %selected = extractelement <2 x float> %value, i1 %lane
  %bits = bitcast float %selected to i32
  ret i32 %bits
}}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0, 1, 1) == expected
        assert machine.invoke(0, 0, 2) == expected
        for args in ((1, 1, 2), (1, 0, 2), (1, 1, 1)):
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(*args)


@pytest.mark.parametrize('op', FUSED)
@pytest.mark.parametrize('attributes,error', [
    ('strictfp', 'strictfp'),
    ('"denormal-fp-math"="ieee,dynamic"', 'dynamic input denormal mode'),
    ('"denormal-fp-math"="dynamic,ieee"', 'dynamic output denormal mode'),
])
def test_vp_fused_ops_validate_environment(op, attributes, error):
    with pytest.raises(LLVMError, match=error):
        compile_ir(vector_ir(op, 32, 1, attributes=attributes), optimize=True)


def test_vp_floating_fused_selection_bundle(tmp_path):
    name, source, function, inputs, expected = next(demo for demo in DEMOS if demo[1] == EXAMPLE.name)
    bundled = HERE / 'fonts' / f'{name}.ttf'
    with font(tmp_path, EXAMPLE.with_suffix('.bc'), function=function, **demo_options(source)) as machine:
        assert machine.path.read_bytes() == bundled.read_bytes()
        assert machine.manifest == json.loads(bundled.with_suffix('.json').read_text())
        assert machine.invoke(*inputs) == expected
