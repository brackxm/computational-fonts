# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Check ordinary and constrained integer powers in the font runtime."""

import pytest

from test_bits_hints import bitcode
from test_constrained_arithmetic import canonical_nan
from test_floating_integer import FLOATS, float_bits
from test_llvm import LLVMError, Limits, ResourceLimit, WasmTrap, compile_ir, evaluate, font
from test_vectors import native_vector


def powi_ir(width, exponent, *, constrained=False, lanes=0, attributes='', call_attributes='',
            base='%base', rounding='round.tonearest', exceptions='fpexcept.ignore', extension=None):
    element = FLOATS[width][0]
    floating, integer, overload = element, f'i{width}', f'f{width}'
    if lanes:
        floating, integer, overload = f'<{lanes} x {element}>', f'<{lanes} x i{width}>', f'v{lanes}f{width}'
    name = f'llvm.powi.{overload}.i32'
    metadata, controls = '', ''
    if constrained:
        name = f'llvm.experimental.constrained.powi.{overload}'
        metadata = ', metadata, metadata'
        controls = f', metadata !"{rounding}", metadata !"{exceptions}"'
        attributes = f'strictfp {attributes}'
        call_attributes = f'strictfp {call_attributes}'
    parameters = f'{integer} %bits'
    setup = ''
    if extension:
        opcode, source_width = extension
        parameters += f', i{source_width} %power'
        setup = f'  %exponent = {opcode} i{source_width} %power to i32\n'
    elif exponent == '%exponent':
        parameters += ', i32 %exponent'
    return f'''declare {floating} @{name}({floating}, i32{metadata})
define {integer} @compute({parameters}) {attributes} {{
  %base = bitcast {integer} %bits to {floating}
{setup}  %result = call {floating} @{name}({floating} {base}, i32 {exponent}{controls}) {call_attributes}
  %result_bits = bitcast {floating} %result to {integer}
  ret {integer} %result_bits
}}'''


@pytest.mark.parametrize('constrained', [False, True])
@pytest.mark.parametrize('width', [32, 64])
@pytest.mark.parametrize('exponent', [-3, 3])
def test_scalar_powi_matches_native(constrained, width, exponent, tmp_path):
    source = powi_ir(width, exponent, constrained=constrained)
    limits = Limits(max_gates=32000) if width == 64 and exponent < 0 else Limits()
    program = compile_ir(bitcode(source) if width == 64 else source, limits=limits, optimize=True)
    assert program.metadata['optimization_skipped']['reason'] == 'floating-bit-operations'
    assert len(program.metadata['floating_bit_intrinsics']) == 1
    cases = (-2.0, -1.0, -0.0, 0.0, 0.5, 1.0, 2.0, float('-inf'), float('inf'), float('nan'))
    if exponent > 0:
        cases += (-7.0, -1.5, 7.0)
    with native_vector(tmp_path, source) as native:
        for value in cases:
            bits = float_bits(value, width)
            expected = canonical_nan(native(bits), width)
            assert evaluate(program, (bits,)) == ((expected,), set()), value
    if exponent < 0:
        # LLVM permits a native target to take the reciprocal earlier. The
        # font backend divides once after forming the exact integer cube.
        assert evaluate(program, (float_bits(-7.0, width),)) == ((float_bits(-1/343, width),), set())


@pytest.mark.parametrize('constrained', [False, True])
@pytest.mark.parametrize('width,lanes', [(16, 3), (32, 3), (64, 2)])
def test_fixed_vectors_use_a_shared_scalar_exponent(constrained, width, lanes):
    program = compile_ir(bitcode(powi_ir(width, 2, constrained=constrained, lanes=lanes)))
    inputs = tuple(float_bits(value, width) for value in (-3.0, -0.0, 2.0)[:lanes])
    expected = tuple(float_bits(value, width) for value in (9.0, 0.0, 4.0)[:lanes])
    assert evaluate(program, inputs) == (expected, set())


@pytest.mark.parametrize('constrained', [False, True])
@pytest.mark.parametrize('width', [16, 32])
def test_powi_executes_in_harfbuzz(constrained, width, tmp_path):
    source = powi_ir(width, -1, constrained=constrained)
    with font(tmp_path, bitcode(source) if constrained else source) as machine:
        assert machine.invoke(float_bits(-3.0, width)) == float_bits(-1/3, width)
        assert machine.invoke(1 << (width - 1)) == float_bits(float('-inf'), width)
        assert machine.invoke(float_bits(float('-inf'), width)) == 1 << (width - 1)


