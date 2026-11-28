# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Constrained square root, multiply-add, and remainder."""

import pytest

from test_bits_hints import bitcode
from test_floating_integer import FLOATS, float_bits
from test_llvm import LLVMError, Limits, WasmTrap, compile_ir, evaluate, font


ARITIES = {'sqrt': 1, 'fma': 3, 'fmuladd': 3, 'frem': 2}
OVERLOADS = [(op, width) for op in ARITIES for width in (32, 64) if op != 'frem' or width == 32]


def constrained_ir(operation, width, vector=False, *, rounding='tonearest', exceptions='ignore',
                   attributes='', flags=''):
    floating = FLOATS[width][0]
    integer = f'i{width}'
    overload = f'f{width}'
    if vector:
        floating, integer = f'<2 x {floating}>', f'<2 x {integer}>'
        overload = f'v2{overload}'
    name = f'llvm.experimental.constrained.{operation}.{overload}'
    args = range(ARITIES[operation])
    declaration = ', '.join([floating] * len(args) + ['metadata', 'metadata'])
    parameters = ', '.join(f'{integer} %arg{i}' for i in args)
    casts = '\n  '.join(f'%x{i} = bitcast {integer} %arg{i} to {floating}' for i in args)
    operands = ', '.join(f'{floating} %x{i}' for i in args)
    return f'''declare {floating} @{name}({declaration})
define {integer} @compute({parameters}) strictfp {attributes} {{
  {casts}
  %value = call {flags}{floating} @{name}({operands},
      metadata !"round.{rounding}", metadata !"fpexcept.{exceptions}") strictfp
  %bits = bitcast {floating} %value to {integer}
  ret {integer} %bits
}}''', name


def samples(operation, width):
    fraction = 23 if width == 32 else 52
    sign = 1 << (width - 1)
    infinity = float_bits(float('inf'), width)
    nan = infinity | (1 << (fraction - 1))
    one = float_bits(1.0, width)
    two = float_bits(2.0, width)
    if operation == 'sqrt':
        return [((two,), float_bits(2**0.5, width)), ((sign,), sign), ((sign | one,), nan)]
    if operation == 'frem':
        return [((0x80800000, 3), 0x80000002), ((sign, one), sign), ((infinity, one), nan)]
    return [
        ((one + 1, one - 2, sign | one), float_bits(-2.0**(-2 * fraction), width)),
        ((infinity - 1, two, sign | (infinity - 1)), infinity - 1),
        ((0, infinity, one), nan),
    ]


@pytest.mark.parametrize('operation,width', OVERLOADS)
@pytest.mark.parametrize('vector', [False, True])
def test_constrained_math_scalar_and_fixed_vector(operation, width, vector):
    source, name = constrained_ir(operation, width, vector)
    limits = Limits(max_gates=32000) if operation == 'frem' and vector else None
    program = compile_ir(bitcode(source) if vector else source, limits=limits, optimize=True)
    assert program.metadata['floating_bit_intrinsics'] == [name]
    assert program.metadata['optimization_skipped']['reason'] == 'floating-bit-operations'
    cases = samples(operation, width)
    if vector:
        for (left, first), (right, second) in zip(cases, cases[1:] + cases[:1]):
            inputs = tuple(value for pair in zip(left, right) for value in pair)
            assert evaluate(program, inputs) == ((first, second), set())
    else:
        for inputs, expected in cases:
            assert evaluate(program, inputs) == ((expected,), set())


@pytest.mark.parametrize('operation', ['sqrt', 'fma', 'fmuladd'])
def test_constrained_math_harfbuzz(operation, tmp_path):
    source, name = constrained_ir(operation, 32)
    with font(tmp_path, source) as machine:
        assert machine.manifest['floating_bit_intrinsics'] == [name]
        for inputs, expected in samples(operation, 32):
            assert machine.invoke(*inputs) == expected


@pytest.mark.parametrize('rounding', ['tonearest', 'tonearestaway', 'towardzero', 'upward', 'downward', 'dynamic'])
def test_constrained_remainder_has_no_rounding(rounding):
    source, _ = constrained_ir('frem', 32, rounding=rounding)
    assert evaluate(compile_ir(source), (0x80800000, 3)) == ((0x80000002,), set())


@pytest.mark.parametrize('operation,attributes,inputs,expected', [
    ('sqrt', '"denormal-fp-math"="dynamic,preserve-sign"', (0x80000001,), 0x80000000),
    ('fma', '"denormal-fp-math"="positive-zero,ieee"', (0x80800000, 0x3f000000, 0), 0),
    ('fmuladd', '"denormal-fp-math"="ieee,positive-zero"', (1, 0x7e800000, 0), 0),
    ('frem', '"denormal-fp-math"="preserve-sign,ieee"', (0x80800000, 3), 0x80000000),
])
def test_constrained_math_denormal_modes(operation, attributes, inputs, expected):
    source, _ = constrained_ir(operation, 32, attributes=attributes)
    assert evaluate(compile_ir(source), inputs) == ((expected,), set())


def test_constrained_vector_remainder_keeps_poison_in_its_lane(tmp_path):
    source = '''declare <2 x float> @llvm.experimental.constrained.frem.v2f32(<2 x float>, <2 x float>, metadata, metadata)
    define i32 @compute(i1 %lane) strictfp {
        %r = call <2 x float> @llvm.experimental.constrained.frem.v2f32(
            <2 x float> <float -5.0, float 0.0>, <2 x float> <float 2.0, float poison>,
            metadata !"round.dynamic", metadata !"fpexcept.ignore") strictfp
        %value = extractelement <2 x float> %r, i1 %lane
        %bits = bitcast float %value to i32
        ret i32 %bits
    }'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0) == 0xbf800000
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


@pytest.mark.parametrize('operation,options,error', [
    ('sqrt', {'rounding': 'dynamic'}, 'requires a static IEEE rounding mode'),
    ('sqrt', {'attributes': '"denormal-fp-math"="ieee,dynamic"'}, 'dynamic input denormal mode'),
    ('fma', {'rounding': 'dynamic'}, 'requires a static IEEE rounding mode'),
    ('fma', {'flags': 'fast '}, 'fast-math'),
    ('fmuladd', {'exceptions': 'maytrap'}, 'requires fpexcept.ignore'),
    ('fmuladd', {'attributes': '"denormal-fp-math"="dynamic,ieee"'}, 'dynamic output denormal mode'),
    ('frem', {'exceptions': 'strict'}, 'requires fpexcept.ignore'),
    ('frem', {'rounding': 'invalid'}, 'invalid rounding mode argument'),
])
def test_constrained_math_rejects_unsupported_semantics(operation, options, error):
    source, _ = constrained_ir(operation, 32, **options)
    with pytest.raises(LLVMError, match=error):
        compile_ir(source, optimize=True)


def test_constrained_remainder_rejects_dynamic_binary64_divisors():
    source, _ = constrained_ir('frem', 64)
    with pytest.raises(LLVMError, match='binary64 remainder requires literal divisors or two binary32 extensions'):
        compile_ir(source)
