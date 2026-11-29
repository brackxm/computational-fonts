# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Constrained floating-point extrema and power-of-two scaling."""

import pytest

from test_bits_hints import bitcode
from test_floating_bits import ieee_class
from test_floating_integer import FLOATS, float_bits
from test_floating_minmax import NATIVE_OPERATIONS, reference
from test_llvm import LLVMError, WasmTrap, compile_ir, evaluate, font
from test_vectors import native_vector


def constrained_ir(operation, width, lanes=0, *, rounding='tonearest', exceptions='ignore', attributes='',
                   exponent_width=32):
    floating = FLOATS[width][0]
    integer = f'i{width}'
    exponent = f'i{exponent_width}'
    shape = f'v{lanes}' if lanes else ''
    if lanes:
        floating, integer, exponent = (f'<{lanes} x {typ}>' for typ in (floating, integer, exponent))
    name = f'llvm.experimental.constrained.{operation}.{shape}f{width}'
    second = floating
    rounding_type = rounding_operand = ''
    right_argument = integer
    right_cast = f'%right = bitcast {integer} %b to {floating}'
    right = '%right'
    if operation == 'ldexp':
        name += f'.{shape}i{exponent_width}'
        second = right_argument = exponent
        rounding_type = ', metadata'
        rounding_operand = f', metadata !"round.{rounding}"'
        right_cast = ''
        right = '%b'
    return f'''declare {floating} @{name}({floating}, {second}{rounding_type}, metadata)
define {integer} @compute({integer} %a, {right_argument} %b) strictfp {attributes} {{
  %left = bitcast {integer} %a to {floating}
  {right_cast}
  %value = call {floating} @{name}({floating} %left, {second} {right}{rounding_operand},
                                   metadata !"fpexcept.{exceptions}") strictfp
  %bits = bitcast {floating} %value to {integer}
  ret {integer} %bits
}}''', name


@pytest.mark.parametrize('operation', NATIVE_OPERATIONS)
@pytest.mark.parametrize('width', [16, 32, 64])
@pytest.mark.parametrize('lanes', [0, 3])
def test_constrained_minmax(operation, width, lanes, tmp_path):
    source, name = constrained_ir(operation, width, lanes)
    sign = 1 << (width - 1)
    infinity = float_bits(float('inf'), width)
    quiet_nan = float_bits(float('nan'), width)
    signaling_nan = infinity | 0x35
    one, negative_one = float_bits(1.0, width), float_bits(-1.0, width)
    pairs = [
        (one, negative_one), (infinity | sign, negative_one), (0, sign),
        (quiet_nan | 0x72, one), (negative_one, quiet_nan | sign), (quiet_nan, quiet_nan | sign),
        (signaling_nan, one), (negative_one, signaling_nan | sign), (signaling_nan, quiet_nan),
    ]

    def expected(left, right):
        if any(ieee_class(value, width) == 1 for value in (left, right)):
            return quiet_nan
        return reference(operation, left, right, width)

    with font(tmp_path, bitcode(source) if lanes else source, optimize=True) as machine:
        assert machine.manifest['floating_bit_intrinsics'] == [name]
        assert machine.manifest['optimization_skipped']['reason'] == 'floating-bit-operations'
        if lanes:
            for start in range(0, len(pairs), lanes):
                cases = pairs[start:start + lanes]
                inputs = tuple(value for operands in zip(*cases) for value in operands)
                assert machine.invoke(*inputs) == tuple(expected(*pair) for pair in cases)
        else:
            for pair in pairs:
                assert machine.invoke(*pair) == expected(*pair)


@pytest.mark.parametrize('width,fraction,bias', [(32, 23, 127), (64, 52, 1023)])
def test_constrained_ldexp_matches_native(width, fraction, bias, tmp_path):
    source, name = constrained_ir('ldexp', width)
    sign = 1 << (width - 1)
    one = float_bits(1.0, width)
    infinity = float_bits(float('inf'), width)
    signaling_nan = sign | infinity | 0x35
    quiet_nan = signaling_nan | (1 << (fraction - 1))
    cases = [
        (one, -(bias + fraction), 0),
        (one + 1, -(bias + fraction), 1),
        (sign | 1, fraction, sign | (1 << fraction)),
        (one, (1 << 31) - 1, infinity),
        (sign | one, -(1 << 31), sign),
        (sign | infinity, -(1 << 31), sign | infinity),
        (signaling_nan, 0, quiet_nan),
        (quiet_nan, 7, quiet_nan),
    ]
    with native_vector(tmp_path, source, link_flags=('-lm',)) as native, font(tmp_path, source) as machine:
        assert machine.manifest['floating_bit_intrinsics'] == [name]
        for value, exponent, expected in cases:
            arguments = value, exponent & 0xffffffff
            assert machine.invoke(*arguments) == expected
            native_result = native(*arguments)
            if ieee_class(expected, width) == 2:
                assert ieee_class(native_result, width) == 2
            else:
                assert native_result == expected