@pytest.mark.parametrize('constrained', [False, True])
def test_negative_power_takes_the_reciprocal_after_squaring(constrained):
    program = compile_ir(powi_ir(32, -2, constrained=constrained))
    # The square overflows. Taking the reciprocal first would return 2**-128.
    for value in (2.0**64, -2.0**64):
        assert evaluate(program, (float_bits(value, 32),)) == ((0,), set())


@pytest.mark.parametrize('constrained', [False, True])
@pytest.mark.parametrize('value,expected', [('-1.0', 1.0), ('-2.0', 0.0), ('-0.0', float('inf'))])
def test_minimum_signed_exponent(constrained, value, expected):
    program = compile_ir(powi_ir(64, -(1 << 31), constrained=constrained, base=value))
    assert evaluate(program, (0,)) == ((float_bits(expected, 64),), set())


@pytest.mark.parametrize('constrained', [False, True])
@pytest.mark.parametrize('exponent', ['0', 'undef'])
def test_zero_power_does_not_consume_poison_base(constrained, exponent):
    program = compile_ir(powi_ir(32, exponent, constrained=constrained, lanes=2, base='poison'))
    assert evaluate(program, (0, 0)) == ((0x3f800000, 0x3f800000), set())


@pytest.mark.parametrize('constrained', [False, True])
def test_powi_preserves_lane_poison_and_propagates_poison_exponent(constrained, tmp_path):
    source = powi_ir(32, 2, constrained=constrained, lanes=2, base='<float 2.0, float poison>')
    source = source.replace('define <2 x i32> @compute(<2 x i32> %bits)',
                            'define i32 @compute(<2 x i32> %bits, i1 %lane)')
    source = source.replace('ret <2 x i32> %result_bits',
                            '%selected = extractelement <2 x i32> %result_bits, i1 %lane\n  ret i32 %selected')
    with font(tmp_path, source) as machine:
        assert machine.invoke(0, 0, 0) == 0x40800000
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0, 0, 1)
    poisoned_exponent = compile_ir(powi_ir(32, 'poison', constrained=constrained, lanes=2))
    assert evaluate(poisoned_exponent, (0, 0))[1] == {'trap.poison_result'}


@pytest.mark.parametrize('mode,expected', [
    ('ieee', 0x80000001),
    ('ieee,preserve-sign', 0x80000000),
    ('positive-zero,ieee', 0),
])
def test_powi_applies_static_denormal_modes(mode, expected):
    program = compile_ir(powi_ir(32, 1, constrained=True, attributes=f'"denormal-fp-math-f32"="{mode}"'))
    assert evaluate(program, (0x80000001,)) == ((expected,), set())


@pytest.mark.parametrize('exponent,options,message', [
    ('%exponent', {}, 'constant i32 exponent'),
    ('%exponent', {'constrained': True}, 'constant i32 exponent'),
    (2, {'constrained': True, 'rounding': 'round.downward'}, 'requires round.tonearest'),
    (2, {'constrained': True, 'exceptions': 'fpexcept.strict'}, 'requires fpexcept.ignore'),
    (2, {'attributes': 'strictfp'}, 'strictfp powi'),
    (2, {'call_attributes': 'strictfp'}, 'strictfp powi'),
    (2, {'constrained': True, 'attributes': '"denormal-fp-math"="dynamic,ieee"'}, 'dynamic output denormal'),
    (2, {'attributes': '"denormal-fp-math"="ieee,dynamic"'}, 'dynamic input denormal'),
])
def test_powi_rejects_unsupported_profiles(exponent, options, message):
    with pytest.raises(LLVMError, match=message):
        compile_ir(powi_ir(32, exponent, **options), optimize=True)


def test_large_dynamic_base_power_obeys_the_gate_budget():
    with pytest.raises(ResourceLimit, match='max_gates=2000'):
        compile_ir(powi_ir(32, -(1 << 31)), limits=Limits(max_gates=2000))


