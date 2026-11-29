# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Constrained floating-point rounding through integer entry registers."""

from contextlib import nullcontext
import math
import struct

import pytest

from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_integer import FLOATS, float_bits
from test_floating_integer_round import OPERATIONS as INTEGER_OPERATIONS, rounded_integer, rounding_cases
from test_floating_round import OPERATIONS as FLOAT_OPERATIONS, reference
from test_llvm import LLVMError, ResourceLimit, WasmTrap, compile_ir, evaluate, font
from test_vectors import native_vector


MODE_OPERATIONS = ('rint', 'nearbyint', 'lrint', 'llrint')
STATIC_MODES = [('downward', 'floor'), ('upward', 'ceil'), ('towardzero', 'trunc'), ('tonearestaway', 'round')]


def rounding_ir(operation, width, *, lanes=0, integer_width=None, attributes='strictfp',
                rounding='round.tonearest', exceptions='fpexcept.ignore'):
    floating = FLOATS[width][0]
    bits = f'i{width}'
    shape = f'v{lanes}' if lanes else ''
    if lanes:
        floating, bits = (f'<{lanes} x {typ}>' for typ in (floating, bits))
    overload = f'{shape}f{width}'
    result = f'i{integer_width}' if integer_width is not None else floating
    if integer_width is not None:
        if lanes:
            result = f'<{lanes} x {result}>'
        overload = f'{shape}i{integer_width}.{overload}'
    intrinsic = f'llvm.experimental.constrained.{operation}.{overload}'
    controls = [rounding, exceptions] if operation in MODE_OPERATIONS else [exceptions]
    signature = ', '.join([floating] + ['metadata'] * len(controls))
    arguments = ', '.join([f'{floating} %value'] + [f'metadata !"{value}"' for value in controls])
    if integer_width is None:
        encode = f'%encoded = bitcast {result} %rounded to {bits}'
        return_type, returned = bits, '%encoded'
    else:
        encode = ''
        return_type, returned = result, '%rounded'
    return f'''declare {result} @{intrinsic}({signature})
    define {return_type} @compute({bits} %bits) {attributes} {{
        %value = bitcast {bits} %bits to {floating}
        %rounded = call {result} @{intrinsic}({arguments}) strictfp
        {encode}
        ret {return_type} {returned}
    }}'''


