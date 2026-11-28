# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Explicit nearest-even arithmetic with exceptions ignored."""

import pytest

from test_llvm import LLVMError, WasmTrap, compile_ir, evaluate, font
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_integer import FLOATS, float_bits
from test_vectors import native_vector


OPERATIONS = ('fadd', 'fsub', 'fmul', 'fdiv')


def constrained_ir(operation, width, lanes=None, *, attributes='strictfp', flags='',
                   rounding='round.tonearest', exceptions='fpexcept.ignore'):
    fp = FLOATS[width][0]
    floating = fp if lanes is None else f'<{lanes} x {fp}>'
    integer = f'i{width}' if lanes is None else f'<{lanes} x i{width}>'
    suffix = f'f{width}' if lanes is None else f'v{lanes}f{width}'
    name = f'@llvm.experimental.constrained.{operation}.{suffix}'
    return f'''declare {floating} {name}({floating}, {floating}, metadata, metadata)
define {integer} @compute({integer} %left, {integer} %right) {attributes} {{
  %a = bitcast {integer} %left to {floating}
  %b = bitcast {integer} %right to {floating}
  %r = call {flags}{floating} {name}({floating} %a, {floating} %b,
                                    metadata !"{rounding}", metadata !"{exceptions}") strictfp
  %bits = bitcast {floating} %r to {integer}
  ret {integer} %bits
}}'''


def canonical_nan(value, width):
    infinity = float_bits(float('inf'), width)
    magnitude = value & ((1 << (width - 1)) - 1)
    return float_bits(float('nan'), width) if magnitude > infinity else value


@pytest.mark.parametrize('operation', OPERATIONS)
@pytest.mark.parametrize('width', [32, 64])
def test_constrained_arithmetic_matches_native(operation, width, tmp_path):
    source = constrained_ir(operation, width)
    values = payloads(width)
    pairs = list(zip(values, reversed(values)))
    one, two = (float_bits(x, width) for x in (1.0, 2.0))
    sign = 1 << (width - 1)
    midpoint = float_bits(2.0**(-24 if width == 32 else -53), width)
    pairs += [(one, two), (one, midpoint), (one + 1, midpoint), (sign | 1, two),
              (sign, sign), (one, 0), (0, 0)]
    with native_vector(tmp_path, source) as native, font(
        tmp_path, bitcode(source) if width == 64 else source, optimize=width == 64
    ) as machine:
        assert machine.manifest['floating_bit_intrinsics'] == [f'llvm.experimental.constrained.{operation}.f{width}']
        for a, b in pairs:
            assert machine.invoke(a, b) == canonical_nan(native(a, b), width), (hex(a), hex(b))


@pytest.mark.parametrize('operation', OPERATIONS)
@pytest.mark.parametrize('width', [32, 64])
def test_constrained_vector_arithmetic_matches_native(operation, width, tmp_path):
    source = constrained_ir(operation, width, 2)
    program = compile_ir(bitcode(source), optimize=True)
    with native_vector(tmp_path, source) as native:
        values = payloads(width)
        for i, a in enumerate(values):
            args = a, values[(i + 1) % len(values)], values[-i - 1], values[(i + 3) % len(values)]
            expected = tuple(canonical_nan(value, width) for value in native(*args))
            assert evaluate(program, args) == (expected, set())


@pytest.mark.parametrize('attributes,inputs,expected', [
    ('strictfp', (0x80000001, 0x80000001), 0x80000002),
    ('strictfp "denormal-fp-math"="ieee,preserve-sign"', (0x80000001, 0x80000001), 0x80000000),
    ('strictfp "denormal-fp-math"="positive-zero,ieee"', (0x80800000, 0x007fffff), 0),
    ('strictfp "denormal-fp-math"="dynamic" "denormal-fp-math-f32"="ieee"',
     (0x80000001, 0x80000001), 0x80000002),
])
def test_constrained_arithmetic_uses_static_denormal_modes(attributes, inputs, expected):
    program = compile_ir(constrained_ir('fadd', 32, attributes=attributes))
    assert evaluate(program, inputs) == ((expected,), set())


@pytest.mark.parametrize('operation,width,other', [
    ('fadd', 32, '0.0'), ('fadd', 16, '0.0'), ('frem', 16, '2.0'),
])
def test_constrained_arithmetic_propagates_poison_in_each_lane(operation, width, other, tmp_path):
    floating = FLOATS[width][0]
    name = f'@llvm.experimental.constrained.{operation}.v2f{width}'
    source = f'''declare <2 x {floating}> {name}(<2 x {floating}>, <2 x {floating}>, metadata, metadata)
define i{width} @compute(i1 %lane) strictfp {{
  %r = call <2 x {floating}> {name}(<2 x {floating}> <{floating} 1.0, {floating} poison>,
                                  <2 x {floating}> <{floating} {other}, {floating} {other}>,
                                  metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %value = extractelement <2 x {floating}> %r, i1 %lane
  %bits = bitcast {floating} %value to i{width}
  ret i{width} %bits
}}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == float_bits(1.0, width)
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


@pytest.mark.parametrize('width', [16, 32])
@pytest.mark.parametrize('operation,options,error', [
    ('fadd', {'rounding': 'round.dynamic'}, 'requires a static IEEE rounding mode'),
    ('fdiv', {'rounding': 'round.dynamic'}, 'requires a static IEEE rounding mode'),
    ('fadd', {'exceptions': 'fpexcept.maytrap'}, 'requires fpexcept.ignore'),
    ('fadd', {'exceptions': 'fpexcept.strict'}, 'requires fpexcept.ignore'),
    ('frem', {'exceptions': 'fpexcept.strict'}, 'requires fpexcept.ignore'),
    ('fadd', {'attributes': 'strictfp "denormal-fp-math"="ieee,dynamic"'}, 'dynamic input denormal mode'),
    ('fadd', {'attributes': 'strictfp "denormal-fp-math"="dynamic,ieee"'}, 'dynamic output denormal mode'),
    ('fadd', {'flags': 'fast '}, 'fast-math'),
])
def test_constrained_arithmetic_rejects_unsupported_semantics(operation, width, options, error):
    with pytest.raises(LLVMError, match=error):
        compile_ir(constrained_ir(operation, width, **options), optimize=True)
