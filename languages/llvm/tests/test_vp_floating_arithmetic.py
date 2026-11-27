# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Predicated floating-point arithmetic through native and font execution."""
from itertools import product
import json

import pytest

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, evaluate, font
from build_examples import DEMOS, demo_options
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_vectors import native_vector


EXAMPLE = HERE / 'examples/vp-floating-add.ll'
BINARY = ('fadd', 'fsub', 'fmul', 'fdiv')
SIGN = ('fneg', 'fabs')


def vp_arithmetic_source(op, width, lanes, *, native=False, attributes=''):
    floats = f'<{lanes} x {"float" if width == 32 else "double"}>'
    ints = f'<{lanes} x i{width}>'
    mask = f'<{lanes} x i1>'
    lengths = f'<{lanes} x i32>'
    indices = ', '.join(f'i32 {lane}' for lane in range(lanes))
    binary = op in BINARY
    inputs = f'{ints} %x' + (f', {ints} %y' if binary else '')
    rhs = f'%b = bitcast {ints} %y to {floats}' if binary else ''
    decl = ''
    if not native:
        name = f'@llvm.vp.{op}.v{lanes}f{width}'
        params = f'{floats}, ' * (2 if binary else 1) + f'{mask}, i32'
        args = f'{floats} %a, ' + (f'{floats} %b, ' if binary else '')
        decl = f'declare {floats} {name}({params})'
        operation = f'call {floats} {name}({args}{mask} %mask, i32 %evl)'
    elif op == 'fabs':
        name = f'@llvm.fabs.v{lanes}f{width}'
        decl = f'declare {floats} {name}({floats})'
        operation = f'call {floats} {name}({floats} %a)'
    else:
        operation = f'{op} {floats} %a' + (', %b' if binary else '')
    return f'''{decl}
define {ints} @compute({inputs}, {mask} %mask, i32 %evl) {attributes} {{
  %a = bitcast {ints} %x to {floats}
  {rhs}
  %value = {operation}
  %bits = bitcast {floats} %value to {ints}
  %evl0 = insertelement {lengths} poison, i32 %evl, i32 0
  %evls = shufflevector {lengths} %evl0, {lengths} poison, {lengths} zeroinitializer
  %within = icmp ult {lengths} <{indices}>, %evls
  %enabled = and {mask} %within, %mask
  %result = select {mask} %enabled, {ints} %bits, {ints} zeroinitializer
  ret {ints} %result
}}'''


@pytest.mark.parametrize('op', BINARY + SIGN)
@pytest.mark.parametrize('width', [32, 64])
def test_vp_arithmetic_matches_native(op, width, tmp_path):
    lanes = 1 if width == 64 and op in ('fmul', 'fdiv') else 2
    source = vp_arithmetic_source(op, width, lanes)
    reference = vp_arithmetic_source(op, width, lanes, native=True)
    inputs = payloads(width)
    sign = 1 << (width - 1)
    infinity = inputs[6]
    preferred_nan = inputs[8]
    with native_vector(tmp_path, reference) as native, font(
        tmp_path, bitcode(source) if width == 64 else source, optimize=width == 64
    ) as machine:
        assert machine.manifest['vp_intrinsics'] == [f'llvm.vp.{op}.v{lanes}f{width}']
        for i, bits in enumerate(inputs):
            a = (bits, inputs[(i + 7) % len(inputs)])[:lanes]
            b = (inputs[(i * 3 + 4) % len(inputs)], inputs[(i + 16) % len(inputs)])[:lanes]
            operands = a + b if op in BINARY else a
            for mask in product(range(2), repeat=lanes):
                for evl in (i % (lanes + 1), lanes):
                    args = operands + mask + (evl,)
                    expected = native(*args)
                    if lanes == 1:
                        expected = (expected,)
                    if op in BINARY:
                        expected = tuple(preferred_nan if (bits & (sign - 1)) > infinity else bits for bits in expected)
                    assert machine.invoke(*args) == (expected[0] if lanes == 1 else expected), args