@pytest.mark.parametrize('width,lanes,source_width', [(16, 2, 2), (32, 0, 2), (32, 2, 2), (64, 0, 2), (64, 2, 1)])
@pytest.mark.parametrize('opcode', ['zext', 'sext'])
@pytest.mark.parametrize('constrained', [False, True])
def test_runtime_exponent_matches_literal_order(width, lanes, source_width, opcode, constrained):
    options = dict(lanes=lanes, constrained=constrained)
    if width == 32 and lanes:
        options['attributes'] = '"denormal-fp-math"="positive-zero,ieee"'
    source = powi_ir(width, '%exponent', extension=(opcode, source_width), **options)
    program = compile_ir(bitcode(source) if constrained else source, optimize=True)
    cases = [float_bits(value, width) for value in (0.0, -0.0, -7.0, 1.5, 2.0, float('inf'), float('nan'))]
    cases += [(1 << (width - 1)) | 1, float_bits(2.0**{16: 8, 32: 64, 64: 512}[width], width)]
    for power in range(1 << source_width):
        exponent = power
        if opcode == 'sext' and power & (1 << (source_width - 1)):
            exponent -= 1 << source_width
        literal = compile_ir(powi_ir(width, exponent, **options))
        for index, value in enumerate(cases):
            inputs = (value, cases[(index + 1) % len(cases)]) if lanes else (value,)
            assert evaluate(program, (*inputs, power)) == evaluate(literal, inputs)


@pytest.mark.parametrize('opcode,expected', [
    ('zext', (1.0, -2.0, 4.0, -8.0)),
    ('sext', (1.0, -2.0, 0.25, -0.5)),
])
@pytest.mark.parametrize('width', [16, 32])
def test_runtime_two_bit_exponent_executes_in_harfbuzz(opcode, expected, width, tmp_path):
    source = powi_ir(width, '%exponent', extension=(opcode, 2), constrained=opcode == 'sext')
    with font(tmp_path, bitcode(source)) as machine:
        for power, result in enumerate(expected):
            assert machine.invoke(float_bits(-2.0, width), power) == float_bits(result, width)


def test_runtime_exponent_poison_and_zero_power_refinement():
    source = powi_ir(32, '%exponent', extension=('sext', 2), base='poison')
    program = compile_ir(source)
    assert evaluate(program, (0, 0)) == ((0x3f800000,), set())
    for power in (1, 2, 3):
        assert evaluate(program, (0, power))[1] == {'trap.poison_result'}
    source = powi_ir(32, '%exponent', extension=('zext', 2)).replace('zext i2 %power', 'zext nneg i2 %power')
    program = compile_ir(source)
    assert evaluate(program, (0x40000000, 0)) == ((0x3f800000,), set())
    assert evaluate(program, (0x40000000, 2))[1] == {'trap.poison_result'}


@pytest.mark.parametrize('source_width', [3, 4])
@pytest.mark.parametrize('opcode', ['zext', 'sext'])
def test_runtime_four_bit_or_smaller_exponents_fit_binary32(source_width, opcode):
    source = powi_ir(32, '%exponent', extension=(opcode, source_width), constrained=opcode == 'sext')
    program = compile_ir(bitcode(source))
    for power in range(1 << source_width):
        exponent = power
        if opcode == 'sext' and power & (1 << (source_width - 1)):
            exponent -= 1 << source_width
        assert evaluate(program, (0xc0000000, power)) == ((float_bits((-2.0)**exponent, 32),), set())


def test_nested_extensions_omit_known_zero_power_bits():
    source = powi_ir(32, '%exponent', extension=('zext', 2))
    program = compile_ir(source)
    nested = source.replace('zext i2 %power to i32', 'zext i16 %narrow to i32').replace(
        '  %exponent =', '  %narrow = zext i2 %power to i16\n  %exponent =')
    widened = compile_ir(nested)
    assert widened.circuit.gate_count == program.circuit.gate_count
    assert evaluate(widened, (0xc0000000, 3)) == ((float_bits(-8.0, 32),), set())


def test_runtime_exponent_obeys_the_existing_gate_budget():
    source = powi_ir(64, '%exponent', extension=('sext', 3))
    with pytest.raises(ResourceLimit, match='max_gates=24000'):
        compile_ir(source)