@pytest.mark.parametrize('width,fraction', [(16, 10), (32, 23), (64, 52)])
def test_constrained_vector_ldexp_uses_independent_exponents(width, fraction, tmp_path):
    source, _ = constrained_ir('ldexp', width, lanes=3)
    value = float_bits(-1.5, width)
    infinity = float_bits(float('inf'), width)
    sign = 1 << (width - 1)
    signaling_nan = infinity | 0x35
    quiet_nan = signaling_nan | (1 << (fraction - 1))
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(value, value, signaling_nan, 2, 0x80000000, 4) == (
            float_bits(-6.0, width), sign, quiet_nan,
        )


def test_constrained_ldexp_with_narrow_lane_exponents_reports_flags():
    source, _ = constrained_ir('ldexp', 16, lanes=3, exceptions='strict', exponent_width=8)
    source = source.replace('define <3 x i16>', 'define {<3 x i16>,i32}')
    source = source.replace('ret <3 x i16> %bits', '''%flags = call i32 @fetestexcept(i32 -1)
      %values = insertvalue {<3 x i16>,i32} poison,<3 x i16> %bits,0
      %out = insertvalue {<3 x i16>,i32} %values,i32 %flags,1
      ret {<3 x i16>,i32} %out''')
    source = 'target triple = "x86_64-unknown-linux-gnu"\ndeclare i32 @fetestexcept(i32)\n' + source
    program = compile_ir(bitcode(source), optimize=True)
    assert evaluate(program, (0x3c00, 0xbc00, 0x3c00, 127, 128, 255)) == ((0x7c00, 0x8000, 0x3800, 56), set())


@pytest.mark.parametrize('operation,mode,value,other,expected', [
    ('minimum', 'ieee,preserve-sign', 0x80000001, 0x3f800000, 0x80000000),
    ('minimum', 'positive-zero,ieee', 0x80000001, 0x3f800000, 0),
    ('ldexp', 'ieee,preserve-sign', 0x80000001, 23, 0x80000000),
    ('ldexp', 'positive-zero,ieee', 0x80800000, 0xffffffff, 0),
])
def test_constrained_operations_apply_f32_denormal_override(operation, mode, value, other, expected):
    attributes = f'"denormal-fp-math"="ieee" "denormal-fp-math-f32"="{mode}"'
    source, _ = constrained_ir(operation, 32, attributes=attributes)
    assert evaluate(compile_ir(source), (value, other)) == ((expected,), set())


@pytest.mark.parametrize('operation,mode,value,other,expected', [
    ('minimum', 'ieee,preserve-sign', 0x8001, 0x3c00, 0x8000),
    ('minimum', 'positive-zero,ieee', 0x8001, 0x3c00, 0),
    ('ldexp', 'ieee,preserve-sign', 0x8001, 10, 0x8000),
    ('ldexp', 'positive-zero,ieee', 0x8400, 0xffffffff, 0),
])
def test_constrained_half_extrema_and_scaling_use_generic_denormal_modes(operation, mode, value, other, expected):
    attributes = f'"denormal-fp-math"="{mode}" "denormal-fp-math-f32"="dynamic"'
    source, _ = constrained_ir(operation, 16, attributes=attributes)
    assert evaluate(compile_ir(source), (value, other)) == ((expected,), set())


@pytest.mark.parametrize('operation', ['maxnum', 'ldexp'])
def test_constrained_poison_remains_local_to_one_lane(operation, tmp_path):
    second_type = '<2 x i32>' if operation == 'ldexp' else '<2 x float>'
    second_value = '<i32 0, i32 poison>' if operation == 'ldexp' else '<float 1.0, float poison>'
    exponent_suffix = '.v2i32' if operation == 'ldexp' else ''
    rounding_type = ', metadata' if operation == 'ldexp' else ''
    rounding_operand = ', metadata !"round.tonearest"' if operation == 'ldexp' else ''
    name = f'llvm.experimental.constrained.{operation}.v2f32{exponent_suffix}'
    source = f'''declare <2 x float> @{name}(<2 x float>, {second_type}{rounding_type}, metadata)
define i32 @compute(i1 %lane) strictfp {{
  %result = call <2 x float> @{name}(<2 x float> <float 2.0, float 2.0>, {second_type} {second_value}
    {rounding_operand}, metadata !"fpexcept.ignore") strictfp
  %value = extractelement <2 x float> %result, i1 %lane
  %bits = bitcast float %value to i32
  ret i32 %bits
}}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == float_bits(2.0, 32)
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


@pytest.mark.parametrize('operation,options,message', [
    ('ldexp', {'exceptions': 'strict', 'attributes': '"denormal-fp-math"="preserve-sign,ieee"'},
     'requires IEEE output denormals'),
    ('minnum', {'exceptions': 'maytrap', 'attributes': '"denormal-fp-math"="positive-zero,ieee"'},
     'requires IEEE output denormals'),
    ('minimum', {'attributes': '"denormal-fp-math"="ieee,dynamic"'}, 'dynamic input denormal mode'),
    ('ldexp', {'attributes': '"denormal-fp-math"="dynamic,ieee"'}, 'dynamic output denormal mode'),
    ('minimumnum', {}, 'unsupported (intrinsic|operand)'),
    ('maximumnum', {}, 'unsupported (intrinsic|operand)'),
])
def test_constrained_extrema_scaling_reject_unsupported_calls(operation, options, message):
    source, _ = constrained_ir(operation, 32, **options)
    with pytest.raises(LLVMError, match=message):
        compile_ir(source, optimize=True)
