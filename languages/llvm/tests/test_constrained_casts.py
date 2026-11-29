# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Constrained floating-point conversions through integer registers."""

import math
import random

import pytest

from test_bits_hints import bitcode
from test_directed_fptrunc import MODES, cases, reference
from test_floating_bits import payloads
from test_floating_integer import FLOATS, float_bits
from test_floating_minmax import number
from test_llvm import LLVMError, Limits, WasmTrap, compile_ir, evaluate, font
from test_masked_memory import encode
from test_vectors import native_vector


def cast_ir(op, ints=32, floats=32, *, lanes=0, rounding='tonearest', exceptions='ignore',
            attributes='', constrained=True):
    integer, floating = f'i{ints}', FLOATS[floats][0]
    if op == 'fptrunc':
        source, target, inputs, outputs = 'double', 'float', 'i64', 'i32'
    elif op in ('sitofp', 'uitofp'):
        source, target, inputs, outputs = integer, floating, integer, f'i{floats}'
    else:
        source, target, inputs, outputs = floating, integer, f'i{floats}', integer
    mangled = {'double': 'f64', 'float': 'f32', 'half': 'f16'}
    shape = f'v{lanes}' if lanes else ''
    name = 'llvm.experimental.constrained.{}.{}{}.{}{}'.format(
        op, shape, mangled.get(target, target), shape, mangled.get(source, source))
    if lanes:
        source, target, inputs, outputs = (
            f'<{lanes} x {typ}>' for typ in (source, target, inputs, outputs)
        )
    metadata = [f'fpexcept.{exceptions}']
    if op in ('fptrunc', 'sitofp', 'uitofp'):
        metadata.insert(0, f'round.{rounding}')
    if constrained:
        types = ', '.join(['metadata'] * len(metadata))
        values = ', '.join(f'metadata !"{value}"' for value in metadata)
        declaration = f'declare {target} @{name}({source}, {types})'
        operation = f'call {target} @{name}({source} %value, {values}) strictfp'
        attributes += ' strictfp'
    else:
        declaration = ''
        operation = f'{op} {source} %value to {target}'
    return f'''{declaration}
    define {outputs} @compute({inputs} %bits) {attributes} {{
        %value = bitcast {inputs} %bits to {source}
        %converted = {operation}
        %r = bitcast {target} %converted to {outputs}
        ret {outputs} %r
    }}'''


@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('lanes', [0, 3])
def test_constrained_narrowing_uses_static_rounding(mode, lanes, tmp_path):
    source = cast_ir('fptrunc', rounding=mode, lanes=lanes)
    inputs = cases()
    with font(tmp_path, bitcode(source) if lanes else source, optimize=True) as machine:
        shape = f'v{lanes}' if lanes else ''
        assert machine.manifest['floating_bit_intrinsics'] == [
            f'llvm.experimental.constrained.fptrunc.{shape}f32.{shape}f64'
        ]
        assert machine.manifest['optimization_skipped']['reason'] == 'floating-bit-operations'
        if lanes:
            for i in range(0, len(inputs), lanes):
                values = tuple(inputs[(i + lane) % len(inputs)] for lane in range(lanes))
                assert machine.invoke(*values) == tuple(reference(value, mode) for value in values)
        else:
            for value in inputs:
                assert machine.invoke(value) == reference(value, mode)


@pytest.mark.parametrize('op', ['sitofp', 'uitofp'])
@pytest.mark.parametrize('ints,floats,lanes', [(1, 64, 0), (17, 16, 3), (27, 32, 3), (128, 32, 0), (128, 64, 0)])
def test_constrained_integer_to_float_against_native(op, ints, floats, lanes, tmp_path):
    source = cast_ir(op, ints, floats, lanes=lanes)
    ordinary = cast_ir(op, ints, floats, lanes=lanes, constrained=False)
    sign = 1 << (ints - 1)
    values = [0, 1, sign, sign - 1, 2 * sign - 1]
    if ints > 24:
        values.extend((2**24, 2**24 + 1, 2**24 + 2, 2**24 + 3))
    if ints > 53:
        values.extend((2**53, 2**53 + 1, 2**53 + 2, 2**53 + 3))
    with native_vector(tmp_path, ordinary) as native, font(tmp_path, bitcode(source), optimize=True) as machine:
        for start in range(0, len(values), lanes or 1):
            group = [values[(start + lane) % len(values)] for lane in range(lanes or 1)]
            args = encode(group, ints)
            assert machine.invoke(*args) == native(*args)


FLOAT_PRECISIONS = {16: 11, 32: 24, 64: 53}


def integer_to_float_reference(value, width, mode):
    precision = FLOAT_PRECISIONS[width]
    magnitude = abs(value)
    step = 1 << max(0, magnitude.bit_length() - precision)
    retained, discarded = divmod(magnitude, step)
    if mode in ('tonearest', 'tonearestaway'):
        midpoint = 2 * discarded - step
        increment = midpoint > 0 or (midpoint == 0 and (mode == 'tonearestaway' or retained % 2))
    else:
        increment = bool(discarded) and mode == ('downward' if value < 0 else 'upward')
    # Round in the integer domain first, so the host's final packing receives
    # an exactly representable value or a power of two beyond the float range.
    rounded = (retained + increment) * step
    if width == 16 and rounded > 65504:
        rounds_outward = mode in ('tonearest', 'tonearestaway',
                                  'downward' if value < 0 else 'upward')
        rounded = math.inf if rounds_outward else 65504
    return float_bits(float(-rounded if value < 0 else rounded), width)