@pytest.mark.parametrize('operation', FLOAT_OPERATIONS)
@pytest.mark.parametrize('width,lanes', [(16, 0), (16, 3), (32, 0), (64, 3)])
def test_constrained_floating_rounding(operation, width, lanes, tmp_path):
    source = rounding_ir(operation, width, lanes=lanes)
    inputs = [float_bits(value, width) for value in (-0.25, -0.5, -0.75, -0.0, 0.0, 0.5, 1.5, 2.5, math.inf)]
    inputs.extend(payloads(width))
    with font(tmp_path, bitcode(source) if lanes else source, optimize=True) as machine:
        assert machine.manifest['optimization_skipped']['reason'] == 'floating-bit-operations'
        shape = f'v{lanes}' if lanes else ''
        assert machine.manifest['floating_bit_intrinsics'] == [
            f'llvm.experimental.constrained.{operation}.{shape}f{width}'
        ]
        for index in range(0, len(inputs), lanes or 1):
            group = tuple(inputs[(index + lane) % len(inputs)] for lane in range(lanes or 1))
            values = tuple(struct.unpack(FLOATS[width][1], raw.to_bytes(width // 8, 'big'))[0] for raw in group)
            expected = tuple(reference(operation, raw, value, width) for raw, value in zip(group, values))
            assert machine.invoke(*group) == (expected if lanes else expected[0])


@pytest.mark.parametrize('mode,policy', STATIC_MODES)
@pytest.mark.parametrize('operation,width,lanes', [
    ('rint', 16, 0), ('nearbyint', 16, 3), ('rint', 32, 0), ('nearbyint', 64, 3),
])
def test_constrained_static_floating_rounding_modes(mode, policy, operation, width, lanes, tmp_path):
    source = rounding_ir(operation, width, lanes=lanes, rounding=f'round.{mode}')
    inputs = [float_bits(value, width) for value in (-2.5, -0.5, -0.0, 0.0, 0.5, 2.5, -math.inf, math.inf, math.nan)]
    inputs.extend([1, (1 << (width - 1)) | 1, float_bits(-0.5, width) - 1])
    with font(tmp_path, bitcode(source) if lanes else source, optimize=True) as machine:
        for start in range(0, len(inputs), lanes or 1):
            group = tuple(inputs[start:start + (lanes or 1)])
            values = [struct.unpack(FLOATS[width][1], raw.to_bytes(width // 8, 'big'))[0] for raw in group]
            expected = tuple(reference(policy, raw, value, width) for raw, value in zip(group, values))
            assert machine.invoke(*group) == (expected if lanes else expected[0])


@pytest.mark.parametrize('operation', INTEGER_OPERATIONS)
@pytest.mark.parametrize('width', [16, 32, 64])
def test_constrained_integer_rounding_matches_reference(operation, width, tmp_path):
    # Both sides of the signed i11 limit are representable in binary16.
    result_width = 11 if width == 16 else 64 if operation.startswith('ll') else 32
    source = rounding_ir(operation, width, integer_width=result_width)
    # The LLVM 20 native backend cannot select the binary16 constrained rounders.
    oracle = nullcontext() if width == 16 else native_vector(tmp_path, source, link_flags=('-lm',))
    with oracle as native, font(
        tmp_path, bitcode(source), optimize=True
    ) as machine:
        for raw in rounding_cases(width, result_width):
            expected = rounded_integer(operation, raw, width, result_width)
            if native is not None and expected is not None:
                assert native(raw) == expected
            assert machine.invoke(raw) == (expected or 0)


@pytest.mark.parametrize('mode,policy', STATIC_MODES)
@pytest.mark.parametrize('operation,width', [('lrint', 16), ('llrint', 16), ('lrint', 32), ('llrint', 64)])
def test_constrained_static_integer_rounding_modes(mode, policy, operation, width, tmp_path):
    source = rounding_ir(operation, width, integer_width=7, rounding=f'round.{mode}')
    values = (-65.0, -64.5, -64.0, -63.5, -2.5, -0.5, -0.0, 0.5, 2.5, 62.5, 63.5, 64.0, math.inf, math.nan)
    with font(tmp_path, source) as machine:
        for value in values:
            raw = float_bits(value, width)
            rounded = reference(policy, raw, value, width)
            result = struct.unpack(FLOATS[width][1], rounded.to_bytes(width // 8, 'big'))[0]
            expected = int(result) & 127 if -64 <= result < 64 else 0
            assert machine.invoke(raw) == expected, (mode, value)


@pytest.mark.parametrize('operation', ['floor', 'rint'])
@pytest.mark.parametrize('width,generic,single', [
    (16, 'dynamic,positive-zero', 'dynamic,dynamic'),
    (32, 'dynamic,dynamic', 'dynamic,positive-zero'),
])
def test_constrained_rounding_uses_static_input_denormal_mode(operation, width, generic, single, tmp_path):
    attributes = f'strictfp "denormal-fp-math"="{generic}" "denormal-fp-math-f32"="{single}"'
    source = rounding_ir(operation, width, attributes=attributes, rounding='round.downward')
    with font(tmp_path, source) as machine:
        sign = 1 << (width - 1)
        assert machine.invoke(sign | 1) == 0
        assert machine.invoke(sign) == sign


def test_constrained_half_floor_ignores_dynamic_denormals_with_no_negative_subnormals(tmp_path):
    source = '''declare <2 x half> @llvm.experimental.constrained.floor.v2f16(<2 x half>, metadata)
    define i16 @compute(<2 x i16> %bits, i1 %index) strictfp "denormal-fp-math"="ieee,dynamic" {
        %value = bitcast <2 x i16> %bits to <2 x half>
        %rounded = call <2 x half> @llvm.experimental.constrained.floor.v2f16(
            <2 x half> nofpclass(nsub) %value, metadata !"fpexcept.strict") strictfp
        %lane = extractelement <2 x half> %rounded, i1 %index
        %result = bitcast half %lane to i16
        ret i16 %result
    }'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(0x0001, 0x8001, 0) == 0
        assert machine.invoke(0xbf00, 0x8001, 0) == 0xc000
        assert machine.invoke(0x0001, 0x8000, 1) == 0x8000
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x0001, 0x8001, 1)

    # Raw entry bits carry no virtual pointer origins, so flushing has no extra effect.
    program = compile_ir(source, pointer_model='virtual')
    assert evaluate(program, (0x0001, 0x8000, 0)) == ((0,), set())


def test_constrained_half_floor_can_prove_sign_from_vector_bits(tmp_path):
    source = '''declare <2 x half> @llvm.experimental.constrained.floor.v2f16(<2 x half>, metadata)
    define <2 x i16> @compute(<2 x i16> %bits) strictfp "denormal-fp-math"="ieee,dynamic" {
        %magnitude = and <2 x i16> %bits, <i16 32767, i16 32767>
        %value = bitcast <2 x i16> %magnitude to <2 x half>
        %rounded = call <2 x half> @llvm.experimental.constrained.floor.v2f16(
            <2 x half> %value, metadata !"fpexcept.strict") strictfp
        %result = bitcast <2 x half> %rounded to <2 x i16>
        ret <2 x i16> %result
    }'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(0x8001, 0x0001) == (0, 0)
        assert machine.invoke(0xbe00, 0xc100) == (0x3c00, 0x4000)
        assert machine.invoke(0xfc00, 0x7c00) == (0x7c00, 0x7c00)


@pytest.mark.parametrize('operation', ['rint', 'lrint'])
def test_constrained_half_inexact_rounding_requires_both_subnormal_signs_excluded(operation, tmp_path):
    source = rounding_ir(operation, 16, integer_width=7 if operation=='lrint' else None,
                         attributes='strictfp "denormal-fp-math"="ieee,dynamic"',
                         rounding='round.upward', exceptions='fpexcept.strict')
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(source.replace('half %value,', 'half nofpclass(psub) %value,'))

    source = source.replace('half %value,', 'half nofpclass(sub) %value,')
    with font(tmp_path, source) as machine:
        assert machine.invoke(0x3e00) == (2 if operation=='lrint' else 0x4000)
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x8001)


def test_constrained_half_lrint_ignores_denormals_after_integer_conversion(tmp_path):
    source = '''target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare half @llvm.experimental.constrained.sitofp.f16.i32(i32, metadata, metadata)
    declare i12 @llvm.experimental.constrained.lrint.i12.f16(half, metadata, metadata)
    define i32 @compute(i32 %value) strictfp "denormal-fp-math"="ieee,dynamic" {
        %half = call half @llvm.experimental.constrained.sitofp.f16.i32(
            i32 %value, metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
        %integer = call i12 @llvm.experimental.constrained.lrint.i12.f16(
            half %half, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
        %flags = call i32 @fetestexcept(i32 -1)
        %high = shl i32 %flags, 16
        %low = zext i12 %integer to i32
        %result = or i32 %high, %low
        ret i32 %result
    }'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(2047) == 2047
        assert machine.invoke((-2049) & 0xffffffff) == 2048  # Cast rounds to -2048.
        assert machine.invoke(2048) == 0x10000
        assert machine.invoke(100000) == 0x10000  # Cast overflows to infinity.


@pytest.mark.parametrize('mode,tie', [('tonearest', 126), ('tonearestaway', 126), ('towardzero', 127)])
@pytest.mark.parametrize('width', [16, 32])
def test_constrained_integer_rounding_ignores_irrelevant_denormal_mode(mode, tie, width, tmp_path):
    attributes = 'strictfp "denormal-fp-math"="dynamic"'
    source = rounding_ir('lrint', width, integer_width=7, attributes=attributes, rounding=f'round.{mode}')
    with font(tmp_path, source) as machine:
        assert machine.invoke(1 << (width - 1) | 1) == 0
        assert machine.invoke(float_bits(-1.5, width)) == tie


@pytest.mark.parametrize('operation', ['lrint', 'llrint'])
@pytest.mark.parametrize('mode,negative_tie', [(None, 126), (0, 127), (1, 126), (4, 126)])
def test_constrained_half_round_dynamic_uses_current_mode_in_denormal_proof(operation, mode, negative_tie, tmp_path):
    source = rounding_ir(operation, 16, integer_width=7, rounding='round.dynamic',
                         attributes='strictfp "denormal-fp-math"="ieee,dynamic"')
    if mode is not None:
        source = 'declare void @llvm.set.rounding(i32)\n' + source.replace(
            '%value = bitcast', f'call void @llvm.set.rounding(i32 {mode})\n        %value = bitcast',
        )
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(0x0001) == 0
        assert machine.invoke(0x83ff) == 0
        assert machine.invoke(0xbe00) == negative_tie
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(source.replace('fpexcept.ignore', 'fpexcept.strict'))


def test_constrained_half_round_dynamic_accepts_inward_runtime_modes(tmp_path):
    source = 'declare void @llvm.set.rounding(i32)\n' + rounding_ir(
        'lrint', 16, integer_width=7, rounding='round.dynamic',
        attributes='strictfp "denormal-fp-math"="ieee,dynamic"',
    ).replace('%value = bitcast', '''%negative = icmp slt i16 %bits, 0
        %mode = select i1 %negative, i32 2, i32 3
        call void @llvm.set.rounding(i32 %mode)
        %value = bitcast''')
    with font(tmp_path, source) as machine:
        assert machine.invoke(0x0001) == 0
        assert machine.invoke(0x8001) == 0
        assert machine.invoke(0x3e00) == 1
        assert machine.invoke(0xbe00) == 127
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(source.replace('i32 2, i32 3', 'i32 3, i32 2'))


def test_constrained_half_nearbyint_dynamic_checks_positive_and_negative_subnormal_results(tmp_path):
    source = rounding_ir('nearbyint', 16, rounding='round.dynamic', exceptions='fpexcept.strict',
                         attributes='strictfp "denormal-fp-math"="ieee,dynamic"')
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(source)
    magnitude = source.replace('%value = bitcast i16 %bits to half', '''%positive = and i16 %bits, 32767
        %value = bitcast i16 %positive to half''')
    with font(tmp_path, magnitude) as machine:
        assert machine.invoke(0x0001) == 0
        assert machine.invoke(0x8001) == 0
        assert machine.invoke(0xc100) == 0x4000
    upward = 'declare void @llvm.set.rounding(i32)\n' + magnitude.replace(
        '%positive = and', 'call void @llvm.set.rounding(i32 2)\n        %positive = and',
    )
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(upward)


@pytest.mark.parametrize('rounding', ['round.upward', 'round.dynamic'])
def test_constrained_half_upward_i1_dynamic_denormal_returns_zero_for_overflow(rounding, tmp_path):
    source = rounding_ir('lrint', 16, integer_width=1, rounding=rounding,
                         attributes='strictfp "denormal-fp-math"="ieee,dynamic"')
    if rounding == 'round.dynamic':
        source = 'declare void @llvm.set.rounding(i32)\n' + source.replace(
            '%value = bitcast', 'call void @llvm.set.rounding(i32 2)\n        %value = bitcast',
        )
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0x0001) == 0
        assert machine.invoke(0x8001) == 0
        assert machine.invoke(0xbe00) == 1
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(source.replace('fpexcept.ignore', 'fpexcept.strict'))


@pytest.mark.parametrize('mode,expected', [('upward', 1), ('downward', 127)])
@pytest.mark.parametrize('width', [16, 32])
def test_constrained_directed_integer_rounding_uses_input_denormal_mode(mode, expected, width, tmp_path):
    attribute = 'denormal-fp-math' if width == 16 else 'denormal-fp-math-f32'
    raw = 1 if mode == 'upward' else 1 << (width - 1) | 1
    for input_mode in ('ieee', 'preserve-sign', 'positive-zero'):
        attributes = f'strictfp "{attribute}"="dynamic,{input_mode}"'
        source = rounding_ir('lrint', width, integer_width=7, attributes=attributes, rounding=f'round.{mode}')
        with font(tmp_path, source) as machine:
            assert machine.invoke(raw) == (expected if input_mode == 'ieee' else 0)


@pytest.mark.parametrize('name,mode_type,mode_argument', [
    ('floor', '', ''),
    ('rint', ', metadata', ', metadata !"round.downward"'),
])
@pytest.mark.parametrize('width', [16, 32])
def test_constrained_rounding_propagates_poison_per_lane(name, mode_type, mode_argument, width, tmp_path):
    typ = FLOATS[width][0]
    vector = f'<2 x {typ}>'
    intrinsic = f'llvm.experimental.constrained.{name}.v2f{width}'
    source = f'''declare {vector} @{intrinsic}({vector}, metadata{mode_type})
    define i{width} @compute(i32 %index) strictfp {{
        %r = call {vector} @{intrinsic}(
            {vector} <{typ} -0.5, {typ} poison>{mode_argument}, metadata !"fpexcept.ignore") strictfp
        %lane = extractelement {vector} %r, i32 %index
        %encoded = bitcast {typ} %lane to i{width}
        ret i{width} %encoded
    }}'''
    with font(tmp_path, bitcode(source) if width == 16 else source) as machine:
        assert machine.invoke(0) == float_bits(-1.0, width)
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


@pytest.mark.parametrize('width', [16, 32])
def test_constrained_directed_integer_rounding_preserves_poison(width, tmp_path):
    typ = FLOATS[width][0]
    intrinsic = f'llvm.experimental.constrained.lrint.i32.f{width}'
    source = f'''declare i32 @{intrinsic}({typ}, metadata, metadata)
    define i32 @compute() strictfp {{
        %r = call i32 @{intrinsic}(
            {typ} poison, metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
        ret i32 %r
    }}'''
    with font(tmp_path, source) as machine:
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke()


def test_constrained_half_rounding_checks_argument_and_return_classes_per_lane(tmp_path):
    source = '''declare <2 x half> @llvm.experimental.constrained.ceil.v2f16(<2 x half>, metadata)
    define i16 @compute(<2 x i16> %bits, i1 %index) strictfp "denormal-fp-math"="positive-zero" {
        %value = bitcast <2 x i16> %bits to <2 x half>
        %rounded = call nofpclass(nzero) <2 x half> @llvm.experimental.constrained.ceil.v2f16(
            <2 x half> nofpclass(nsub) %value, metadata !"fpexcept.ignore") strictfp
        %lane = extractelement <2 x half> %rounded, i1 %index
        %result = bitcast half %lane to i16
        ret i16 %result
    }'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0x3e00, 0x0001, 1) == 0
        # The negative subnormal is checked before input flushing. The
        # negative fraction is allowed as input and rounds to negative zero.
        for raw in (0x8001, 0xb400):
            assert machine.invoke(0x3e00, raw, 0) == 0x4000
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(0x3e00, raw, 1)


@pytest.mark.parametrize('flags,allowed,rejected', [
    ('nnan', (0xfc00,), (0x7e00, 0xfc01)),
    ('ninf', (0x7e00,), (0x7c00, 0xfc00)),
    ('nsz', (0x7e00, 0xfc00), ()),
])
def test_constrained_half_rounding_fast_math_per_lane(flags, allowed, rejected, tmp_path):
    source = f'''declare <2 x half> @llvm.experimental.constrained.nearbyint.v2f16(
        <2 x half>, metadata, metadata)
    define i16 @compute(<2 x i16> %bits, i1 %index) strictfp {{
        %value = bitcast <2 x i16> %bits to <2 x half>
        %rounded = call {flags} <2 x half> @llvm.experimental.constrained.nearbyint.v2f16(
            <2 x half> noundef %value,
            metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
        %lane = extractelement <2 x half> %rounded, i1 %index
        %result = bitcast half %lane to i16
        ret i16 %result
    }}'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(0x3e00, 0xb400, 1) == 0x8000
        for raw in allowed:
            assert machine.invoke(0x3e00, raw, 1) == raw
        for raw in rejected:
            assert machine.invoke(0x3e00, raw, 0) == 0x4000
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(0x3e00, raw, 1)


@pytest.mark.parametrize('noundef', ['', 'noundef'])
def test_constrained_half_integer_rounding_checks_argument_class(noundef):
    source = f'''declare i32 @llvm.experimental.constrained.lrint.i32.f16(half, metadata, metadata)
    define i32 @compute(i16 %bits, i1 %use) strictfp {{
        %value = bitcast i16 %bits to half
        %rounded = call i32 @llvm.experimental.constrained.lrint.i32.f16(
            half {noundef} nofpclass(nan) %value,
            metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
        %result = select i1 %use, i32 %rounded, i32 42
        ret i32 %result
    }}'''
    program = compile_ir(source)
    assert evaluate(program, (0x3e00, 1)) == ((2,), set())
    if noundef:
        assert evaluate(program, (0x7e00, 0))[1] == {'trap.undefined_behavior'}
    else:
        assert evaluate(program, (0x7e00, 0)) == ((42,), set())
        assert evaluate(program, (0x7e00, 1))[1] == {'trap.poison_result'}


@pytest.mark.parametrize('exceptions', ['ignore', 'strict', 'maytrap'])
def test_constrained_half_dynamic_rounding_proves_invariant_vector_literals(exceptions, tmp_path):
    source = f'''declare <6 x half> @llvm.experimental.constrained.rint.v6f16(<6 x half>, metadata, metadata)
    define i16 @compute(i32 %lane) strictfp "denormal-fp-math"="dynamic" {{
        %rounded = call <6 x half> @llvm.experimental.constrained.rint.v6f16(
            <6 x half> <half 0xH8000, half 0xHFBFF, half 0xH7C00, half 0xHFC00, half 0xHFE55, half poison>,
            metadata !"round.dynamic", metadata !"fpexcept.{exceptions}") strictfp
        %value = extractelement <6 x half> %rounded, i32 %lane
        %bits = bitcast half %value to i16
        ret i16 %bits
    }}'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.manifest['optimization_skipped']['reason'] == 'floating-bit-operations'
        assert 'floating_exception_status' not in machine.manifest
        for lane, expected in enumerate((0x8000, 0xfbff, 0x7c00, 0xfc00, 0x7e00)):
            assert machine.invoke(lane) == expected
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(5)
    if exceptions != 'ignore':
        static_denormals = source.replace('"denormal-fp-math"="dynamic"', '"denormal-fp-math"="ieee"')
        for nonintegral in ('0xH0001', '0xHB800', '0xH7C01'):
            program = compile_ir(static_denormals.replace('0xHFBFF', nonintegral))
            assert 'floating_exception_status' in program.metadata


@pytest.mark.parametrize('exceptions', ['strict', 'maytrap'])
def test_constrained_half_dynamic_rounding_after_floating_round(exceptions):
    source = f'''declare void @llvm.set.rounding(i32)
    declare <3 x half> @llvm.experimental.constrained.nearbyint.v3f16(<3 x half>, metadata, metadata)
    declare <3 x half> @llvm.experimental.constrained.rint.v3f16(<3 x half>, metadata, metadata)
    define <3 x i16> @compute(<3 x i16> %bits, i32 %mode) strictfp "denormal-fp-math"="ieee,dynamic" {{
        %non_subnormal = or <3 x i16> %bits, <i16 1024, i16 1024, i16 1024>
        %input = bitcast <3 x i16> %non_subnormal to <3 x half>
        call void @llvm.set.rounding(i32 %mode)
        %nearby = call <3 x half> @llvm.experimental.constrained.nearbyint.v3f16(
            <3 x half> %input, metadata !"round.dynamic", metadata !"fpexcept.ignore") strictfp
        call void @llvm.set.rounding(i32 4)
        %result = call <3 x half> @llvm.experimental.constrained.rint.v3f16(
            <3 x half> %nearby, metadata !"round.dynamic", metadata !"fpexcept.{exceptions}") strictfp
        %encoded = bitcast <3 x half> %result to <3 x i16>
        ret <3 x i16> %encoded
    }}'''
    program = compile_ir(bitcode(source), optimize=True)
    assert 'floating_exception_status' not in program.metadata
    assert evaluate(program, (0x3e00, 0xbe00, 0x7c01, 2)) == ((0x4000, 0xbc00, 0x7e00), set())
    assert evaluate(program, (0x3e00, 0xbe00, 0xfc00, 3)) == ((0x3c00, 0xc000, 0xfc00), set())


def test_constrained_half_rint_proves_exact_lanes_after_vector_routing():
    source = '''declare void @llvm.set.rounding(i32)
    declare <4 x half> @llvm.experimental.constrained.uitofp.v4f16.v4i16(<4 x i16>, metadata, metadata)
    declare <4 x half> @llvm.experimental.constrained.rint.v4f16(<4 x half>, metadata, metadata)
    define <4 x i16> @compute(<4 x i16> %bits, i32 %mode, i1 %index) strictfp "denormal-fp-math"="ieee,dynamic" {
        %cast = call <4 x half> @llvm.experimental.constrained.uitofp.v4f16.v4i16(
            <4 x i16> %bits, metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
        %unknown = bitcast <4 x i16> %bits to <4 x half>
        %selected = select <4 x i1> <i1 true, i1 false, i1 true, i1 poison>, <4 x half> %cast, <4 x half> %unknown
        %reordered = shufflevector <4 x half> %selected,
            <4 x half> <half 0xHFE55, half 0xH8000, half poison, half 0xH0001>, <4 x i32> <i32 2, i32 0, i32 4, i32 5>
        %first = extractelement <4 x half> %reordered, i1 %index
        %sign_reversed = fneg half %first
        %input = insertelement <4 x half> %reordered, half %sign_reversed, i32 1
        call void @llvm.set.rounding(i32 %mode)
        %rounded = call <4 x half> @llvm.experimental.constrained.rint.v4f16(
            <4 x half> %input, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
        %result = bitcast <4 x half> %rounded to <4 x i16>
        ret <4 x i16> %result
    }'''
    for ir in (source, bitcode(source)):
        program = compile_ir(ir)
        assert 'floating_exception_status' not in program.metadata
        for mode in range(5):
            assert evaluate(program, (65535, 1, 1024, 0, mode, 0)) == ((0x6400, 0xe400, 0x7e00, 0x8000), set())
            assert evaluate(program, (65535, 1, 1024, 0, mode, 1)) == ((0x6400, 0xfc00, 0x7e00, 0x8000), set())


def test_constrained_half_lrint_proves_only_reachable_vector_lanes_fit():
    source = '''declare void @llvm.set.rounding(i32)
    declare <4 x half> @llvm.experimental.constrained.uitofp.v4f16.v4i16(<4 x i16>, metadata, metadata)
    declare i8 @llvm.experimental.constrained.lrint.i8.f16(half, metadata, metadata)
    define i8 @compute(<4 x i16> %value, i32 %mode, i1 %index) strictfp "denormal-fp-math"="ieee,dynamic" {
        %limited = and <4 x i16> %value, <i16 127, i16 31, i16 65535, i16 65535>
        %cast = call <4 x half> @llvm.experimental.constrained.uitofp.v4f16.v4i16(
            <4 x i16> %limited, metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
        %input = extractelement <4 x half> %cast, i1 %index
        call void @llvm.set.rounding(i32 %mode)
        %result = call i8 @llvm.experimental.constrained.lrint.i8.f16(
            half %input, metadata !"round.dynamic", metadata !"fpexcept.maytrap") strictfp
        ret i8 %result
    }'''
    program = compile_ir(source)
    assert 'floating_exception_status' not in program.metadata
    assert evaluate(program, (255, 30, 65535, 65535, 3, 0)) == ((127,), set())
    assert evaluate(program, (255, 30, 65535, 65535, 4, 1)) == ((30,), set())

    wider = source.replace('i1 %index', 'i32 %index')
    program = compile_ir(wider)
    assert 'floating_exception_status' in program.metadata
    assert evaluate(program, (255, 30, 65535, 65535, 3, 4))[1] == {'trap.poison_result'}

    # Keeping the unrestricted lanes makes overflow observable, even
    # though all four possible half inputs remain integral or infinite.
    with_flags = 'target triple = "x86_64-unknown-linux-gnu"\ndeclare i32 @fetestexcept(i32)\n' + wider
    with_flags = with_flags.replace('define i8 @compute', 'define {i8, i32} @compute').replace(
        'ret i8 %result', '''%status = call i32 @fetestexcept(i32 -1)
        %rounded = insertvalue {i8, i32} poison, i8 %result, 0
        %both = insertvalue {i8, i32} %rounded, i32 %status, 1
        ret {i8, i32} %both''')
    program = compile_ir(with_flags)
    assert evaluate(program, (255, 30, 128, 65535, 3, 2)) == ((0, 1), set())
    assert evaluate(program, (255, 30, 65535, 65535, 3, 3)) == ((0, 1), set())
    assert evaluate(program, (255, 30, 65535, 65535, 3, 1)) == ((30, 0), set())


def test_constrained_half_integer_rounding_after_floating_round_retains_invalid():
    source = '''target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare half @llvm.experimental.constrained.trunc.f16(half, metadata)
    declare i17 @llvm.experimental.constrained.lrint.i17.f16(half, metadata, metadata)
    define {i17, i32} @compute(i16 %bits) strictfp "denormal-fp-math"="ieee,dynamic" {
        %non_subnormal = or i16 %bits, 1024
        %input = bitcast i16 %non_subnormal to half
        %truncated = call half @llvm.experimental.constrained.trunc.f16(
            half %input, metadata !"fpexcept.ignore") strictfp
        %result = call i17 @llvm.experimental.constrained.lrint.i17.f16(
            half %truncated, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
        %flags = call i32 @fetestexcept(i32 -1) strictfp
        %value = insertvalue {i17, i32} poison, i17 %result, 0
        %reported = insertvalue {i17, i32} %value, i32 %flags, 1
        ret {i17, i32} %reported
    }'''
    program = compile_ir(source)
    assert evaluate(program, (0x3e00,)) == ((1, 0), set())
    for invalid in (0x7c00, 0xfe55, 0x7c01):
        assert evaluate(program, (invalid,)) == ((0, 1), set())


@pytest.mark.parametrize('cast,cast_width', [('sitofp', 12), ('uitofp', 11)])
def test_constrained_half_dynamic_integer_rounding_checks_cast_range(cast, cast_width, tmp_path):
    source = f'''declare half @llvm.experimental.constrained.{cast}.f16.i{cast_width}(i{cast_width}, metadata, metadata)
    declare i12 @llvm.experimental.constrained.lrint.i12.f16(half, metadata, metadata)
    define i12 @compute(i{cast_width} %input) strictfp "denormal-fp-math"="dynamic" {{
        %exact = call half @llvm.experimental.constrained.{cast}.f16.i{cast_width}(
            i{cast_width} %input, metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
        %result = call i12 @llvm.experimental.constrained.lrint.i12.f16(
            half %exact, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
        ret i12 %result
    }}'''
    with font(tmp_path, source, optimize=True) as machine:
        for raw in (0, 1, 1023, 1024, 2047, (1 << cast_width) - 1):
            signed = raw - (1 << cast_width) if cast == 'sitofp' and raw >= 2048 else raw
            assert machine.invoke(raw) == signed & 4095
    narrow = source.replace('i12 @llvm.experimental.constrained.lrint.i12.',
                            'i11 @llvm.experimental.constrained.lrint.i11.')
    narrow = narrow.replace('define i12 @compute', 'define i11 @compute').replace('ret i12', 'ret i11')
    program = compile_ir(narrow)
    assert program.metadata['floating_exception_status'] == 'ieee-sticky-masked-v1'
    assert evaluate(program, (1023,)) == ((1023,), set())
    assert evaluate(program, (1024,)) == ((0,), set())


@pytest.mark.parametrize('producer', ['argument', 'load'])
@pytest.mark.parametrize('cast,extend,lower,operation', [
    ('sitofp', 'sext', -4096, 'lrint'), ('uitofp', 'zext', 0, 'llrint'),
])
def test_constrained_half_integer_rounding_proves_bounds_from_integer_ranges(
        producer, cast, extend, lower, operation):
    name = f'llvm.experimental.constrained.{operation}.i13.f16'
    if producer == 'argument':
        argument, code, metadata = f'range(i16 {lower}, 4095) ', '%input', ''
    else:
        argument, code, metadata = '', '%loaded', f'!0 = !{{i16 {lower}, i16 4095}}'
    load = ('%slot = alloca i16\n'
            '    store i16 %input, ptr %slot\n'
            '    %loaded = load i16, ptr %slot, !range !0') if producer == 'load' else ''
    conversion = f'llvm.experimental.constrained.{cast}.f16.i32'
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    declare half @{conversion}(i32, metadata, metadata)
    declare i13 @{name}(half, metadata, metadata)
    define i13 @compute(i16 {argument}%input) strictfp {{
        {load}
        %wide = {extend} i16 {code} to i32
        %value = call half @{conversion}(
            i32 %wide, metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
        %rounded = call i13 @{name}(
            half %value, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
        ret i13 %rounded
    }}
    {metadata}'''
    program = compile_ir(bitcode(source))
    assert 'floating_exception_status' not in program.metadata
    assert evaluate(program, (lower & 0xffff,)) == ((lower & 0x1fff,), set())
    assert evaluate(program, (4094,)) == ((4094,), set())

    # Integer 4095 converts to binary16 4096, which cannot fit signed i13.
    wider = source.replace('declare i13', 'declare i32 @fetestexcept(i32)\n    declare i13')
    wider = wider.replace('4095', '4096')
    wider = wider.replace('define i13 @compute', 'define i32 @compute').replace(
        'ret i13 %rounded', '%flags = call i32 @fetestexcept(i32 -1)\n        ret i32 %flags',
    )
    program = compile_ir(wider)
    assert evaluate(program, (4094,)) == ((0,), set())
    assert evaluate(program, (4095,)) == ((1,), set())
    if cast == 'uitofp':
        # A range spanning unsigned zero also permits the maximum i16.
        wrap = wider.replace('range(i16 0,', 'range(i16 -1,').replace('!{i16 0,', '!{i16 -1,')
        assert evaluate(compile_ir(wrap), (0xffff,)) == ((1,), set())


@pytest.mark.parametrize('cast,cast_width', [('sitofp', 16), ('uitofp', 15)])
def test_constrained_half_rounding_after_finite_integer_conversion(cast, cast_width, tmp_path):
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare void @llvm.set.rounding(i32)
    declare half @llvm.experimental.constrained.{cast}.f16.i{cast_width}(i{cast_width}, metadata, metadata)
    declare i17 @llvm.experimental.constrained.lrint.i17.f16(half, metadata, metadata)
    define i17 @compute(i{cast_width} %input, i1 %branch, i1 %choose, i32 %rounding) strictfp
        "denormal-fp-math"="ieee,dynamic" {{
    entry:
        br i1 %branch, label %convert, label %merge
    convert:
        %converted = call half @llvm.experimental.constrained.{cast}.f16.i{cast_width}(
            i{cast_width} %input, metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
        %selected = select i1 %choose, half %converted, half 0xH8000
        br label %merge
    merge:
        %operand = phi half [ %selected, %convert ], [ 0xHC000, %entry ]
        call void @llvm.set.rounding(i32 %rounding)
        %result = call i17 @llvm.experimental.constrained.lrint.i17.f16(
            half %operand, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
        ret i17 %result
    }}'''
    max_input, output_mask = (1 << 15) - 1, (1 << 17) - 1
    with font(tmp_path, source, optimize=True) as machine:
        assert 'floating_exception_status' not in machine.manifest
        for rounding in range(5):
            assert machine.invoke(max_input, 1, 1, rounding) == 32768
            assert machine.invoke(2049, 1, 1, rounding) == 2048
            assert machine.invoke(max_input, 1, 0, rounding) == 0
            assert machine.invoke(max_input, 0, 1, rounding) == (-2 & output_mask)
            if cast == 'sitofp':
                assert machine.invoke(max_input + 1, 1, 1, rounding) == (-32768 & output_mask)

    # The conversion can round the largest positive input to 32768. In
    # a signed i16 result that still raises invalid. It never raises inexact.
    narrow = source.replace('i17', 'i16')
    narrow = narrow.replace('declare void @llvm.set.rounding(i32)',
                            'declare void @llvm.set.rounding(i32)\n    declare i32 @fetestexcept(i32)')
    narrow = narrow.replace('define i16 @compute', 'define {i16, i32} @compute').replace(
        'ret i16 %result', '''%status = call i32 @fetestexcept(i32 -1)
        %first = insertvalue {i16, i32} poison, i16 %result, 0
        %reported = insertvalue {i16, i32} %first, i32 %status, 1
        ret {i16, i32} %reported''')
    program = compile_ir(narrow)
    assert evaluate(program, (max_input, 1, 1, 2)) == ((0, 1), set())
    assert evaluate(program, (2049, 1, 1, 3)) == ((2048, 0), set())

    # A fractional value on another edge must keep dynamic rounding and inexact.
    fractional = compile_ir(narrow.replace('0xHC000', '0xHBE00'))
    assert evaluate(fractional, (0, 0, 1, 0)) == ((65535, 32), set())
    assert evaluate(fractional, (0, 0, 1, 3)) == ((65534, 32), set())


@pytest.mark.parametrize('extension,input_width', [('zext', 12), ('sext', 13)])
def test_constrained_half_rounding_uses_extended_integer_bounds(extension, input_width):
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare void @llvm.set.rounding(i32)
    declare half @llvm.experimental.constrained.sitofp.f16.i32(i32, metadata, metadata)
    declare i14 @llvm.experimental.constrained.lrint.i14.f16(half, metadata, metadata)
    define i14 @compute(i{input_width} %input, i32 %mode) strictfp "denormal-fp-math"="ieee,dynamic" {{
        %extended = {extension} i{input_width} %input to i32
        %half = call half @llvm.experimental.constrained.sitofp.f16.i32(
            i32 %extended, metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
        call void @llvm.set.rounding(i32 %mode)
        %result = call i14 @llvm.experimental.constrained.lrint.i14.f16(
            half %half, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
        ret i14 %result
    }}'''
    program = compile_ir(source)
    assert 'floating_exception_status' not in program.metadata
    for mode in range(5):
        assert evaluate(program, (4095, mode)) == ((4096,), set())
        assert evaluate(program, (4094, mode)) == ((4094,), set())
        if extension == 'sext':
            assert evaluate(program, (4096, mode)) == ((12288,), set())

    narrow = source.replace('i14', 'i13').replace(
        'define i13 @compute', 'declare i32 @fetestexcept(i32)\n    define {i13, i32} @compute'
    ).replace('ret i13 %result', '''%flags = call i32 @fetestexcept(i32 -1)
        %value = insertvalue {i13, i32} poison, i13 %result, 0
        %reported = insertvalue {i13, i32} %value, i32 %flags, 1
        ret {i13, i32} %reported''')
    program = compile_ir(narrow)
    # Rounding the largest positive input up in the half cast makes the
    # integer result invalid. The signed minimum still fits.
    assert evaluate(program, (4095, 3)) == ((0, 1), set())
    assert evaluate(program, (4094, 2)) == ((4094, 0), set())
    if extension == 'sext':
        assert evaluate(program, (4096, 2)) == ((4096, 0), set())


@pytest.mark.parametrize('cast,signed_clamp', [('sitofp', True), ('sitofp', False), ('uitofp', False)])
def test_constrained_half_integer_rounding_proves_bounds_from_integer_clamps(cast, signed_clamp):
    upper = 'smin' if signed_clamp else 'umin'
    lower = ('%lower = call i16 @llvm.smax.i16(i16 -4096, i16 %input)'
             if signed_clamp else '')
    lower_value = '%lower' if signed_clamp else '%input'
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    declare i16 @llvm.smax.i16(i16, i16)
    declare i16 @llvm.{upper}.i16(i16, i16)
    declare half @llvm.experimental.constrained.{cast}.f16.i16(i16, metadata, metadata)
    declare i13 @llvm.experimental.constrained.lrint.i13.f16(half, metadata, metadata)
    define i13 @compute(i16 %input) strictfp "denormal-fp-math"="ieee,dynamic" {{
        {lower}
        %clamped = call i16 @llvm.{upper}.i16(i16 {lower_value}, i16 4094)
        %half = call half @llvm.experimental.constrained.{cast}.f16.i16(
            i16 %clamped, metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
        %rounded = call i13 @llvm.experimental.constrained.lrint.i13.f16(
            half %half, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
        ret i13 %rounded
    }}'''
    program = compile_ir(bitcode(source), optimize=True)
    assert 'floating_exception_status' not in program.metadata
    assert evaluate(program, (4093,)) == ((4092,), set())
    assert evaluate(program, (32767,)) == ((4094,), set())
    assert evaluate(program, (0x8000,)) == ((4096 if signed_clamp else 4094,), set())

    # A clamp one integer higher can round to positive 4096 in binary16.
    # That value cannot fit signed i13 and still raises invalid.
    wider = source.replace('4094', '4095').replace(
        'define i13 @compute', 'declare i32 @fetestexcept(i32)\n    define i32 @compute',
    ).replace(
        'ret i13 %rounded', '%flags = call i32 @fetestexcept(i32 -1)\n        ret i32 %flags',
    )
    program = compile_ir(wider, optimize=True)
    assert evaluate(program, (4094,)) == ((0,), set())
    assert evaluate(program, (4095,)) == ((1,), set())


def test_constrained_half_integer_rounding_proves_only_selected_clamped_lane():
    source = '''target triple = "x86_64-unknown-linux-gnu"
    declare <2 x i16> @llvm.umin.v2i16(<2 x i16>, <2 x i16>)
    declare <2 x half> @llvm.experimental.constrained.uitofp.v2f16.v2i16(<2 x i16>, metadata, metadata)
    declare i13 @llvm.experimental.constrained.llrint.i13.f16(half, metadata, metadata)
    define i13 @compute(<2 x i16> %input) strictfp {
        %clamped = call <2 x i16> @llvm.umin.v2i16(<2 x i16> %input, <2 x i16> <i16 4094, i16 4095>)
        %half = call <2 x half> @llvm.experimental.constrained.uitofp.v2f16.v2i16(
            <2 x i16> %clamped, metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
        %lane = extractelement <2 x half> %half, i32 0
        %rounded = call i13 @llvm.experimental.constrained.llrint.i13.f16(
            half %lane, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
        ret i13 %rounded
    }'''
    program = compile_ir(source)
    assert 'floating_exception_status' not in program.metadata
    assert evaluate(program, (32767, 4095)) == ((4094,), set())

    program = compile_ir(source.replace('%half, i32 0', '%half, i32 1'))
    assert 'floating_exception_status' in program.metadata
    assert evaluate(program, (32767, 4095)) == ((0,), set())


def test_constrained_half_rounding_scales_with_masked_integer_sources():
    count = 88
    arguments = ', '.join(f'i20 %input{index}' for index in range(count))
    source = [
        'declare void @llvm.set.rounding(i32)',
        'declare half @llvm.experimental.constrained.uitofp.f16.i20(i20, metadata, metadata)',
        'declare i17 @llvm.experimental.constrained.lrint.i17.f16(half, metadata, metadata)',
        f'define i17 @compute(i32 %mode, {arguments}) strictfp "denormal-fp-math"="ieee,dynamic" {{',
        'call void @llvm.set.rounding(i32 %mode)',
    ]
    total = '0'
    for index in range(count):
        source.extend((
            f'%bounded{index} = and i20 %input{index}, 65504',
            f'%half{index} = call half @llvm.experimental.constrained.uitofp.f16.i20(i20 %bounded{index}, '
            'metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp',
            f'%integer{index} = call i17 @llvm.experimental.constrained.lrint.i17.f16(half %half{index}, '
            'metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp',
            f'%total{index} = xor i17 {total}, %integer{index}',
        ))
        total = f'%total{index}'
    source.extend((f'ret i17 {total}', '}'))

    # The mask caps every source at the largest finite half. Proving that
    # makes the independent rounders fit the default gate budget.
    program = compile_ir('\n'.join(source))
    assert 'floating_exception_status' not in program.metadata
    args = (3,) + (0,) * (count - 3) + (65535, 32768, 1)
    assert evaluate(program, args) == ((65504 ^ 32768,), set())


@pytest.mark.parametrize('operation', ['floor', 'ceil', 'trunc', 'round', 'roundeven'])
@pytest.mark.parametrize('exceptions', ['strict', 'maytrap'])
def test_constrained_half_floating_rounding_reports_invalid_per_lane(operation, exceptions):
    name = f'llvm.experimental.constrained.{operation}.v3f16'
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare <3 x half> @{name}(<3 x half>, metadata)
    define {{<3 x i16>, i32}} @compute(<3 x i16> %bits, i1 %run) strictfp {{
    entry:
        br i1 %run, label %round, label %read
    round:
        %value = bitcast <3 x i16> %bits to <3 x half>
        %rounded = call <3 x half> @{name}(<3 x half> %value, metadata !"fpexcept.{exceptions}") strictfp
        %encoded = bitcast <3 x half> %rounded to <3 x i16>
        br label %read
    read:
        %result = phi <3 x i16> [ %encoded, %round ], [ %bits, %entry ]
        %flags = call i32 @fetestexcept(i32 -1)
        %combined = insertvalue {{<3 x i16>, i32}} poison, <3 x i16> %result, 0
        %out = insertvalue {{<3 x i16>, i32}} %combined, i32 %flags, 1
        ret {{<3 x i16>, i32}} %out
    }}'''
    program = compile_ir(bitcode(source), optimize=True)
    for raw in ((0x3e00, 0xb800, 0x8001), (0x3e00, 0xfc01, 0x7c00), (0xfe01, 0x8000, 0x4100)):
        values = (struct.unpack('>e', bits.to_bytes(2, 'big'))[0] for bits in raw)
        expected = tuple(reference(operation, bits, value, 16) for bits, value in zip(raw, values))
        invalid = int(raw[1] == 0xfc01)
        assert evaluate(program, (*raw, 1)) == ((*expected, invalid), set())
        assert evaluate(program, (*raw, 0)) == ((*raw, 0), set())


def integer_rounding_status_ir(operation, exceptions, *, width=16, rounding='round.dynamic', input_mode='ieee'):
    source = rounding_ir(operation, width, integer_width=7, rounding=rounding,
                         exceptions=f'fpexcept.{exceptions}',
                         attributes=f'strictfp "denormal-fp-math"="dynamic,{input_mode}"')
    return f'''target triple = "x86_64-unknown-linux-gnu"
    declare void @llvm.set.rounding(i32)
    declare i32 @fetestexcept(i32)
    {source.replace('@compute(', '@round_value(')}
    define {{i7, i32}} @compute(i{width} %bits, i32 %mode) strictfp {{
        call void @llvm.set.rounding(i32 %mode)
        %rounded = call i7 @round_value(i{width} %bits) strictfp
        %flags = call i32 @fetestexcept(i32 -1)
        %result = insertvalue {{i7, i32}} poison, i7 %rounded, 0
        %out = insertvalue {{i7, i32}} %result, i32 %flags, 1
        ret {{i7, i32}} %out
    }}'''


@pytest.mark.parametrize('operation', INTEGER_OPERATIONS)
@pytest.mark.parametrize('exceptions', ['strict', 'maytrap'])
@pytest.mark.parametrize('width,min_subnormal,snan', [
    (16, 2**-24, 0x7c01), (32, 2**-149, 0x7f800001), (64, 2**-1074, 0x7ff0000000000001),
])
def test_constrained_integer_rounding_reports_flags(operation, exceptions, width, min_subnormal, snan):
    source = integer_rounding_status_ir(operation, exceptions, width=width)
    program = compile_ir(bitcode(source), function='compute', optimize=True)
    has_rounding_mode = operation in MODE_OPERATIONS
    values = (-math.inf, -64.5, -64.0, -63.5, -2.5, -0.5, -0.0, 0.0, min_subnormal, 0.5, 1.5, 2.5,
              62.5, 63.0, 63.5, 64.0, math.inf, math.nan)
    inputs = [(float_bits(value, width), value) for value in values] + [(snan, math.nan)]
    for mode, policy in enumerate(('trunc', 'roundeven', 'ceil', 'floor', 'round')):
        if not has_rounding_mode:
            policy = 'round'
        for raw, value in inputs:
            rounded = reference(policy, raw, value, width)
            result = struct.unpack(FLOATS[width][1], rounded.to_bytes(width // 8, 'big'))[0]
            if not -64 <= result < 64:
                expected = 0, 1
            else:
                expected = int(result) & 127, 32 if has_rounding_mode and value != result else 0
            assert evaluate(program, (raw, mode)) == (expected, set()), (operation, mode, raw)


@pytest.mark.parametrize('input_mode,flags', [('ieee', 32), ('preserve-sign', 0), ('positive-zero', 0)])
@pytest.mark.parametrize('width', [16, 32, 64])
def test_constrained_integer_rounding_counts_unflushed_subnormals_as_inexact(input_mode, flags, width):
    source = integer_rounding_status_ir('lrint', 'strict', width=width,
                                        rounding='round.tonearest', input_mode=input_mode)
    program = compile_ir(source, function='compute')
    assert evaluate(program, (0x0001, 1)) == ((0, flags), set())
    assert evaluate(program, ((1 << (width - 1)) | 1, 1)) == ((0, flags), set())


def test_constrained_half_lrint_can_prove_no_subnormals_from_exponent_bits():
    source = integer_rounding_status_ir('lrint', 'strict', input_mode='dynamic').replace(
        '%value = bitcast i16 %bits to half',
        '%normal = or i16 %bits, 1024\n        %value = bitcast i16 %normal to half',
    )
    program = compile_ir(bitcode(source), function='compute', optimize=True)
    assert evaluate(program, (0x0001, 2)) == ((1, 32), set())
    assert evaluate(program, (0x8001, 3)) == ((127, 32), set())
    assert evaluate(program, (0x4000, 2)) == ((4, 0), set())
    assert evaluate(program, (0x7c00, 2)) == ((0, 1), set())


def test_constrained_half_lrint_branches_around_dynamic_subnormal_inputs(tmp_path):
    source = '''target triple = "x86_64-unknown-linux-gnu"
    declare i1 @llvm.is.fpclass.f16(half, i32)
    declare i8 @llvm.experimental.constrained.lrint.i8.f16(half, metadata, metadata)
    declare i32 @fetestexcept(i32)
    define {i8, i32} @compute(i16 %bits) strictfp "denormal-fp-math"="ieee,dynamic" {
    entry:
        %value = bitcast i16 %bits to half
        %subnormal = call i1 @llvm.is.fpclass.f16(half %value, i32 144)
        br i1 %subnormal, label %done, label %convert
    convert:
        %rounded = call i8 @llvm.experimental.constrained.lrint.i8.f16(
            half %value, metadata !"round.downward", metadata !"fpexcept.strict") strictfp
        br label %done
    done:
        %result = phi i8 [ 0, %entry ], [ %rounded, %convert ]
        %flags = call i32 @fetestexcept(i32 -1)
        %out = insertvalue {i8, i32} poison, i8 %result, 0
        %pair = insertvalue {i8, i32} %out, i32 %flags, 1
        ret {i8, i32} %pair
    }'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(0x0001) == (0, 0)
        assert machine.invoke(0x8001) == (0, 0)
        assert machine.invoke(0x3e00) == (1, 32)
        assert machine.invoke(0xbe00) == (254, 32)
        assert machine.invoke(0x7c01) == (0, 1)

    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(source.replace('br i1 %subnormal, label %done, label %convert',
                                  'br i1 %subnormal, label %convert, label %done'))


@pytest.mark.parametrize('exceptions', ['strict', 'maytrap'])
def test_constrained_half_lrint_dynamic_denormals_with_sticky_inexact(exceptions, tmp_path):
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    declare i32 @feraiseexcept(i32)
    declare i32 @feclearexcept(i32)
    declare i32 @fetestexcept(i32)
    declare i1 @llvm.is.fpclass.f16(half, i32)
    declare i16 @llvm.experimental.constrained.lrint.i16.f16(half, metadata, metadata)
    define {{i16, i32}} @compute(i16 %bits) strictfp "denormal-fp-math"="ieee,dynamic" {{
        %value = bitcast i16 %bits to half
        %subnormal = call i1 @llvm.is.fpclass.f16(half %value, i32 144)
        %preset = select i1 %subnormal, i32 32, i32 0
        call i32 @feraiseexcept(i32 %preset)
        %rounded = call i16 @llvm.experimental.constrained.lrint.i16.f16(
            half %value, metadata !"round.dynamic", metadata !"fpexcept.{exceptions}") strictfp
        %flags = call i32 @fetestexcept(i32 -1)
        %result = insertvalue {{i16, i32}} poison, i16 %rounded, 0
        %out = insertvalue {{i16, i32}} %result, i32 %flags, 1
        ret {{i16, i32}} %out
    }}'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(0x0001) == (0, 32)
        assert machine.invoke(0x8001) == (0, 32)
        assert machine.invoke(0x3c00) == (1, 0)
        assert machine.invoke(0x3e00) == (2, 32)
        assert machine.invoke(0x7c00) == (0, 1)
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(source.replace('%rounded = call', 'call i32 @feclearexcept(i32 32)\n        %rounded = call'))


@pytest.mark.parametrize('rounding', ['round.upward', 'round.dynamic'])
def test_constrained_half_upward_i1_respects_sticky_invalid_separately_from_inexact(rounding, tmp_path):
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    declare void @llvm.set.rounding(i32)
    declare i32 @feraiseexcept(i32)
    declare i32 @fetestexcept(i32)
    declare i1 @llvm.experimental.constrained.lrint.i1.f16(half, metadata, metadata)
    define {{i1, i32}} @compute(i16 %bits) strictfp "denormal-fp-math"="ieee,dynamic" {{
        call void @llvm.set.rounding(i32 2)
        call i32 @feraiseexcept(i32 1)
        %positive = and i16 %bits, 32767
        %value = bitcast i16 %positive to half
        %rounded = call i1 @llvm.experimental.constrained.lrint.i1.f16(
            half %value, metadata !"{rounding}", metadata !"fpexcept.strict") strictfp
        %flags = call i32 @fetestexcept(i32 -1)
        %result = insertvalue {{i1, i32}} poison, i1 %rounded, 0
        %out = insertvalue {{i1, i32}} %result, i32 %flags, 1
        ret {{i1, i32}} %out
    }}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0x0001) == (0, 1)
        assert machine.invoke(0x8001) == (0, 1)
        assert machine.invoke(0x3800) == (0, 1)
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(source.replace('@feraiseexcept(i32 1)', '@feraiseexcept(i32 32)'))


def test_constrained_half_rint_preserves_sticky_inexact_and_independent_invalid(tmp_path):
    source = '''target triple = "x86_64-unknown-linux-gnu"
    declare i32 @feraiseexcept(i32)
    declare i32 @fetestexcept(i32)
    declare <2 x half> @llvm.experimental.constrained.rint.v2f16(<2 x half>, metadata, metadata)
    define {<2 x i16>, i32} @compute(<2 x i16> %bits) strictfp "denormal-fp-math"="ieee,dynamic" {
        call i32 @feraiseexcept(i32 32)
        %positive = and <2 x i16> %bits, <i16 32767, i16 32767>
        %value = bitcast <2 x i16> %positive to <2 x half>
        %rounded = call <2 x half> @llvm.experimental.constrained.rint.v2f16(
            <2 x half> %value, metadata !"round.tonearest", metadata !"fpexcept.strict") strictfp
        %encoded = bitcast <2 x half> %rounded to <2 x i16>
        %flags = call i32 @fetestexcept(i32 -1)
        %result = insertvalue {<2 x i16>, i32} poison, <2 x i16> %encoded, 0
        %out = insertvalue {<2 x i16>, i32} %result, i32 %flags, 1
        ret {<2 x i16>, i32} %out
    }'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0x0001, 0x3e00) == (0, 0x4000, 32)
        assert machine.invoke(0x8001, 0x7c01) == (0, 0x7e00, 33)
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(source.replace('<i16 32767, i16 32767>', '<i16 -1, i16 32767>'))


def test_discarded_half_nearbyint_retains_invalid_status(tmp_path):
    source = '''target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare half @llvm.experimental.constrained.nearbyint.f16(half, metadata, metadata)
    define i32 @compute(i16 %bits) strictfp "denormal-fp-math"="ieee,dynamic" {
        %value = bitcast i16 %bits to half
        %rounded = call noundef half @llvm.experimental.constrained.nearbyint.f16(
            half %value, metadata !"round.tonearest", metadata !"fpexcept.strict") strictfp
        %flags = call i32 @fetestexcept(i32 -1)
        ret i32 %flags
    }'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0x8001) == 0
        assert machine.invoke(0x3e00) == 0
        assert machine.invoke(0x7c01) == 1

    # In positive-zero mode the input is flushed to +0. In IEEE mode it
    # rounds to -0, so the nofpclass and noundef result can trap.
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(source.replace('call noundef half', 'call noundef nofpclass(nzero) half'))


@pytest.mark.parametrize('operation,rounding,classes,insufficient,normal', [
    ('nearbyint', 'round.tonearest', 'zero', 'nzero', 0x4000),
    ('nearbyint', 'round.dynamic', 'zero nnorm', 'zero', 0x4000),
    ('floor', 'round.tonearest', 'zero nnorm', 'zero', 0x4000),
    ('ceil', 'round.tonearest', 'zero pnorm', 'zero', 0xc000),
])
def test_constrained_half_rounding_proves_poisoned_denormal_results(
        operation, rounding, classes, insufficient, normal, tmp_path):
    source = rounding_ir(operation, 16, rounding=rounding, exceptions='fpexcept.strict',
                         attributes='strictfp "denormal-fp-math"="ieee,dynamic"')
    source = source.replace('call half', f'call nofpclass({classes}) half')
    modes = [()]
    if rounding == 'round.dynamic':
        source = 'declare void @llvm.set.rounding(i32)\n' + source.replace(
            '@compute(i16 %bits)', '@compute(i16 %bits, i1 %downward)',
        ).replace('%value = bitcast', """%mode = select i1 %downward, i32 3, i32 1
        call void @llvm.set.rounding(i32 %mode)
        %value = bitcast""")
        modes = [(0,), (1,)]
    with font(tmp_path, source, pointer_model='virtual') as machine:
        for mode in modes:
            assert machine.invoke(normal, *mode) == normal
            for subnormal in (0x0001, 0x8001):
                with pytest.raises(WasmTrap, match='poison_result'):
                    machine.invoke(subnormal, *mode)
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(source.replace(f'nofpclass({classes})', f'nofpclass({insufficient})'))


@pytest.mark.parametrize('operation,rounding', [
    ('ceil', 'round.tonearest'),
    ('nearbyint', 'round.upward'),
    ('nearbyint', 'round.dynamic'),
    ('rint', 'round.upward'),
])
def test_constrained_half_rounding_proves_positive_subnormal_results_poisoned(operation, rounding, tmp_path):
    exceptions = 'fpexcept.ignore' if operation == 'rint' else 'fpexcept.strict'
    source = rounding_ir(operation, 16, rounding=rounding, exceptions=exceptions,
                         attributes='strictfp "denormal-fp-math"="ieee,dynamic"')
    source = source.replace('half %value,', 'half nofpclass(nsub) %value,')
    source = source.replace('call half', 'call noundef nofpclass(pzero pnorm) half')
    if rounding == 'round.dynamic':
        source = 'declare void @llvm.set.rounding(i32)\n' + source.replace(
            '%value = bitcast', 'call void @llvm.set.rounding(i32 2)\n        %value = bitcast',
        )
    with font(tmp_path, bitcode(source), pointer_model='virtual') as machine:
        assert machine.invoke(0xc000) == 0xc000
        with pytest.raises(WasmTrap, match='undefined_behavior'):
            machine.invoke(0x0001)
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(source.replace('nofpclass(pzero pnorm)', 'nofpclass(pzero)'))
    if operation == 'rint':
        strict = source.replace('fpexcept.ignore', 'fpexcept.strict')
        with pytest.raises(LLVMError, match='dynamic input denormal mode'):
            compile_ir(strict)
        sticky = '''target triple = "x86_64-unknown-linux-gnu"
        declare i32 @fesetexcept(i32)
        ''' + strict.replace('%value = bitcast', '''
        call i32 @fesetexcept(i32 32)
        %value = bitcast''')
        program = compile_ir(sticky)
        assert evaluate(program, (0xc000,)) == ((0xc000,), set())
        assert 'trap.undefined_behavior' in evaluate(program, (0x0001,))[1]


@pytest.mark.parametrize('operation,rounding', [
    ('nearbyint', 'round.tonearest'),
    ('nearbyint', 'round.towardzero'),
    ('nearbyint', 'round.dynamic'),
    ('trunc', 'round.tonearest'),
])
def test_constrained_half_nsz_rounding_ignores_dynamic_denormals(operation, rounding, tmp_path):
    source = rounding_ir(operation, 16, lanes=2, rounding=rounding, exceptions='fpexcept.strict',
                         attributes='strictfp "denormal-fp-math"="ieee,dynamic"')
    source = source.replace('call <2 x half>', 'call nsz <2 x half>')
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0x8001, 0x0001) == (0x8000, 0x0000)
        assert machine.invoke(0xc000, 0x3c00) == (0xc000, 0x3c00)
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(source.replace('call nsz', 'call'))


def test_constrained_half_nsz_rounding_checks_live_direction():
    source = 'declare void @llvm.set.rounding(i32)\n' + rounding_ir(
        'nearbyint', 16, rounding='round.dynamic', exceptions='fpexcept.strict',
        attributes='strictfp "denormal-fp-math"="ieee,dynamic"',
    ).replace('call half', 'call nsz half').replace('%value = bitcast', '''%negative = icmp slt i16 %bits, 0
        %mode = select i1 %negative, i32 2, i32 3
        call void @llvm.set.rounding(i32 %mode)
        %value = bitcast''')
    program = compile_ir(source)
    for bits, expected in ((0x0001, 0), (0x8001, 0x8000), (0x3e00, 0x3c00), (0xbe00, 0xbc00)):
        assert evaluate(program, (bits,)) == ((expected,), set())
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(source.replace('i32 2, i32 3', 'i32 3, i32 2'))


@pytest.mark.parametrize('operation,rounding,result_contract', [
    ('ceil', 'round.tonearest', ''),
    ('floor', 'round.tonearest', ''),
    ('nearbyint', 'round.downward', ''),
    ('nearbyint', 'round.upward', ''),
    ('rint', 'round.towardzero', ''),
    ('nearbyint', 'round.towardzero', 'noundef nofpclass(nzero) '),
])
def test_constrained_half_nsz_rounding_checks_observable_denormals(operation, rounding, result_contract):
    source = rounding_ir(operation, 16, rounding=rounding, exceptions='fpexcept.strict',
                         attributes='strictfp "denormal-fp-math"="ieee,dynamic"')
    source = source.replace('call half', f'call nsz {result_contract}half')
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(source)


def test_constrained_half_nsz_rounding_checks_virtual_origins():
    source = rounding_ir('nearbyint', 16, rounding='round.towardzero', exceptions='fpexcept.strict',
                         attributes='strictfp "denormal-fp-math"="ieee,dynamic"')
    source = source.replace('call half', 'call nsz half')
    program = compile_ir(source, pointer_model='virtual')
    assert evaluate(program, (0x8001,)) == ((0x8000,), set())
    source = source.replace('%value = bitcast i16 %bits to half', """
        %p = alloca i32
        %address = ptrtoint ptr %p to i16
        %origin_bits = and i16 %address, 0
        %subnormal = or i16 %origin_bits, %bits
        %value = bitcast i16 %subnormal to half""")
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(source, pointer_model='virtual')


def test_constrained_half_rounding_keeps_poisoned_lanes_independent(tmp_path):
    source = rounding_ir('nearbyint', 16, lanes=2, exceptions='fpexcept.strict',
                         attributes='strictfp "denormal-fp-math"="ieee,dynamic"')
    source = source.replace('define <2 x i16>', 'define i16')
    source = source.replace('call <2 x half>', 'call nofpclass(zero) <2 x half>')
    source = source.replace('ret <2 x i16> %encoded', """%lane = extractelement <2 x i16> %encoded, i32 0
        ret i16 %lane""")
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0x3e00, 0x8001) == 0x4000
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x8001, 0x3e00)
    program = compile_ir(source.replace('call nofpclass', 'call noundef nofpclass'))
    assert 'trap.undefined_behavior' in evaluate(program, (0x3e00, 0x8001))[1]


def test_constrained_half_poisoned_rounding_discards_origin_when_frozen(tmp_path):
    source = """
    declare half @llvm.experimental.constrained.nearbyint.f16(half, metadata, metadata)
    define i32 @compute(i1 %subnormal) strictfp "denormal-fp-math"="ieee,dynamic" {
        %p = alloca i32
        store i32 42, ptr %p
        %address = ptrtoint ptr %p to i16
        %origin_bits = and i16 %address, 0
        %magnitude = select i1 %subnormal, i16 1, i16 15360
        %bits = or i16 %origin_bits, %magnitude
        %value = bitcast i16 %bits to half
        %rounded = call nofpclass(zero) half @llvm.experimental.constrained.nearbyint.f16(
            half %value, metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
        %frozen = freeze half %rounded
        %payload = bitcast half %frozen to i16
        %wide = zext i16 %payload to i64
        %base_bits = and i64 %wide, 0
        %recovered = or i64 %base_bits, 4294967296
        %q = inttoptr i64 %recovered to ptr
        %result = load i32, ptr %q
        ret i32 %result
    }"""
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(0) == 42
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(1)


def test_constrained_half_rounding_preserves_denormal_status_and_return_traps():
    source = rounding_ir('rint', 16, exceptions='fpexcept.ignore',
                         attributes='strictfp "denormal-fp-math"="ieee,dynamic"')
    source = source.replace('call half', 'call noundef nofpclass(zero) half')
    program = compile_ir(source)
    assert evaluate(program, (0x3e00,)) == ((0x4000,), set())
    assert 'trap.undefined_behavior' in evaluate(program, (0x8001,))[1]
    observes_status = source.replace('fpexcept.ignore', 'fpexcept.strict').replace('noundef ', '')
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(observes_status)


@pytest.mark.parametrize('exceptions', ['fpexcept.ignore', 'fpexcept.maytrap', 'fpexcept.strict'])
def test_constrained_half_rint_checks_discarded_lanes_for_inexact(exceptions, tmp_path):
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    declare i32 @feraiseexcept(i32)
    declare i32 @fetestexcept(i32)
    declare <2 x half> @llvm.experimental.constrained.rint.v2f16(<2 x half>, metadata, metadata)
    define {{i16, i32}} @compute(<2 x i16> %bits) strictfp "denormal-fp-math"="ieee,dynamic" {{
        call i32 @feraiseexcept(i32 32)
        %non_subnormal = or <2 x i16> %bits, <i16 1024, i16 0>
        %value = bitcast <2 x i16> %non_subnormal to <2 x half>
        %rounded = call <2 x half> @llvm.experimental.constrained.rint.v2f16(
            <2 x half> %value, metadata !"round.tonearest", metadata !"{exceptions}") strictfp
        %lane = extractelement <2 x half> %rounded, i32 0
        %encoded = bitcast half %lane to i16
        %flags = call i32 @fetestexcept(i32 -1)
        %result = insertvalue {{i16, i32}} poison, i16 %encoded, 0
        %out = insertvalue {{i16, i32}} %result, i32 %flags, 1
        ret {{i16, i32}} %out
    }}'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0x3e00, 0x8001) == (0x4000, 32)
        assert machine.invoke(0x3e00, 0x7c01) == (0x4000, 32 if exceptions=='fpexcept.ignore' else 33)

    fresh_status = source.replace('call i32 @feraiseexcept(i32 32)', '')
    if exceptions=='fpexcept.ignore':
        with font(tmp_path, fresh_status) as machine:
            assert machine.invoke(0x3e00, 0x8001) == (0x4000, 0)
    else:
        with pytest.raises(LLVMError, match='dynamic input denormal mode'):
            compile_ir(fresh_status)
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(source.replace('half> %rounded, i32 0', 'half> %rounded, i32 1'))


def test_discarded_half_lrint_i1_checks_invalid_and_inexact_separately(tmp_path):
    source = '''target triple = "x86_64-unknown-linux-gnu"
    declare i32 @feraiseexcept(i32)
    declare i32 @fetestexcept(i32)
    declare void @llvm.set.rounding(i32)
    declare i1 @llvm.experimental.constrained.lrint.i1.f16(half, metadata, metadata)
    define i32 @compute(i16 %bits) strictfp "denormal-fp-math"="ieee,dynamic" {
        call i32 @feraiseexcept(i32 33)
        %negative = icmp slt i16 %bits, 0
        %mode = select i1 %negative, i32 3, i32 2
        call void @llvm.set.rounding(i32 %mode)
        %value = bitcast i16 %bits to half
        %rounded = call i1 @llvm.experimental.constrained.lrint.i1.f16(
            half %value, metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
        %flags = call i32 @fetestexcept(i32 -1)
        ret i32 %flags
    }'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0x0001) == 33
        assert machine.invoke(0x8001) == 33
    for raised in (1, 32):
        with pytest.raises(LLVMError, match='dynamic input denormal mode'):
            compile_ir(source.replace('@feraiseexcept(i32 33)', f'@feraiseexcept(i32 {raised})'))

    # Downward rounding yields -1 for a negative subnormal in IEEE mode
    # and zero after flushing. Its unused range-restricted result can poison.
    restricted = source.replace('fpexcept.strict', 'fpexcept.ignore').replace(
        '%rounded = call i1', '%rounded = call range(i1 0, 1) i1')
    with font(tmp_path, bitcode(restricted)) as machine:
        assert machine.invoke(0x8001) == 33
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(restricted.replace('call range(', 'call noundef range('))


@pytest.mark.parametrize('operation', ['lrint', 'lround'])
@pytest.mark.parametrize('mode', ['ieee', 'preserve-sign', 'positive-zero', 'dynamic'])
def test_constrained_half_integer_rounding_drops_origin_on_input_flush(operation, mode, tmp_path):
    controls = ', metadata, metadata' if operation == 'lrint' else ', metadata'
    rounding = ', metadata !"round.tonearest"' if operation == 'lrint' else ''
    name = f'llvm.experimental.constrained.{operation}.i64.f16'
    source = f'''declare i64 @{name}(half{controls})
    define i32 @compute(i32 %value, i1 %subnormal) strictfp "denormal-fp-math"="ieee,{mode}" {{
        %p = alloca i32
        store i32 %value, ptr %p
        %address = ptrtoint ptr %p to i64
        %cleared = and i64 %address, 0
        %low = trunc i64 %cleared to i16
        %magnitude = select i1 %subnormal, i16 1, i16 15360
        %bits = or i16 %low, %magnitude
        %input = bitcast i16 %bits to half
        %rounded = call i64 @{name}(half %input{rounding}, metadata !"fpexcept.ignore") strictfp
        %rounded_low = and i64 %rounded, 0
        %recovered = or i64 %rounded_low, 4294967296
        %q = inttoptr i64 %recovered to ptr
        %result = load i32, ptr %q
        ret i32 %result
    }}'''
    if mode == 'dynamic':
        with pytest.raises(LLVMError, match='dynamic input denormal mode'):
            compile_ir(source, pointer_model='virtual')
        source = source.replace(
            '%magnitude = select i1 %subnormal, i16 1, i16 15360\n        %bits = or i16 %low, %magnitude',
            '%normal = or i16 %low, 15360\n        %bits = select i1 %subnormal, i16 1, i16 %normal',
        )
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(42, 0) == 42
        if mode == 'ieee':
            assert machine.invoke(42, 1) == 42
        else:
            with pytest.raises(WasmTrap, match='invalid_memory'):
                machine.invoke(42, 1)


@pytest.mark.parametrize('floating,suffix', [('float', 'f32'), ('double', 'f64')])
def test_exact_integer_source_can_bypass_dynamic_input_denormals(floating, suffix):
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare {floating} @llvm.experimental.constrained.sitofp.{suffix}.i8(i8,metadata,metadata)
    declare i8 @llvm.experimental.constrained.lrint.i8.{suffix}({floating},metadata,metadata)
    define i32 @compute(i8 %input) strictfp "denormal-fp-math"="ieee,dynamic" {{
        %fp = call {floating} @llvm.experimental.constrained.sitofp.{suffix}.i8(
            i8 %input,metadata !"round.dynamic",metadata !"fpexcept.strict") strictfp
        %result = call i8 @llvm.experimental.constrained.lrint.i8.{suffix}(
            {floating} %fp,metadata !"round.dynamic",metadata !"fpexcept.strict") strictfp
        %flags = call i32 @fetestexcept(i32 -1)
        %bits = zext i8 %result to i32
        %high = shl i32 %flags,8
        %returned = or i32 %high,%bits
        ret i32 %returned
    }}'''
    program = compile_ir(source)
    for operand in (0, 1, 127, 128, 255):
        assert evaluate(program, (operand,)) == ((operand,), set())


@pytest.mark.parametrize('operation,kwargs,error', [
    ('lrint', dict(integer_width=32, rounding='round.downward', attributes='strictfp "denormal-fp-math"="ieee,dynamic"'),
     'dynamic input denormal mode'),
    ('round', dict(attributes='strictfp "denormal-fp-math"="ieee,dynamic"'), 'dynamic input denormal mode'),
])
@pytest.mark.parametrize('width', [16, 32])
def test_constrained_rounding_rejects_unsupported_environment(operation, kwargs, error, width):
    with pytest.raises(LLVMError, match=error):
        compile_ir(rounding_ir(operation, width, **kwargs))


@pytest.mark.parametrize('operation', INTEGER_OPERATIONS)
@pytest.mark.parametrize('width', [16, 32])
def test_constrained_integer_rounding_is_scalar_in_llvm_20(operation, width):
    with pytest.raises(LLVMError, match='Intrinsic does not support vectors'):
        compile_ir(rounding_ir(operation, width, lanes=2, integer_width=32))


@pytest.mark.parametrize('width,value,expected', [(1, -0.5, 1), (1, 0.5, 0), (128, -1.5, (2**64 - 2, 2**64 - 1))])
def test_constrained_half_rounding_at_integer_width_limits(width, value, expected, tmp_path):
    source = rounding_ir('lrint', 16, integer_width=width, rounding='round.tonearestaway')
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(float_bits(value, 16)) == expected


@pytest.mark.parametrize('width,inputs,expected', [
    # In-range values 32752, -32768 and 1.5 are XORed after rounding.
    (16, (0x77ff, 0xf800, 0x7800, 0xf801, 0x3e00, 0x7c00, 0xfe01), (32752 ^ 0x8000 ^ 2,)),
    (128, (0x7bff, 0xfbff, 0xc100, 0x7c00, 0xfe01), (62, 0)),
])
def test_constrained_half_integer_rounding_scales_to_independent_inputs(width, inputs, expected):
    name = f'llvm.experimental.constrained.lrint.i{width}.f16'
    count = 64
    arguments = ', '.join(f'i16 %bits{index}' for index in range(count))
    source = [f'declare i{width} @{name}(half, metadata, metadata)',
              f'define i{width} @compute({arguments}) strictfp {{']
    total = '0'
    for index in range(count):
        source.extend((
            f'%value{index} = bitcast i16 %bits{index} to half',
            f'%round{index} = call i{width} @{name}(half %value{index}, '
            'metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp',
            f'%total{index} = xor i{width} {total}, %round{index}',
        ))
        total = f'%total{index}'
    source.extend((f'ret i{width} {total}', '}'))
    # The full program fits the default gate budget even with independent inputs.
    program = compile_ir('\n'.join(source))
    args = (0,) * (count - len(inputs)) + inputs
    assert evaluate(program, args) == (expected, set())


def test_constrained_half_rounding_rejects_oversized_vectors():
    with pytest.raises(ResourceLimit, match='vector exceeds 16 lanes'):
        compile_ir(rounding_ir('round', 16, lanes=17))