@pytest.mark.parametrize('attributes,expected', [
    ('', (0x80800000, 0x80400000)),
    ('"denormal-fp-math"="ieee,preserve-sign"', (0x80000000, 0x80400000)),
    ('"denormal-fp-math"="positive-zero,ieee"', (0x80800000, 0)),
    ('"denormal-fp-math"="positive-zero" "denormal-fp-math-f32"="ieee"', (0x80800000, 0x80400000)),
])
def test_vp_multiply_applies_static_denormal_modes(attributes, expected):
    program = compile_ir(vp_arithmetic_source('fmul', 32, 2, attributes=attributes))
    args = (0x80000001, 0x80800000, 0x4b000000, 0x3f000000, 1, 1, 2)
    assert evaluate(program, args) == (expected, set())


@pytest.mark.parametrize('op,expected', [('fdiv', 0xff800000), ('fneg', 0xc0000000), ('fabs', 0x40000000)])
def test_vp_arithmetic_poison_and_control(op, expected, tmp_path):
    binary = op == 'fdiv'
    divisor_type = '<2 x float>, ' if binary else ''
    divisor = '<2 x float> <float -0.0, float 1.0>, ' if binary else ''
    name = f'@llvm.vp.{op}.v2f32'
    source = f'''declare <2 x float> {name}(<2 x float>, {divisor_type}<2 x i1>, i32)
define i32 @compute(i1 %lane, i1 %enable, i1 %poison_mask, i1 %poison_length, i32 %evl) {{
  %tail = select i1 %poison_mask, i1 poison, i1 %enable
  %mask = insertelement <2 x i1> <i1 true, i1 poison>, i1 %tail, i32 1
  %length = select i1 %poison_length, i32 poison, i32 %evl
  %result = call <2 x float> {name}(<2 x float> <float 2.0, float poison>, {divisor}<2 x i1> %mask, i32 %length)
  %value = extractelement <2 x float> %result, i1 %lane
  %bits = bitcast float %value to i32
  ret i32 %bits
}}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0, 1, 1, 0, 1) == expected
        assert machine.invoke(0, 0, 0, 0, 2) == expected
        for args, trap in [
            ((1, 1, 0, 0, 1), 'poison_result'),
            ((1, 0, 0, 0, 2), 'poison_result'),
            ((1, 1, 0, 0, 2), 'poison_result'),
            ((0, 1, 1, 0, 2), 'unsupported_poison_vp_control'),
            ((0, 1, 0, 1, 2), 'unsupported_poison_vp_control'),
            ((0, 1, 0, 0, 3), 'undefined_behavior'),
        ]:
            with pytest.raises(WasmTrap, match=trap):
                machine.invoke(*args)


@pytest.mark.parametrize('old,new,error', [
    ('i32 %evl) {', 'i32 %evl) "denormal-fp-math"="ieee,dynamic" {', 'dynamic input denormal mode'),
    ('i32 %evl) {', 'i32 %evl) "denormal-fp-math"="dynamic,ieee" {', 'dynamic output denormal mode'),
    ('i32 %evl) {', 'i32 %evl) strictfp {', 'strictfp VP fadd'),
    ('i32 %evl)\n  %bits', 'i32 %evl) strictfp\n  %bits', 'strictfp VP fadd'),
    ('%sum = call', '%sum = call nnan', 'fast-math'),
])
def test_vp_arithmetic_rejects_unsupported_environment(old, new, error):
    with pytest.raises(LLVMError, match=error):
        compile_ir(EXAMPLE.read_text().replace(old, new), optimize=True)


def test_vp_floating_add_bundle(tmp_path):
    name, source, function, inputs, expected = next(demo for demo in DEMOS if demo[1] == EXAMPLE.name)
    bundled = HERE / 'fonts' / f'{name}.ttf'
    with font(tmp_path, EXAMPLE.with_suffix('.bc'), function=function, **demo_options(source)) as machine:
        assert machine.path.read_bytes() == bundled.read_bytes()
        assert machine.manifest == json.loads(bundled.with_suffix('.json').read_text())
        assert machine.invoke(*inputs) == expected