@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('op', ['sitofp', 'uitofp'])
@pytest.mark.parametrize('floats', [16, 32, 64])
@pytest.mark.parametrize('ints,lanes', [(1, 0), (27, 3), (65, 3), (128, 0), (128, 2)])
def test_constrained_integer_to_float_rounding_modes(mode, op, ints, floats, lanes):
    source = cast_ir(op, ints, floats, lanes=lanes, rounding=mode)
    program = compile_ir(bitcode(source) if lanes else source, optimize=True)
    signed = op == 'sitofp'
    limit = 1 << (ints - signed)
    minimum = -limit if signed else 0
    mask = (1 << ints) - 1
    precision = FLOAT_PRECISIONS[floats]
    values = {minimum, minimum + 1, 0, 1, limit - 1}
    for exponent in {precision, precision + 1, ints - 1, ints - 2}:
        if exponent < precision:
            continue
        step = 1 << (exponent - precision + 1)
        for midpoint in (2**exponent + step // 2, 2**exponent + 3 * step // 2,
                         2**(exponent + 1) - step // 2):
            for adjacent in range(midpoint - 1, midpoint + 2):
                values.update((adjacent, -adjacent))
    if floats == 16:
        for boundary in (65504, 65520, 65536):
            for adjacent in range(boundary - 1, boundary + 2):
                values.update((adjacent, -adjacent))
    rng = random.Random(741)
    values.update(rng.randrange(minimum, limit) for _ in range(20))
    values = sorted(value for value in values if minimum <= value < limit)
    group_size = lanes or 1
    for start in range(0, len(values), group_size):
        group = [values[(start + lane) % len(values)] for lane in range(group_size)]
        args = encode([value & mask for value in group], ints)
        expected = tuple(integer_to_float_reference(value, floats, mode) for value in group)
        actual, traps = evaluate(program, args)
        assert (actual, traps) == (expected, set()), (op, ints, floats, mode, group)


@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('op', ['sitofp', 'uitofp'])
def test_constrained_wide_vector_integer_to_half_under_default_gate_limit(mode, op):
    lanes = 16
    program = compile_ir(bitcode(cast_ir(op, 128, 16, lanes=lanes, rounding=mode)))
    values = [0, 1, 2049, 32768, 65504, 65505, 65519, 65520, 65521,
              65535, 65536, 65537, 2**64, 2**64 + 1, 2**96 + 65504]
    if op == 'sitofp':
        values.extend(-value for value in values[1:])
        values.extend((-(2**127), 2**127 - 1))
    else:
        values.extend((2**127, 2**128 - 1))
    for start in range(0, len(values), lanes):
        group = [values[(start + lane) % len(values)] for lane in range(lanes)]
        args = encode([value % (2**128) for value in group], 128)
        expected = tuple(integer_to_float_reference(value, 16, mode) for value in group)
        assert evaluate(program, args) == (expected, set())


@pytest.mark.parametrize('op,ints', [('sitofp', 12), ('uitofp', 11)])
@pytest.mark.parametrize('lanes,rounding,exceptions', [
    (0, 'dynamic', 'ignore'), (0, 'downward', 'strict'),
    (3, 'dynamic', 'strict'), (3, 'dynamic', 'maytrap'),
])
def test_constrained_integer_to_half_accepts_exact_input_ranges(op, ints, lanes, rounding, exceptions):
    source = cast_ir(op, ints, 16, lanes=lanes, rounding=rounding, exceptions=exceptions)
    program = compile_ir(bitcode(source) if lanes else source, optimize=True)
    assert 'floating_exception_status' not in program.metadata
    minimum = -(1 << (ints - 1)) if op == 'sitofp' else 0
    maximum = (1 << (ints - int(op == 'sitofp'))) - 1
    values = (minimum, minimum + 1, 0, 1, maximum - 1, maximum)
    group_size = lanes or 1
    for start in range(0, len(values), group_size):
        group = values[start:start + group_size]
        expected = tuple(float_bits(value, 16) for value in group)
        assert evaluate(program, [value % (1 << ints) for value in group]) == (expected, set())
    potentially_inexact = cast_ir(op, ints + 1, 16, lanes=lanes, rounding='dynamic', exceptions='strict')
    assert 'floating_exception_status' in compile_ir(potentially_inexact).metadata


@pytest.mark.parametrize('nested', [False, True])
@pytest.mark.parametrize('op,extension,ints,values', [
    ('sitofp', 'sext', 12, [-2048, -1, 2047]),
    ('sitofp', 'zext', 11, [0, 1024, 2047]),
    ('uitofp', 'zext', 11, [0, 1024, 2047]),
    ('uitofp', 'sext', 12, None),
])
def test_constrained_integer_to_half_checks_extended_input_ranges(op, extension, ints, values, nested):
    source = cast_ir(op, 32, 16, lanes=3, rounding='dynamic', exceptions='strict')
    source = source.replace('(<3 x i32> %bits)', f'(<3 x i{ints}> %bits)')
    if nested:
        outer = 'sext' if op == 'sitofp' else 'zext'
        extended = (f'{extension} <3 x i{ints}> %bits to <3 x i16>\n'
                    f'        %value = {outer} <3 x i16> %narrow')
        source = source.replace('%value = bitcast <3 x i32> %bits', '%narrow = ' + extended)
    else:
        source = source.replace('bitcast <3 x i32> %bits', f'{extension} <3 x i{ints}> %bits')
    program = compile_ir(bitcode(source), optimize=True)
    assert ('floating_exception_status' in program.metadata) == (values is None)
    if values is not None:
        expected = tuple(float_bits(value, 16) for value in values)
        assert evaluate(program, [value % (1 << ints) for value in values]) == (expected, set())


@pytest.mark.parametrize('op,mask,inexact', [
    ('sitofp', -16, -8),
    ('uitofp', -32, -16),
])
def test_constrained_integer_to_half_checks_signed_or_unsigned_alignment(op, mask, inexact):
    source = cast_ir(op, 16, 16, rounding='dynamic', exceptions='strict')
    source = source.replace('bitcast i16 %bits to i16', f'and i16 {mask}, %bits')
    program = compile_ir(source, optimize=True)
    assert 'floating_exception_status' not in program.metadata
    for bits in (0, 31, 2051, 32767, 32768, 65535):
        masked = mask & bits
        value = masked - 65536 if op == 'sitofp' and masked >= 32768 else masked
        assert evaluate(program, [bits]) == ((float_bits(value, 16),), set())
    potentially_inexact = source.replace(f'and i16 {mask}', f'and i16 {inexact}')
    assert 'floating_exception_status' in compile_ir(potentially_inexact).metadata


@pytest.mark.parametrize('op,shift,amount', [
    ('sitofp', 'shl', 4), ('uitofp', 'shl', 5),
    ('sitofp', 'ashr', 4), ('sitofp', 'lshr', 5), ('uitofp', 'lshr', 5),
])
def test_constrained_integer_to_half_proves_shifted_inputs(op, shift, amount):
    source = cast_ir(op, 16, 16, rounding='dynamic', exceptions='strict')
    source = source.replace('bitcast i16 %bits to i16', f'{shift} i16 %bits, {amount}')
    program = compile_ir(source)
    assert 'floating_exception_status' not in program.metadata
    for bits in (0, 31, 2049, 32767, 32768, 65535):
        value = bits - 65536 if shift == 'ashr' and bits >= 32768 else bits
        shifted = ((value << amount) if shift == 'shl' else (value >> amount)) & 65535
        if op == 'sitofp' and shifted >= 32768:
            shifted -= 65536
        assert evaluate(program, [bits]) == ((float_bits(shifted, 16),), set())
    inexact = source.replace(f'%bits, {amount}', f'%bits, {amount - 1}')
    assert 'floating_exception_status' in compile_ir(inexact).metadata
    if shift == 'ashr':
        unsigned = source.replace('constrained.sitofp', 'constrained.uitofp')
        assert 'floating_exception_status' in compile_ir(unsigned).metadata


def test_constrained_integer_to_half_follows_each_vector_shift():
    source = cast_ir('sitofp', 16, 16, lanes=3, rounding='dynamic', exceptions='maytrap')
    source = source.replace('%value = bitcast <3 x i16> %bits to <3 x i16>', '''
        %shifted = shl <3 x i16> %bits, <i16 4, i16 5, i16 16>
        %value = freeze <3 x i16> %shifted''')
    program = compile_ir(bitcode(source))
    assert 'floating_exception_status' not in program.metadata
    expected = (float_bits(-32768, 16), float_bits(-32, 16), 0)
    assert evaluate(program, [2048, 2047, 65535]) == (expected, set())


@pytest.mark.parametrize('op,extension', [('sitofp', 'sext'), ('uitofp', 'zext')])
def test_constrained_integer_to_half_composes_extension_and_shift(op, extension):
    source = cast_ir(op, 128, 16, rounding='dynamic', exceptions='strict')
    source = source.replace('i128 %bits)', 'i8 %bits)')
    source = source.replace('%value = bitcast i128 %bits to i128', f'''
        %extended = {extension} i8 %bits to i128
        %value = shl i128 %extended, 8''')
    program = compile_ir(bitcode(source))
    assert 'floating_exception_status' not in program.metadata
    for bits in (0, 17, 127, 128, 255):
        value = bits - 256 if op == 'sitofp' and bits >= 128 else bits
        assert evaluate(program, [bits]) == ((float_bits(value * 256, 16),), set())
    overflowing = source.replace('%extended, 8', '%extended, 9')
    assert 'floating_exception_status' in compile_ir(overflowing).metadata


def test_constrained_integer_to_half_checks_shifted_range_at_overflow_boundary():
    source = cast_ir('uitofp', 32, 16, rounding='dynamic', exceptions='strict')
    source = source.replace('i32 %bits)', 'i16 range(i16 2047, 2048) %bits)')
    source = source.replace('%value = bitcast i32 %bits to i32', '''
        %extended = zext i16 %bits to i32
        %value = shl i32 %extended, 5''')
    program = compile_ir(source)
    assert 'floating_exception_status' not in program.metadata
    assert evaluate(program, [2047]) == ((0x7bff,), set())
    assert evaluate(program, [2048])[1] == {'trap.poison_result'}
    overflowing = source.replace('i16 2047, 2048', 'i16 2048, 2049')
    assert 'floating_exception_status' in compile_ir(overflowing).metadata


def test_constrained_integer_to_half_proves_shift_after_truncation():
    source = cast_ir('sitofp', 16, 16, rounding='dynamic', exceptions='strict')
    source = source.replace('i16 %bits)', 'i32 %bits)')
    source = source.replace('%value = bitcast i16 %bits to i16', '''
        %shifted = shl i32 %bits, 4
        %value = trunc i32 %shifted to i16''')
    program = compile_ir(source)
    assert 'floating_exception_status' not in program.metadata
    assert evaluate(program, [0x80000800]) == ((float_bits(-32768, 16),), set())


def test_constrained_integer_to_half_shift_retains_inexact_and_overflow_flags():
    source = '''target triple = "x86_64-unknown-linux-gnu"
    declare half @llvm.experimental.constrained.uitofp.f16.i16(i16, metadata, metadata)
    declare i32 @fetestexcept(i32)
    define {i16,i32} @compute(i16 %bits) strictfp {
        %shifted = shl i16 %bits, 4
        %converted = call half @llvm.experimental.constrained.uitofp.f16.i16(
            i16 %shifted, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
        %value = bitcast half %converted to i16
        %flags = call i32 @fetestexcept(i32 -1)
        %first = insertvalue {i16,i32} poison, i16 %value, 0
        %result = insertvalue {i16,i32} %first, i32 %flags, 1
        ret {i16,i32} %result
    }'''
    program = compile_ir(source)
    for bits, value, flags in ((2048, 32768, 0), (2049, 32768, 32), (4095, math.inf, 40)):
        assert evaluate(program, [bits]) == ((float_bits(value, 16), flags), set())


def test_constrained_integer_to_half_bounds_each_masked_lane():
    source = cast_ir('sitofp', 32, 16, lanes=3, rounding='dynamic', exceptions='strict')
    source = source.replace('bitcast <3 x i32> %bits to <3 x i32>',
                            'and <3 x i32> %bits, <i32 2047, i32 65504, i32 0>')
    program = compile_ir(bitcode(source), optimize=True)
    assert 'floating_exception_status' not in program.metadata
    assert evaluate(program, [0xffffffff] * 3) == ((0x67ff, 0x7bff, 0), set())
    for inexact in (65520, 65536):
        potentially_inexact = source.replace('i32 65504', f'i32 {inexact}')
        assert 'floating_exception_status' in compile_ir(potentially_inexact).metadata


def test_constrained_unsigned_to_half_composes_bitwise_masks():
    source = cast_ir('uitofp', 32, 16, rounding='dynamic', exceptions='strict')
    source = source.replace('%value = bitcast i32 %bits to i32', """
        %masked = and i32 %bits, 32736
        %set = or i32 32768, %masked
        %value = xor i32 %set, 32""")
    program = compile_ir(source)
    assert 'floating_exception_status' not in program.metadata
    for bits in (0, 31, 32, 32704, 32736, 0xffffffff):
        value = ((bits & 32736) | 32768) ^ 32
        assert evaluate(program, [bits]) == ((float_bits(value, 16),), set())

    inexact = source.replace('xor i32 %set, 32', 'xor i32 %set, 33')
    overflow = source.replace('or i32 32768', 'or i32 65536')
    for changed in (inexact, overflow):
        assert 'floating_exception_status' in compile_ir(changed).metadata


def test_constrained_signed_to_half_tracks_bitwise_masks_per_lane():
    source = cast_ir('sitofp', 32, 16, lanes=3, rounding='dynamic', exceptions='maytrap')
    source = source.replace('%value = bitcast <3 x i32> %bits to <3 x i32>', """
        %masked = and <3 x i32> %bits, <i32 32736, i32 32704, i32 poison>
        %set = or <3 x i32> <i32 32768, i32 -65504, i32 0>, %masked
        %value = xor <3 x i32> %set, <i32 32, i32 64, i32 0>""")
    source = source.replace('ret <3 x i16> %r', """
        %result = freeze <3 x i16> %r
        ret <3 x i16> %result""")
    program = compile_ir(bitcode(source), optimize=True)
    assert 'floating_exception_status' not in program.metadata
    for bits, negative_bits in ((32704, 64), (32, 0), (0, 32704), (32736, 0xffffffff)):
        positive = ((bits & 32736) | 32768) ^ 32
        negative = ((negative_bits & 32704) | -65504) ^ 64
        expected = float_bits(positive, 16), float_bits(negative, 16), 0
        assert evaluate(program, [bits, negative_bits, 17]) == (expected, set())

    inexact = source.replace('<i32 32, i32 64, i32 0>', '<i32 32, i32 65, i32 0>')
    poison_is_live = source.replace('i32 32704, i32 poison', 'i32 32704, i32 65520')
    for changed in (inexact, poison_is_live):
        assert 'floating_exception_status' in compile_ir(bitcode(changed), optimize=True).metadata


def test_constrained_integer_to_half_recognizes_exact_finite_constants():
    source = cast_ir('sitofp', 32, 16, lanes=3, rounding='dynamic', exceptions='strict')
    source = source.replace('<3 x i32> %value, metadata', '<3 x i32> <i32 -65504, i32 32768, i32 2048>, metadata')
    program = compile_ir(source, optimize=True)
    assert 'floating_exception_status' not in program.metadata
    assert evaluate(program, [0] * 3) == ((0xfbff, 0x7800, 0x6800), set())
    for inexact in (2049, 65536):
        changed = source.replace('i32 2048', f'i32 {inexact}')
        assert 'floating_exception_status' in compile_ir(changed, optimize=True).metadata


@pytest.mark.parametrize('site', ['parameter', 'operand', 'call_result', 'function_result'])
@pytest.mark.parametrize('op,bounds,values,outside', [
    ('sitofp', (-2048, 2049), (-2048, -1, 0, 2048), 2049),
    ('uitofp', (0, 2049), (0, 1, 2047, 2048), 2049),
    ('uitofp', (65504, 65505), (65504,), 65505),
])
def test_constrained_integer_to_half_proves_exact_range_attributes(site, op, bounds, values, outside):
    source = cast_ir(op, 32, 16, rounding='dynamic', exceptions='strict')
    contract = f'range(i32 {bounds[0]}, {bounds[1]})'
    if site == 'parameter':
        source = source.replace('compute(i32 %bits)', f'compute(i32 {contract} %bits)').replace(
            'i32 %value, metadata', 'i32 %bits, metadata')
    elif site == 'operand':
        source = source.replace('i32 %value, metadata', f'i32 {contract} %value, metadata')
    else:
        return_type = f'{contract} i32' if site == 'function_result' else 'i32'
        call_type = f'{contract} i32' if site == 'call_result' else 'i32'
        source = f'define {return_type} @identity(i32 %x) {{ ret i32 %x }}\n' + source.replace(
            'bitcast i32 %bits to i32', f'call {call_type} @identity(i32 %bits)')

    program = compile_ir(bitcode(source), function='compute', optimize=True)
    assert 'floating_exception_status' not in program.metadata
    for value in values:
        assert evaluate(program, [value & 0xffffffff]) == ((float_bits(value, 16),), set())
    assert evaluate(program, [outside])[1] == {'trap.poison_result'}

    inexact = source.replace(contract, f'range(i32 {bounds[0]}, {bounds[1] + 1})')
    assert 'floating_exception_status' in compile_ir(inexact, function='compute', optimize=True).metadata
    if op == 'sitofp':
        unsigned = source.replace('.sitofp.', '.uitofp.')
        assert 'floating_exception_status' in compile_ir(unsigned, function='compute', optimize=True).metadata


@pytest.mark.parametrize('op,clamps,bounds,inputs,results', [
    ('uitofp', ('umin',), (2048,), (0, 2047, 2049, 0xffffffff), (0, 2047, 2048, 2048)),
    ('sitofp', ('smax', 'smin'), (-2048, 2048), (-2049, -2047, 1, 2049), (-2048, -2047, 1, 2048)),
    ('uitofp', ('umax', 'umin'), (65504, 65504), (0, 65505), (65504, 65504)),
])
def test_constrained_integer_to_half_proves_clamped_range(op, clamps, bounds, inputs, results):
    source = cast_ir(op, 32, 16, rounding='dynamic', exceptions='strict')
    declarations = '\n'.join(f'declare i32 @llvm.{clamp}.i32(i32, i32)' for clamp in clamps)

    def with_clamp(limits):
        value = '%bits'
        instructions = []
        for index, (clamp, bound) in enumerate(zip(clamps, limits)):
            # Intrinsic constants can appear on either side.
            arguments = f'i32 {bound}, i32 {value}' if index else f'i32 {value}, i32 {bound}'
            value = f'%clamped{index}'
            instructions.append(f'{value} = call i32 @llvm.{clamp}.i32({arguments})')
        return declarations + '\n' + source.replace(
            '%value = bitcast i32 %bits to i32', '\n'.join(instructions)
        ).replace('i32 %value, metadata', f'i32 {value}, metadata')

    program = compile_ir(bitcode(with_clamp(bounds)), optimize=True)
    assert 'floating_exception_status' not in program.metadata
    for value, expected in zip(inputs, results):
        assert evaluate(program, [value & 0xffffffff]) == ((float_bits(expected, 16),), set())

    # One more possible value can lose precision, including near overflow.
    changed = with_clamp((*bounds[:-1], bounds[-1] + 1))
    assert 'floating_exception_status' in compile_ir(changed, optimize=True).metadata
    if clamps == ('umin',):
        assert 'floating_exception_status' in compile_ir(with_clamp((-1,))).metadata
    if op == 'sitofp':
        unsigned = with_clamp(bounds).replace('.sitofp.', '.uitofp.')
        assert 'floating_exception_status' in compile_ir(unsigned).metadata


def test_constrained_integer_to_half_proves_each_scaled_clamp_lane():
    source = '''declare <2 x i32> @llvm.umin.v2i32(<2 x i32>, <2 x i32>)
    declare <2 x half> @llvm.experimental.constrained.uitofp.v2f16.v2i37(<2 x i37>, metadata, metadata)
    define <2 x i16> @compute(<2 x i32> %bits) strictfp {
        %clamped = call <2 x i32> @llvm.umin.v2i32(<2 x i32> %bits, <2 x i32> <i32 2047, i32 1024>)
        %wide = zext <2 x i32> %clamped to <2 x i37>
        %value = shl <2 x i37> %wide, <i37 5, i37 3>
        %converted = call <2 x half> @llvm.experimental.constrained.uitofp.v2f16.v2i37(
            <2 x i37> %value, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
        %r = bitcast <2 x half> %converted to <2 x i16>
        ret <2 x i16> %r
    }'''

    program = compile_ir(bitcode(source), optimize=True)
    assert 'floating_exception_status' not in program.metadata
    assert evaluate(program, [0xffffffff, 8192]) == ((float_bits(65504, 16), float_bits(8192, 16)), set())
    assert 'floating_exception_status' in compile_ir(source.replace('i32 2047', 'i32 2048')).metadata


def test_constrained_integer_to_half_proves_vector_range_contract_and_lane_poison():
    source = cast_ir('sitofp', 32, 16, lanes=3, rounding='dynamic', exceptions='strict')
    source = source.replace('define <3 x i16> @compute(<3 x i32> %bits)',
                            'define i16 @compute(<3 x i32> range(i32 -2048, 2049) %bits, i2 %lane)')
    source = source.replace('<3 x i32> %value, metadata', '<3 x i32> %bits, metadata')
    source = source.replace('ret <3 x i16> %r', '''
        %extracted = extractelement <3 x i16> %r, i2 %lane
        ret i16 %extracted''')
    program = compile_ir(bitcode(source), optimize=True)
    assert 'floating_exception_status' not in program.metadata
    values = [2049, 2048, (-2048) & 0xffffffff]
    assert evaluate(program, values + [0])[1] == {'trap.poison_result'}
    for lane, value in ((1, 2048), (2, -2048)):
        assert evaluate(program, values + [lane]) == ((float_bits(value, 16),), set())


def test_constrained_integer_to_half_proves_each_range_metadata_interval():
    source = cast_ir('sitofp', 32, 16, rounding='dynamic', exceptions='maytrap')
    source = source.replace('%value = bitcast i32 %bits to i32', '''
        %slot = alloca i32
        store i32 %bits, ptr %slot
        %value = load i32, ptr %slot, !range !0''')
    source += '\n!0 = !{i32 -2048, i32 2049, i32 65504, i32 65505}'
    program = compile_ir(bitcode(source), optimize=True)
    assert 'floating_exception_status' not in program.metadata
    for value in (-2048, 0, 2048, 65504):
        assert evaluate(program, [value & 0xffffffff]) == ((float_bits(value, 16),), set())
    assert evaluate(program, [65505])[1] == {'trap.poison_result'}

    inexact = source.replace('i32 65505', 'i32 65506')
    assert 'floating_exception_status' in compile_ir(bitcode(inexact), optimize=True).metadata


@pytest.mark.parametrize('op,extension,constant', [
    ('sitofp', 'sext', -65504),
    ('uitofp', 'zext', 65504),
])
def test_constrained_integer_to_half_proves_exact_phi_and_select(op, extension, constant):
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    declare half @llvm.experimental.constrained.{op}.f16.i32(i32, metadata, metadata)
    define i16 @compute(i11 %bits, i1 %use_bits, i1 %use_select) strictfp {{
    entry:
        %wide = {extension} i11 %bits to i32
        %choice = select i1 %use_bits, i32 %wide, i32 {constant}
        %selected = select i1 true, i32 %choice, i32 2049
        br i1 %use_select, label %merge, label %other
    other:
        br label %merge
    merge:
        %input = phi i32 [ %selected, %entry ], [ {constant}, %other ]
        %converted = call half @llvm.experimental.constrained.{op}.f16.i32(
            i32 %input, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
        %result = bitcast half %converted to i16
        ret i16 %result
    }}'''
    program = compile_ir(bitcode(source), optimize=True)
    assert 'floating_exception_status' not in program.metadata
    for bits, use_bits, use_select in ((1024, 1, 1), (17, 0, 1), (17, 1, 0)):
        value = (bits - 2048 if op == 'sitofp' else bits) if use_bits and use_select else constant
        assert evaluate(program, [bits, use_bits, use_select]) == ((float_bits(value, 16),), set())

    inexact = source.replace(f'[ {constant}, %other ]', '[ 2049, %other ]')
    assert 'floating_exception_status' in compile_ir(inexact, optimize=True).metadata
    with_flags = inexact.replace('define i16', 'declare i32 @fetestexcept(i32)\n    define {i16, i32}')
    with_flags = with_flags.replace('ret i16 %result', '''
        %flags = call i32 @fetestexcept(i32 -1) strictfp
        %first = insertvalue {i16, i32} poison, i16 %result, 0
        %both = insertvalue {i16, i32} %first, i32 %flags, 1
        ret {i16, i32} %both''')
    program = compile_ir(bitcode(with_flags), optimize=True)
    assert evaluate(program, [17, 1, 1]) == ((float_bits(17, 16), 0), set())
    assert evaluate(program, [17, 1, 0]) == ((float_bits(2048, 16), 32), set())


def test_constrained_integer_to_half_proves_exact_selected_vector_lanes():
    source = '''declare <3 x half> @llvm.experimental.constrained.uitofp.v3f16.v3i32(
        <3 x i32>, metadata, metadata)
    define i16 @compute(i1 %lane) strictfp {
        %first = select <3 x i1> <i1 true, i1 false, i1 poison>,
            <3 x i32> <i32 2048, i32 2049, i32 2049>,
            <3 x i32> <i32 2049, i32 65504, i32 2049>
        %input = select i1 true, <3 x i32> %first, <3 x i32> <i32 2049, i32 2049, i32 2049>
        %converted = call <3 x half> @llvm.experimental.constrained.uitofp.v3f16.v3i32(
            <3 x i32> %input, metadata !"round.dynamic", metadata !"fpexcept.maytrap") strictfp
        %value = extractelement <3 x half> %converted, i1 %lane
        %result = bitcast half %value to i16
        ret i16 %result
    }'''
    program = compile_ir(bitcode(source), optimize=True)
    assert 'floating_exception_status' not in program.metadata
    for lane, value in enumerate((2048, 65504)):
        assert evaluate(program, [lane]) == ((float_bits(value, 16),), set())
    unknown = source.replace('compute(i1 %lane)', 'compute(i1 %lane, <3 x i1> %mask)').replace(
        '<3 x i1> <i1 true, i1 false, i1 poison>', '<3 x i1> %mask')
    assert 'floating_exception_status' in compile_ir(bitcode(unknown), optimize=True).metadata


@pytest.mark.parametrize('op,extension,constant', [
    ('sitofp', 'sext', -65504),
    ('uitofp', 'zext', 65504),
])
def test_constrained_integer_to_half_proves_exact_inserted_and_shuffled_lanes(op, extension, constant):
    source = f'''declare <3 x half> @llvm.experimental.constrained.{op}.v3f16.v3i32(
        <3 x i32>, metadata, metadata)
    define i16 @compute(i11 %bits, i2 %lane) strictfp {{
        %wide = {extension} i11 %bits to i32
        %inserted = insertelement <3 x i32> <i32 2049, i32 0, i32 2049>, i32 %wide, i32 0
        %input = shufflevector <3 x i32> %inserted, <3 x i32> <i32 2049, i32 {constant}, i32 2049>,
            <3 x i32> <i32 4, i32 0, i32 poison>
        %converted = call <3 x half> @llvm.experimental.constrained.{op}.v3f16.v3i32(
            <3 x i32> %input, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
        %value = extractelement <3 x half> %converted, i2 %lane
        %result = bitcast half %value to i16
        ret i16 %result
    }}'''
    program = compile_ir(bitcode(source), optimize=True)
    assert 'floating_exception_status' not in program.metadata
    assert evaluate(program, [2047, 0]) == ((float_bits(constant, 16),), set())
    value = -1 if op == 'sitofp' else 2047
    assert evaluate(program, [2047, 1]) == ((float_bits(value, 16),), set())
    assert evaluate(program, [2047, 2])[1] == {'trap.poison_result'}

    inexact = source.replace('<i32 4, i32 0, i32 poison>', '<i32 4, i32 2, i32 poison>')
    assert 'floating_exception_status' in compile_ir(inexact).metadata


def test_constrained_integer_to_half_proves_exact_dynamically_routed_lane():
    source = '''declare half @llvm.experimental.constrained.uitofp.f16.i32(i32, metadata, metadata)
    define i16 @compute(i1 %index) strictfp {
        %inserted = insertelement <3 x i32> <i32 2048, i32 65504, i32 32>, i32 2049, i1 %index
        %input = extractelement <3 x i32> %inserted, i32 2
        %converted = call half @llvm.experimental.constrained.uitofp.f16.i32(
            i32 %input, metadata !"round.dynamic", metadata !"fpexcept.maytrap") strictfp
        %result = bitcast half %converted to i16
        ret i16 %result
    }'''
    program = compile_ir(source)
    assert 'floating_exception_status' not in program.metadata
    for index in range(2):
        assert evaluate(program, [index]) == ((float_bits(32, 16),), set())

    dynamic_extract = source.replace(
        '<3 x i32> %inserted, i32 2', '<3 x i32> <i32 2048, i32 65504, i32 2049>, i1 %index')
    program = compile_ir(bitcode(dynamic_extract))
    assert 'floating_exception_status' not in program.metadata
    for index, value in enumerate((2048, 65504)):
        assert evaluate(program, [index]) == ((float_bits(value, 16),), set())

    inexact = dynamic_extract.replace('i1 %index', 'i2 %index')
    program = compile_ir(inexact)
    assert 'floating_exception_status' in program.metadata
    assert evaluate(program, [2]) == ((float_bits(2048, 16),), set())
    assert evaluate(program, [3])[1] == {'trap.poison_result'}


def test_constrained_integer_to_half_distinguishes_signed_and_unsigned_inputs_at_merge():
    source = '''target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare half @llvm.experimental.constrained.sitofp.f16.i32(i32, metadata, metadata)
    define {i16, i32} @compute(i12 %bits, i1 %unsigned) strictfp {
        %zero_extended = zext i12 %bits to i32
        %sign_extended = sext i12 %bits to i32
        %input = select i1 %unsigned, i32 %zero_extended, i32 %sign_extended
        %converted = call half @llvm.experimental.constrained.sitofp.f16.i32(
            i32 %input, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
        %result = bitcast half %converted to i16
        %flags = call i32 @fetestexcept(i32 -1) strictfp
        %first = insertvalue {i16, i32} poison, i16 %result, 0
        %both = insertvalue {i16, i32} %first, i32 %flags, 1
        ret {i16, i32} %both
    }'''
    program = compile_ir(bitcode(source), optimize=True)
    assert evaluate(program, [4095, 0]) == ((float_bits(-1, 16), 0), set())
    assert evaluate(program, [4095, 1]) == ((float_bits(4096, 16), 32), set())


@pytest.mark.parametrize('ints,floats,operand,expected', [
    (16, 16, 2049, 0x6801), (32, 32, 16777217, 0x4b800001),
])
def test_directed_integer_to_float_poison_is_lane_local(ints, floats, operand, expected, tmp_path):
    floating = FLOATS[floats][0]
    source = f'''declare <2 x {floating}> @llvm.experimental.constrained.uitofp.v2f{floats}.v2i{ints}(<2 x i{ints}>, metadata, metadata)
    define i{floats} @compute(i1 %lane) strictfp {{
        %values = call <2 x {floating}> @llvm.experimental.constrained.uitofp.v2f{floats}.v2i{ints}(
            <2 x i{ints}> <i{ints} {operand}, i{ints} poison>,
            metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
        %value = extractelement <2 x {floating}> %values, i1 %lane
        %bits = bitcast {floating} %value to i{floats}
        ret i{floats} %bits
    }}'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0) == expected
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


@pytest.mark.parametrize('op', ['fptosi', 'fptoui'])
@pytest.mark.parametrize('ints,floats', [(1, 32), (17, 64), (128, 32), (128, 64)])
def test_constrained_float_to_integer_range_after_truncation(op, ints, floats, tmp_path):
    signed = op == 'fptosi'
    minimum = -(2**(ints - 1)) if signed else 0
    limit = 2**(ints - int(signed))
    values = [(minimum - .75, minimum), (limit - .75, limit - 1), (-.75, 0), (.75, 0)]
    # At wide integer sizes use exact in-range powers instead of fractions
    # indistinguishable from the upper bound in the source float format.
    if ints == 128:
        values = [(minimum, minimum), (limit // 2, limit // 2), (-.75, 0), (.75, 0)]
    source = cast_ir(op, ints, floats)
    with font(tmp_path, source) as machine:
        for value, converted in values:
            expected = encode([converted & ((1 << ints) - 1)], ints)
            assert machine.invoke(float_bits(value, floats)) == (tuple(expected) if ints > 64 else expected[0])
        for value in (-float('inf'), float('inf'), float('nan'), limit, 2 * minimum - 1):
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(float_bits(float(value), floats))


@pytest.mark.parametrize('op,ints,lanes', [
    ('fptosi', 1, 0), ('fptosi', 8, 3), ('fptosi', 65, 3),
    ('fptoui', 1, 3), ('fptoui', 8, 0), ('fptoui', 128, 3),
])
def test_constrained_half_to_integer_truncation_and_poison(op, ints, lanes, tmp_path):
    attributes = '"denormal-fp-math"="dynamic" "denormal-fp-math-f32"="dynamic"'
    source = cast_ir(op, ints, 16, lanes=lanes, attributes=attributes)
    signed = op == 'fptosi'
    limit = 1 << (ints - signed)
    minimum = -limit if signed else 0
    inputs = payloads(16) + [float_bits(value, 16) for value in
                            (-256, -129, -128.875, -128, -2, -1.75, -1, -.75,
                             .75, 1, 1.75, 2, 127.875, 128, 255.875, 256)]
    with font(tmp_path, bitcode(source) if lanes else source, optimize=True) as machine:
        for i in range(len(inputs)):
            args = [inputs[(i + lane) % len(inputs)] for lane in range(lanes or 1)]
            values = [number(arg, 16) for arg in args]
            if any(not math.isfinite(value) or not minimum <= int(value) < limit for value in values):
                with pytest.raises(WasmTrap, match='poison_result'):
                    machine.invoke(*args)
            else:
                words = encode([int(value) % (1 << ints) for value in values], ints)
                expected = words[0] if len(words) == 1 else tuple(words)
                assert machine.invoke(*args) == expected


@pytest.mark.parametrize('op', ['fptosi', 'fptoui'])
def test_constrained_half_to_wide_integer_vector_uses_bounded_magnitudes(op, tmp_path):
    signed = op == 'fptosi'
    source = cast_ir(op, 128, 16, lanes=16)
    finite = [0., -0., 65504., 32768., -0.75, 0.75, 1.75, 2**-24]
    values = finite + ([-65504., -32768., -1.75, -(2**-24)] if signed else [])
    values = (values * 2)[:16]
    bits = [float_bits(value, 16) for value in values]
    with font(tmp_path, bitcode(source), limits=Limits(max_gates=6000), optimize=True) as machine:
        assert machine.invoke(*bits) == tuple(encode([int(value) % 2**128 for value in values], 128))
        invalid = [0x7C00, 0xFC00, 0x7C01, 0xFE01]
        if not signed:
            invalid.append(float_bits(-1., 16))
        for payload in invalid:
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(*bits[:-1], payload)


@pytest.mark.parametrize('exception', ['strict', 'maytrap'])
@pytest.mark.parametrize('op,width', [
    ('fptosi', 16), ('fptoui', 16), ('fptosi', 32), ('fptoui', 64),
])
def test_constrained_float_to_integer_reports_invalid_and_inexact(op, width, exception):
    floating = FLOATS[width][0]
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    declare i8 @llvm.experimental.constrained.{op}.i8.f{width}({floating}, metadata)
    declare i32 @fetestexcept(i32)
    define {{i8,i32}} @compute(i{width} %bits, i1 %use) strictfp {{
        %input = bitcast i{width} %bits to {floating}
        %converted = call i8 @llvm.experimental.constrained.{op}.i8.f{width}(
            {floating} %input, metadata !"fpexcept.{exception}") strictfp
        %value = select i1 %use, i8 %converted, i8 0
        %flags = call i32 @fetestexcept(i32 -1)
        %first = insertvalue {{i8,i32}} poison, i8 %value, 0
        %result = insertvalue {{i8,i32}} %first, i32 %flags, 1
        ret {{i8,i32}} %result
    }}'''
    program = compile_ir(bitcode(source), optimize=True)
    signed = op == 'fptosi'
    minimum, maximum = (-128, 127) if signed else (0, 255)
    values = (0., -0., -.75, .75, 1., -1., 1.75, -1.75, 127.875, 128., 255.875, 256.,
              minimum - .875, minimum - 1.5, maximum, float('inf'), -float('inf'), float('nan'))
    cases = [(float_bits(value, width), value) for value in values]
    cases += [(1, number(1, width)), (float_bits(float('inf'), width) | 1, float('nan'))]
    for bits, value in cases:
        valid = math.isfinite(value) and minimum <= int(value) <= maximum
        if valid:
            status = 32 if int(value) != value else 0
            assert evaluate(program, (bits, 1)) == ((int(value) & 255, status), set())
        else:
            assert evaluate(program, (bits, 0)) == ((0, 1), set())
            assert evaluate(program, (bits, 1))[1] == {'trap.poison_result'}


@pytest.mark.parametrize('mode,excluded,subnormal_flags', [
    ('dynamic,ieee', 'psub', 32), ('ieee,positive-zero', 'psub', 0), ('preserve-sign', 'psub', 0),
    ('dynamic', 'sub', 0),
])
def test_constrained_half_to_wide_integer_vector_flags_respect_execution_and_input_mode(
    mode, excluded, subnormal_flags, tmp_path,
):
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    declare <3 x i128> @llvm.experimental.constrained.fptoui.v3i128.v3f16(<3 x half>, metadata)
    declare i32 @fetestexcept(i32)
    define i32 @compute(<2 x i16> %bits, i1 %execute) strictfp "denormal-fp-math"="{mode}" {{
    entry:
        br i1 %execute, label %convert, label %done
    convert:
        %pair = bitcast <2 x i16> %bits to <2 x half>
        %inputs = shufflevector <2 x half> %pair, <2 x half> poison, <3 x i32> <i32 0, i32 1, i32 2>
        %converted = call <3 x i128> @llvm.experimental.constrained.fptoui.v3i128.v3f16(
            <3 x half> nofpclass({excluded}) %inputs, metadata !"fpexcept.strict") strictfp
        br label %done
    done:
        %flags = call i32 @fetestexcept(i32 -1)
        ret i32 %flags
    }}'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(1, 0x3c00, 1) == 0
        assert machine.invoke(0x8001, 0x3c00, 1) == subnormal_flags
        assert machine.invoke(0x3e00, 0x7e00, 1) == 33
        assert machine.invoke(0x3e00, 0x7e00, 0) == 0


@pytest.mark.parametrize('operation,conversion,expected', [
    ('fneg half %filtered', 'fptosi', 1),
    ('call half @llvm.fabs.f16(half %filtered)', 'fptoui', 1),
    ('call half @llvm.copysign.f16(half %filtered, half %donor)', 'fptosi', 65535),
])
def test_constrained_half_to_integer_prunes_subnormals_through_sign_operations(operation, conversion, expected):
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    declare i1 @llvm.is.fpclass.f16(half, i32)
    declare half @llvm.fabs.f16(half)
    declare half @llvm.copysign.f16(half, half)
    declare i16 @llvm.experimental.constrained.{conversion}.i16.f16(half, metadata)
    declare i32 @fetestexcept(i32)
    define {{i16, i32}} @compute(i16 %bits, i16 %sign_bits) strictfp "denormal-fp-math"="dynamic" {{
        %value = bitcast i16 %bits to half
        %donor = bitcast i16 %sign_bits to half
        %subnormal = call i1 @llvm.is.fpclass.f16(half %value, i32 144)
        %filtered = select i1 %subnormal, half 0.0, half %value
        %input = {operation}
        %integer = call i16 @llvm.experimental.constrained.{conversion}.i16.f16(
            half %input, metadata !"fpexcept.strict") strictfp
        %safe = freeze i16 %integer
        %flags = call i32 @fetestexcept(i32 33)
        %first = insertvalue {{i16, i32}} poison, i16 %safe, 0
        %result = insertvalue {{i16, i32}} %first, i32 %flags, 1
        ret {{i16, i32}} %result
    }}'''
    program = compile_ir(bitcode(source), optimize=True)
    for bits in (1, 0x8001, 0, 0x8000):
        assert evaluate(program, (bits, 0x8000)) == ((0, 0), set())
    assert evaluate(program, (0xbe00, 0x8000)) == ((expected, 32), set())
    for bits in (0x7c00, 0xfc00, 0x7c01, 0xfe00):
        assert evaluate(program, (bits, 0x8000)) == ((0, 1), set())
    with pytest.raises(LLVMError, match='inexact may depend on subnormal inputs'):
        compile_ir(source.replace('i32 144)', 'i32 128)'))


@pytest.mark.parametrize('operation,guard,contract,expected,unproven', [
    ('fneg half %filtered', 16, 'nsub', 65535, 'psub'),
    ('call half @llvm.fabs.f16(half %filtered)', 0, 'psub', 1, 'nsub'),
    ('call half @llvm.copysign.f16(half %filtered, half -0.0)', 0, 'nsub', 65535, 'psub'),
])
def test_constrained_half_to_integer_respects_sign_specific_class_masks(
    operation, guard, contract, expected, unproven,
):
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    declare i1 @llvm.is.fpclass.f16(half, i32)
    declare half @llvm.fabs.f16(half)
    declare half @llvm.copysign.f16(half, half)
    declare i16 @llvm.experimental.constrained.fptosi.i16.f16(half, metadata)
    declare i32 @fetestexcept(i32)
    define {{i16, i32}} @compute(i16 %bits) strictfp "denormal-fp-math"="dynamic" {{
        %value = bitcast i16 %bits to half
        %subnormal = call i1 @llvm.is.fpclass.f16(half %value, i32 {guard})
        %filtered = select i1 %subnormal, half 0.0, half %value
        %input = {operation}
        %integer = call i16 @llvm.experimental.constrained.fptosi.i16.f16(
            half nofpclass({contract}) %input, metadata !"fpexcept.strict") strictfp
        %safe = freeze i16 %integer
        %flags = call i32 @fetestexcept(i32 33)
        %first = insertvalue {{i16, i32}} poison, i16 %safe, 0
        %result = insertvalue {{i16, i32}} %first, i32 %flags, 1
        ret {{i16, i32}} %result
    }}'''
    program = compile_ir(bitcode(source), optimize=True)
    assert evaluate(program, (0x3e00,)) == ((expected, 32), set())
    for bits in (0, 0x8000, 1, 0x8001):
        assert evaluate(program, (bits,)) == ((0, 0), set())
    with pytest.raises(LLVMError, match='inexact may depend on subnormal inputs'):
        compile_ir(source.replace(f'nofpclass({contract})', f'nofpclass({unproven})'))


@pytest.mark.parametrize('operation,exception,vector', [
    ('fptosi', 'strict', False), ('fptoui', 'maytrap', True),
])
def test_constrained_half_to_integer_uses_subnormal_control_guard(operation, exception, vector, tmp_path):
    bits = '<2 x i16>' if vector else 'i16'
    floating = '<2 x half>' if vector else 'half'
    predicate = '<2 x i1>' if vector else 'i1'
    integers = '<2 x i8>' if vector else 'i8'
    overload = 'v2i8.v2f16' if vector else 'i8.f16'
    classifier = 'v2f16' if vector else 'f16'
    declarations = 'declare i1 @llvm.vector.reduce.or.v2i1(<2 x i1>)' if vector else ''
    reduction = ('%is_subnormal = call i1 @llvm.vector.reduce.or.v2i1(<2 x i1> %classes)'
                 if vector else '')
    condition = '%is_subnormal' if vector else '%classes'
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    {declarations}
    declare {predicate} @llvm.is.fpclass.{classifier}({floating}, i32 immarg)
    declare {integers} @llvm.experimental.constrained.{operation}.{overload}({floating}, metadata)
    declare i32 @fetestexcept(i32)
    define i32 @compute({bits} %bits) strictfp "denormal-fp-math"="ieee,dynamic" {{
    entry:
        %input = bitcast {bits} %bits to {floating}
        %classes = call {predicate} @llvm.is.fpclass.{classifier}({floating} %input, i32 144)
        {reduction}
        br i1 {condition}, label %read, label %convert
    convert:
        %converted = call {integers} @llvm.experimental.constrained.{operation}.{overload}(
            {floating} %input, metadata !"fpexcept.{exception}") strictfp
        br label %read
    read:
        %flags = call i32 @fetestexcept(i32 -1)
        ret i32 %flags
    }}'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        for value, flags in ((0, 0), (1, 0), (0x8001, 0), (0x3c00, 0), (0x3e00, 32), (0x7e00, 1)):
            inputs = (value, 0x3c00) if vector else (value,)
            assert machine.invoke(*inputs) == flags
        if vector:
            assert machine.invoke(0x7e00, 0x8001) == 0
            assert machine.invoke(0x7e00, 0x3e00) == 33


@pytest.mark.parametrize('op,exception,vector', [
    ('fptosi', 'strict', False),
    ('fptoui', 'maytrap', True),
])
def test_constrained_half_to_integer_uses_path_dependent_sticky_inexact(op, exception, vector, tmp_path):
    bits = '<2 x i16>' if vector else 'i16'
    floating = '<2 x half>' if vector else 'half'
    integer = '<2 x i8>' if vector else 'i8'
    boolean = '<2 x i1>' if vector else 'i1'
    shape = 'v2' if vector else ''
    reduction = 'declare i1 @llvm.vector.reduce.or.v2i1(<2 x i1>)' if vector else ''
    any_subnormal = ('%subnormal = call i1 @llvm.vector.reduce.or.v2i1(<2 x i1> %classes)'
                     if vector else '%subnormal = or i1 %classes, false')
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    {reduction}
    declare i32 @feraiseexcept(i32)
    declare i32 @feclearexcept(i32)
    declare i32 @fetestexcept(i32)
    declare {boolean} @llvm.is.fpclass.{shape}f16({floating}, i32)
    declare {integer} @llvm.experimental.constrained.{op}.{shape}i8.{shape}f16({floating}, metadata)
    define {{{integer}, i32}} @compute({bits} %bits, i1 %use) strictfp "denormal-fp-math"="ieee,dynamic" {{
        %input = bitcast {bits} %bits to {floating}
        %classes = call {boolean} @llvm.is.fpclass.{shape}f16({floating} %input, i32 144)
        {any_subnormal}
        %preset = select i1 %subnormal, i32 32, i32 0
        call i32 @feraiseexcept(i32 %preset) strictfp
        %converted = call {integer} @llvm.experimental.constrained.{op}.{shape}i8.{shape}f16(
            {floating} %input, metadata !"fpexcept.{exception}") strictfp
        %value = select i1 %use, {integer} %converted, {integer} zeroinitializer
        %flags = call i32 @fetestexcept(i32 -1) strictfp
        %result = insertvalue {{{integer}, i32}} poison, {integer} %value, 0
        %out = insertvalue {{{integer}, i32}} %result, i32 %flags, 1
        ret {{{integer}, i32}} %out
    }}'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        if vector:
            assert machine.invoke(1, 0x3e00, 1) == (0, 1, 32)
            assert machine.invoke(0x3c00, 0x8001, 1) == (1, 0, 32)
            assert machine.invoke(0, 0x3c00, 1) == (0, 1, 0)
            assert machine.invoke(0x7e00, 1, 0) == (0, 0, 33)
        else:
            assert machine.invoke(1, 1) == (0, 32)
            assert machine.invoke(0x8001, 1) == (0, 32)
            assert machine.invoke(0x3c00, 1) == (1, 0)
            assert machine.invoke(0x3e00, 1) == (1, 32)
            assert machine.invoke(0x7e00, 0) == (0, 1)

    cleared = source.replace('%converted = call',
                             'call i32 @feclearexcept(i32 32) strictfp\n        %converted = call')
    with pytest.raises(LLVMError, match='inexact may depend on subnormal inputs'):
        compile_ir(cleared, optimize=True)


@pytest.mark.parametrize('op,exception', [('fptosi', 'strict'), ('fptoui', 'maytrap')])
@pytest.mark.parametrize('runtime_lane', [0, 1])
def test_constrained_half_to_integer_proves_sticky_inexact_across_vector_lanes(
        op, exception, runtime_lane, tmp_path):
    lanes = ['half 0xH3E00', 'half 0xH3E00']
    lanes[runtime_lane] = 'half poison'
    literal = f'<{", ".join(lanes)}>'
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare <2 x i8> @llvm.experimental.constrained.{op}.v2i8.v2f16(<2 x half>, metadata)
    define {{<2 x i8>, i32}} @compute(i16 %bits, i1 %use) strictfp "denormal-fp-math"="ieee,dynamic" {{
        %input = bitcast i16 %bits to half
        %lanes = insertelement <2 x half> {literal}, half %input, i32 {runtime_lane}
        %converted = call <2 x i8> @llvm.experimental.constrained.{op}.v2i8.v2f16(
            <2 x half> %lanes, metadata !"fpexcept.{exception}") strictfp
        %value = select i1 %use, <2 x i8> %converted, <2 x i8> zeroinitializer
        %flags = call i32 @fetestexcept(i32 -1) strictfp
        %result = insertvalue {{<2 x i8>, i32}} poison, <2 x i8> %value, 0
        %out = insertvalue {{<2 x i8>, i32}} %result, i32 %flags, 1
        ret {{<2 x i8>, i32}} %out
    }}'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        for bits, converted, flags in ((0, 0, 32), (1, 0, 32), (0x8001, 0, 32), (0x4000, 2, 32)):
            expected = (1, converted) if runtime_lane else (converted, 1)
            assert machine.invoke(bits, 1) == (*expected, flags)
        assert machine.invoke(0x7e00, 0) == (0, 0, 33)

    # Only a defined, valid and inexact conversion can establish the flag.
    for operand in ('0xH3C00', '0xH7E00', 'poison'):
        with pytest.raises(LLVMError, match='inexact may depend on subnormal inputs'):
            compile_ir(bitcode(source.replace('0xH3E00', operand)), optimize=True)


def test_constrained_half_to_integer_uses_subnormal_guards_on_all_incoming_edges(tmp_path):
    source = '''target triple = "x86_64-unknown-linux-gnu"
    declare i1 @llvm.is.fpclass.f16(half, i32 immarg)
    declare i8 @llvm.experimental.constrained.fptosi.i8.f16(half, metadata)
    declare i32 @fetestexcept(i32)
    define i32 @compute(i16 %bits, i1 %side) strictfp "denormal-fp-math"="ieee,dynamic" {
    entry:
        %input = bitcast i16 %bits to half
        br i1 %side, label %left, label %right
    left:
        %subnormal = call i1 @llvm.is.fpclass.f16(half %input, i32 144)
        br i1 %subnormal, label %done, label %cast
    right:
        %subnormal_or_nan = call i1 @llvm.is.fpclass.f16(half %input, i32 147)
        br i1 %subnormal_or_nan, label %done, label %cast
    cast:
        %converted = call i8 @llvm.experimental.constrained.fptosi.i8.f16(
            half %input, metadata !"fpexcept.strict") strictfp
        br label %done
    done:
        %flags = call i32 @fetestexcept(i32 -1)
        ret i32 %flags
    }'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        for side in (0, 1):
            assert machine.invoke(0x0001, side) == 0
            assert machine.invoke(0x8001, side) == 0
            assert machine.invoke(0x3c00, side) == 0
            assert machine.invoke(0x3e00, side) == 32
        assert machine.invoke(0x7e00, 0) == 0
        assert machine.invoke(0x7e00, 1) == 1
    with pytest.raises(LLVMError, match='inexact may depend on subnormal inputs'):
        compile_ir(source.replace('i32 147', 'i32 3'), optimize=True)


@pytest.mark.parametrize('op,lanes,mask,exception', [
    ('fptosi', 0, 144, 'strict'),
    ('fptoui', 2, 879, 'maytrap'),
])
def test_constrained_half_to_integer_proves_classes_on_selected_arms(op, lanes, mask, exception, tmp_path):
    shape = f'v{lanes}' if lanes else ''
    bits, floating, boolean, integer = [
        f'<{lanes} x {typ}>' if lanes else typ for typ in ('i16', 'half', 'i1', 'i8')
    ]
    true_value, false_value = ('zeroinitializer', '%raw') if mask == 144 else ('%raw', 'zeroinitializer')
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    declare {boolean} @llvm.is.fpclass.{shape}f16({floating}, i32 immarg)
    declare {integer} @llvm.experimental.constrained.{op}.{shape}i8.{shape}f16({floating}, metadata)
    declare i32 @fetestexcept(i32)
    define {{{integer}, i32}} @compute({bits} %bits, i1 %replace) strictfp "denormal-fp-math"="ieee,dynamic" {{
    entry:
        %raw = bitcast {bits} %bits to {floating}
        %test = call {boolean} @llvm.is.fpclass.{shape}f16({floating} %raw, i32 {mask})
        %filtered = select {boolean} %test, {floating} {true_value}, {floating} {false_value}
        br label %loop
    loop:
        %first = phi i1 [ true, %entry ], [ false, %loop ]
        %current = phi {floating} [ %filtered, %entry ], [ %next, %loop ]
        %next = select i1 %replace, {floating} %filtered, {floating} %current
        br i1 %first, label %loop, label %cast
    cast:
        %converted = call {integer} @llvm.experimental.constrained.{op}.{shape}i8.{shape}f16(
            {floating} %current, metadata !"fpexcept.{exception}") strictfp
        %flags = call i32 @fetestexcept(i32 -1)
        %first_field = insertvalue {{{integer}, i32}} poison, {integer} %converted, 0
        %result = insertvalue {{{integer}, i32}} %first_field, i32 %flags, 1
        ret {{{integer}, i32}} %result
    }}'''
    cases = [([bits] * (lanes or 1), [value] * (lanes or 1), flags)
             for bits, value, flags in ((1, 0, 0), (0x8001, 0, 0), (0x3c00, 1, 0), (0x3e00, 1, 32))]
    cases.append(([1, 0x3e00], [0, 1], 32) if lanes else ([0xbe00], [255], 32))
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        for inputs, values, flags in cases:
            for replace in (0, 1):
                assert machine.invoke(*inputs, replace) == (*values, flags)

    swapped = source.replace(f'{floating} {true_value}, {floating} {false_value}',
                             f'{floating} {false_value}, {floating} {true_value}')
    unguarded = source.replace('[ %filtered, %entry ]', '[ %raw, %entry ]')
    for rejected in (swapped, unguarded):
        with pytest.raises(LLVMError, match='inexact may depend on subnormal inputs'):
            compile_ir(rejected, optimize=True)


def test_constrained_half_to_integer_proves_class_on_phi_incoming_edge(tmp_path):
    source = '''target triple = "x86_64-unknown-linux-gnu"
    declare i1 @llvm.is.fpclass.f16(half, i32 immarg)
    declare i8 @llvm.experimental.constrained.fptosi.i8.f16(half, metadata)
    declare i32 @fetestexcept(i32)
    define {i8, i32} @compute(i16 %bits) strictfp "denormal-fp-math"="ieee,dynamic" {
    entry:
        %raw = bitcast i16 %bits to half
        %sub = call i1 @llvm.is.fpclass.f16(half %raw, i32 144)
        br i1 %sub, label %replace, label %cast
    replace:
        br label %cast
    cast:
        %input = phi half [ %raw, %entry ], [ 0xH0000, %replace ]
        %converted = call i8 @llvm.experimental.constrained.fptosi.i8.f16(
            half %input, metadata !"fpexcept.strict") strictfp
        %flags = call i32 @fetestexcept(i32 -1)
        %first = insertvalue {i8, i32} poison, i8 %converted, 0
        %result = insertvalue {i8, i32} %first, i32 %flags, 1
        ret {i8, i32} %result
    }'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        for bits, value, flags in ((1, 0, 0), (0x8001, 0, 0), (0x3c00, 1, 0), (0xbe00, 255, 32)):
            assert machine.invoke(bits) == (value, flags)

    wrong_edge = source.replace('br i1 %sub, label %replace, label %cast',
                                'br i1 %sub, label %cast, label %replace')
    with pytest.raises(LLVMError, match='inexact may depend on subnormal inputs'):
        compile_ir(wrong_edge, optimize=True)


def test_constrained_half_to_integer_combines_known_input_classes(tmp_path):
    source = '''target triple = "x86_64-unknown-linux-gnu"
    declare half @llvm.experimental.constrained.sitofp.f16.i8(i8, metadata, metadata)
    declare i8 @llvm.experimental.constrained.fptosi.i8.f16(half, metadata)
    declare i32 @fetestexcept(i32)
    define {i8,i32} @compute(half nofpclass(nsub) %input, i8 %byte, i1 %use)
        strictfp "denormal-fp-math"="ieee,dynamic" {
        %half = call half @llvm.experimental.constrained.sitofp.f16.i8(
            i8 %byte, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
        %roundtrip = call i8 @llvm.experimental.constrained.fptosi.i8.f16(
            half %half, metadata !"fpexcept.strict") strictfp
        %truncated = call i8 @llvm.experimental.constrained.fptosi.i8.f16(
            half nofpclass(psub) %input, metadata !"fpexcept.strict") strictfp
        %selected = select i1 %use, i8 %truncated, i8 0
        %total = add i8 %roundtrip, %selected
        %flags = call i32 @fetestexcept(i32 -1) strictfp
        %first = insertvalue {i8,i32} poison, i8 %total, 0
        %result = insertvalue {i8,i32} %first, i32 %flags, 1
        ret {i8,i32} %result
    }'''
    with font(tmp_path, bitcode(source), float_entry=True, optimize=True) as machine:
        assert machine.invoke(0x3e00, 5, 1) == (6, 32)
        assert machine.invoke(0x3e00, 5, 0) == (5, 32)
        assert machine.invoke(0xbc00, 5, 1) == (4, 0)
        assert machine.invoke(0x7e00, 5, 0) == (5, 1)
        for subnormal in (1, 0x8001):
            assert machine.invoke(subnormal, 5, 0) == (5, 0)
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(subnormal, 5, 1)


@pytest.mark.parametrize('width', [16, 32])
def test_constrained_integer_conversion_poison_is_lane_local(width, tmp_path):
    floating = FLOATS[width][0]
    source = f'''declare <3 x i8> @llvm.experimental.constrained.fptosi.v3i8.v3f{width}(<3 x {floating}>, metadata)
    define i8 @compute(i32 %lane) strictfp {{
        %r = call <3 x i8> @llvm.experimental.constrained.fptosi.v3i8.v3f{width}(
            <3 x {floating}> <{floating} 1.750000e+00, {floating} 1.280000e+02, {floating} poison>,
            metadata !"fpexcept.ignore") strictfp
        %value = extractelement <3 x i8> %r, i32 %lane
        ret i8 %value
    }}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == 1
        for lane in (1, 2):
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(lane)


@pytest.mark.parametrize('noundef', ['', 'noundef '])
@pytest.mark.parametrize('mode,excluded,behavior', [
    ('positive-zero', 'psub', 'ignore'), ('dynamic', 'sub', 'maytrap'),
])
def test_constrained_half_to_integer_call_site_nofpclass(noundef, mode, excluded, behavior, tmp_path):
    source = f'''declare <2 x i16> @llvm.experimental.constrained.fptosi.v2i16.v2f16(
        <2 x half>, metadata)
    define i16 @compute(<2 x i16> %bits, i1 %lane) strictfp "denormal-fp-math"="{mode}" {{
        %x = bitcast <2 x i16> %bits to <2 x half>
        %cast = call <2 x i16> @llvm.experimental.constrained.fptosi.v2i16.v2f16(
            <2 x half> {noundef}nofpclass({excluded}) %x, metadata !"fpexcept.{behavior}") strictfp
        %value = extractelement <2 x i16> %cast, i1 %lane
        ret i16 %value
    }}'''
    if mode == 'dynamic':
        with pytest.raises(LLVMError, match='inexact may depend on subnormal inputs'):
            compile_ir(source.replace('nofpclass(sub)', 'nofpclass(psub)'), optimize=True)
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(0x3e00, 0, 0) == 1
        assert machine.invoke(0x3e00, 0, 1) == 0
        if noundef:
            with pytest.raises(WasmTrap, match='undefined_behavior'):
                machine.invoke(0x3e00, 1, 0)
        else:
            assert machine.invoke(0x3e00, 1, 0) == 1
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(0x3e00, 1, 1)


@pytest.mark.parametrize('noundef,trap', [('', 'poison_result'), ('noundef ', 'undefined_behavior')])
def test_constrained_integer_to_half_call_site_nofpclass(noundef, trap, tmp_path):
    source = cast_ir('uitofp', 32, 16)
    source = source.replace('call half', f'call {noundef}nofpclass(pinf) half')
    with font(tmp_path, source, optimize=True) as machine:
        assert machine.invoke(65519) == 0x7bff
        with pytest.raises(WasmTrap, match=trap):
            machine.invoke(65520)


@pytest.mark.parametrize('op,rounding,finite,overflow,expected', [
    ('uitofp', 'upward', 65504, 65505, 0x7bff),
    ('sitofp', 'downward', -65504, -65505, 0xfbff),
])
def test_constrained_integer_to_half_fast_math_flags(op, rounding, finite, overflow, expected, tmp_path):
    source = cast_ir(op, 32, 16, rounding=rounding)
    source = source.replace('call half', 'call nnan ninf nsz half')
    with font(tmp_path, source, optimize=True) as machine:
        assert machine.invoke(0) == 0
        assert machine.invoke(finite & 0xffffffff) == expected
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(overflow & 0xffffffff)
    # Overflow toward zero still produces a finite result.
    with font(tmp_path, source.replace(f'round.{rounding}', 'round.towardzero')) as machine:
        assert machine.invoke(overflow & 0xffffffff) == expected


def test_constrained_integer_to_half_fast_math_flags_are_lane_local(tmp_path):
    source = '''declare <2 x half> @llvm.experimental.constrained.uitofp.v2f16.v2i32(
        <2 x i32>, metadata, metadata)
    define i16 @compute(<2 x i32> %input, i1 %lane) strictfp {
        %converted = call ninf <2 x half> @llvm.experimental.constrained.uitofp.v2f16.v2i32(
            <2 x i32> %input, metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
        %value = extractelement <2 x half> %converted, i1 %lane
        %bits = bitcast half %value to i16
        ret i16 %bits
    }'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(65519, 65520, 0) == 0x7bff
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(65519, 65520, 1)


@pytest.mark.parametrize('mode', MODES)
def test_constrained_cast_roundtrip_preserves_virtual_pointer_origin(mode, tmp_path):
    source = '''declare double @llvm.experimental.constrained.uitofp.f64.i64(i64, metadata, metadata)
    declare float @llvm.experimental.constrained.fptrunc.f32.f64(double, metadata, metadata)
    declare i64 @llvm.experimental.constrained.fptoui.i64.f32(float, metadata)
    define i32 @compute(i32 %value) strictfp {
        %p = alloca i32
        store i32 %value, ptr %p
        %address = ptrtoint ptr %p to i64
        %object = lshr i64 %address, 32
        %wide = call double @llvm.experimental.constrained.uitofp.f64.i64(
            i64 %object, metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
        %narrow = call float @llvm.experimental.constrained.fptrunc.f32.f64(
            double %wide, metadata !"round.towardzero", metadata !"fpexcept.ignore") strictfp
        %recovered = call i64 @llvm.experimental.constrained.fptoui.i64.f32(
            float %narrow, metadata !"fpexcept.ignore") strictfp
        %restored = shl i64 %recovered, 32
        %ptr = inttoptr i64 %restored to ptr
        %result = load i32, ptr %ptr
        ret i32 %result
    }'''
    with font(tmp_path, source.replace('round.tonearest', f'round.{mode}'), pointer_model='virtual') as machine:
        assert machine.invoke(42) == 42


@pytest.mark.parametrize('operation,exception', [('fptosi', 'strict'), ('fptoui', 'ignore')])
@pytest.mark.parametrize('mode', ['ieee', 'ieee,positive-zero', 'preserve-sign', 'dynamic'])
def test_constrained_half_to_integer_pointer_origin_depends_on_input_mode(operation, exception, mode, tmp_path):
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    declare i32 @feraiseexcept(i32)
    declare i64 @llvm.experimental.constrained.{operation}.i64.f16(half, metadata)
    define i32 @compute(i32 %stored, i1 %normal) strictfp "denormal-fp-math"="{mode}" {{
        %base = alloca i32
        store i32 %stored, ptr %base
        %low = ptrtoint ptr %base to i16
        %subnormal = or i16 %low, 1
        %normal_bits = or i16 %subnormal, 1024
        %bits = select i1 %normal, i16 %normal_bits, i16 %subnormal
        %half = bitcast i16 %bits to half
        %converted = call i64 @llvm.experimental.constrained.{operation}.i64.f16(
            half %half, metadata !"fpexcept.{exception}") strictfp
        %address = add i64 %converted, 4294967296
        %pointer = inttoptr i64 %address to ptr
        %result = load i32, ptr %pointer
        ret i32 %result
    }}'''
    if mode == 'dynamic':
        effect = 'inexact' if exception == 'strict' else 'pointer origins'
        with pytest.raises(LLVMError, match=f'{effect} may depend on subnormal inputs'):
            compile_ir(source, pointer_model='virtual')
        if exception == 'strict':
            preset = source.replace('%converted = call',
                                    'call i32 @feraiseexcept(i32 32) strictfp\n        %converted = call')
            with pytest.raises(LLVMError, match='pointer origins may depend on subnormal inputs'):
                compile_ir(preset, pointer_model='virtual')
        source = source.replace('select i1 %normal, i16 %normal_bits, i16 %subnormal', 'or i16 %normal_bits, 0')
    with font(tmp_path, source, pointer_model='virtual', optimize=True) as machine:
        assert machine.invoke(42, 1) == 42
        if mode in ('ieee', 'dynamic'):
            assert machine.invoke(42, 0) == 42
        else:
            with pytest.raises(WasmTrap, match='invalid_memory'):
                machine.invoke(42, 0)


@pytest.mark.parametrize('operation,exception', [
    ('fptosi', 'strict'), ('fptoui', 'maytrap'), ('fptoui', 'ignore'),
])
def test_constrained_half_to_integer_drops_unused_lane_origins(operation, exception, tmp_path):
    preset = 'call i32 @feraiseexcept(i32 32) strictfp' if exception != 'ignore' else ''
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    declare i32 @feraiseexcept(i32)
    declare i32 @fetestexcept(i32)
    declare <2 x i64> @llvm.experimental.constrained.{operation}.v2i64.v2f16(<2 x half>, metadata)
    define {{i32, i32}} @compute(i32 %stored, i1 %subnormal)
        strictfp "denormal-fp-math"="ieee,dynamic" {{
        %base = alloca i32
        store i32 %stored, ptr %base
        %low = ptrtoint ptr %base to i16
        %normal_bits = or i16 %low, 15360
        %subnormal_bits = or i16 %low, 1
        %other_bits = select i1 %subnormal, i16 %subnormal_bits, i16 %normal_bits
        %normal = bitcast i16 %normal_bits to half
        %other = bitcast i16 %other_bits to half
        %first = insertelement <2 x half> poison, half %normal, i32 0
        %inputs = insertelement <2 x half> %first, half %other, i32 1
        {preset}
        %converted = call <2 x i64> @llvm.experimental.constrained.{operation}.v2i64.v2f16(
            <2 x half> %inputs, metadata !"fpexcept.{exception}") strictfp
        %truncated = trunc <2 x i64> %converted to <2 x i32>
        %selected = extractelement <2 x i32> %truncated, i32 0
        %lane = zext i32 %selected to i64
        %address = add i64 %lane, 4294967295
        %pointer = inttoptr i64 %address to ptr
        %loaded = load i32, ptr %pointer
        %flags = call i32 @fetestexcept(i32 -1) strictfp
        %value = insertvalue {{i32, i32}} poison, i32 %loaded, 0
        %result = insertvalue {{i32, i32}} %value, i32 %flags, 1
        ret {{i32, i32}} %result
    }}'''
    with font(tmp_path, bitcode(source), pointer_model='virtual', optimize=True) as machine:
        for subnormal in (0, 1):
            expected = 32 if preset else 0
            assert machine.invoke(42, subnormal) == (42, expected)

    now_used = source.replace('%truncated, i32 0', '%truncated, i32 1').replace(
        '%address = add i64 %lane, 4294967295',
        '%offset = select i1 %subnormal, i64 4294967296, i64 4294967295\n'
        '        %address = add i64 %lane, %offset')
    with pytest.raises(LLVMError, match='pointer origins may depend on subnormal inputs'):
        compile_ir(bitcode(now_used), pointer_model='virtual', optimize=True)
    if preset:
        # The unused lane still contributes to exception status.
        no_preset = source.replace(preset, '')
        with pytest.raises(LLVMError, match='inexact may depend on subnormal inputs'):
            compile_ir(bitcode(no_preset), pointer_model='virtual', optimize=True)


@pytest.mark.parametrize('attributes,expected', [
    ('"denormal-fp-math"="ieee"', 0x80000001),
    ('"denormal-fp-math"="ieee,preserve-sign"', 0x80000000),
    ('"denormal-fp-math-f32"="positive-zero,dynamic"', 0),
])
def test_constrained_narrowing_uses_source_input_and_result_output_denormal_modes(attributes, expected, tmp_path):
    with font(tmp_path, cast_ir('fptrunc', rounding='downward', attributes=attributes)) as machine:
        assert machine.invoke(0x8000000000000001) == expected


@pytest.mark.parametrize('op,options,message', [
    ('fptrunc', {'exceptions': 'maytrap', 'attributes': '"denormal-fp-math-f32"="preserve-sign,ieee"'},
     'requires IEEE output denormals'),
    ('fptosi', {'exceptions': 'strict', 'attributes': '"denormal-fp-math"="dynamic"'},
     'dynamic input denormal mode'),
    ('fptoui', {'exceptions': 'maytrap', 'attributes': '"denormal-fp-math"="ieee,dynamic"'},
     'dynamic input denormal mode'),
    ('fptrunc', {'attributes': '"denormal-fp-math"="ieee,dynamic"'}, 'dynamic input denormal mode'),
    ('fptrunc', {'attributes': '"denormal-fp-math-f32"="dynamic,ieee"'}, 'dynamic output denormal mode'),
])
def test_constrained_cast_rejects_unsupported_profiles(op, options, message):
    for floats in (32,) if op == 'fptrunc' else (16, 32):
        with pytest.raises(LLVMError, match=message):
            compile_ir(cast_ir(op, floats=floats, **options), optimize=True)
