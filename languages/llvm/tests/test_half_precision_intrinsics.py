# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Static rounding and constrained widening for IEEE binary16."""

import math
import struct

import pytest

from test_bits_hints import bitcode
from test_directed_fptrunc import MODES
from test_floating_bits import payloads
from test_llvm import LLVMError, WasmTrap, compile_ir, font


FORMATS = {16: ('half', 'e'), 32: ('float', 'f'), 64: ('double', 'd')}
NARROW = ('fptrunc.round', 'experimental.constrained.fptrunc')
WIDEN = 'experimental.constrained.fpext'
MIDPOINTS = (2**-25, 3 * 2**-25, 2**-14 - 2**-25, 1 + 2**-11, 1 + 3 * 2**-11, 65520)


def pack(value, width):
    return int.from_bytes(struct.pack('>' + FORMATS[width][1], value), 'big')


def unpack(bits, width):
    return struct.unpack('>' + FORMATS[width][1], bits.to_bytes(width // 8, 'big'))[0]


def cast_source(op, before, after, *, mode='tonearest', lanes=0, attributes=''):
    constrained = op.startswith('experimental.')
    shape = f'v{lanes}' if lanes else ''
    name = f'llvm.{op}.{shape}f{after}.{shape}f{before}'
    source, target = FORMATS[before][0], FORMATS[after][0]
    source_bits, target_bits = f'i{before}', f'i{after}'
    if lanes:
        source, target, source_bits, target_bits = (
            f'<{lanes} x {typ}>' for typ in (source, target, source_bits, target_bits)
        )
    controls = []
    if before > after:
        controls.append(f'metadata !"round.{mode}"')
    if constrained:
        controls.append('metadata !"fpexcept.ignore"')
    declaration = ', metadata' * len(controls)
    controls = ', '.join(controls)
    strict = 'strictfp' if constrained else ''
    return name, f'''declare {target} @{name}({source}{declaration})
    define {target_bits} @compute({source_bits} %bits) {strict} {attributes} {{
        %input = bitcast {source_bits} %bits to {source}
        %cast = call {target} @{name}({source} %input, {controls}) {strict}
        %result = bitcast {target} %cast to {target_bits}
        ret {target_bits} %result
    }}'''


def reference_half(bits, width, mode):
    magnitude = abs(unpack(bits, width))
    sign = (bits >> (width - 1)) << 15
    if math.isnan(magnitude):
        return 0x7e00
    if math.isinf(magnitude):
        return sign | 0x7c00
    nearest = mode in ('tonearest', 'tonearestaway')
    away = mode == ('downward' if sign else 'upward')
    if magnitude >= 2**16:
        return sign | (0x7c00 if nearest or away else 0x7bff)

    # One unit in the local binary16 grid, including the fixed subnormal spacing.
    spacing = max(math.frexp(magnitude)[1] - 11, -24)
    scaled = math.ldexp(magnitude, -spacing)
    lower = math.floor(scaled)
    fraction = scaled - lower
    increment = away and fraction != 0
    if nearest:
        increment = fraction > 0.5 or (fraction == 0.5 and (mode == 'tonearestaway' or lower % 2 != 0))
    rounded = math.ldexp(lower + increment, spacing)
    return sign | (0x7c00 if rounded == 2**16 else pack(rounded, 16))


@pytest.mark.parametrize('op', NARROW)
@pytest.mark.parametrize('width', [32, 64])
@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('lanes', [0, 2])
def test_half_intrinsics_round_directly_in_harfbuzz(op, width, mode, lanes, tmp_path):
    name, source = cast_source(op, width, 16, mode=mode, lanes=lanes)
    positive = [pack(value, width) + offset for value in MIDPOINTS for offset in (-1, 0, 1)]
    inputs = payloads(width) + positive + [bits | (1 << (width - 1)) for bits in positive]
    with font(tmp_path, bitcode(source) if lanes else source, optimize=True) as machine:
        assert machine.manifest['floating_bit_intrinsics'] == [name]
        assert machine.manifest['optimization_skipped']['reason'] == 'floating-bit-operations'
        for offset in range(0, len(inputs), lanes or 1):
            args = tuple(inputs[(offset + lane) % len(inputs)] for lane in range(lanes or 1))
            expected = tuple(reference_half(bits, width, mode) for bits in args)
            assert machine.invoke(*args) == (expected if lanes else expected[0]), (op, mode, args)


@pytest.mark.parametrize('width', [32, 64])
@pytest.mark.parametrize('lanes', [0, 3])
def test_constrained_half_widening_preserves_finite_values(width, lanes, tmp_path):
    name, source = cast_source(WIDEN, 16, width, lanes=lanes)
    inputs = payloads(16)
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.manifest['floating_bit_intrinsics'] == [name]
        for offset in range(0, len(inputs), lanes or 1):
            args = tuple(inputs[(offset + lane) % len(inputs)] for lane in range(lanes or 1))
            values = tuple(unpack(bits, 16) for bits in args)
            expected = tuple(pack(math.nan if math.isnan(value) else value, width) for value in values)
            assert machine.invoke(*args) == (expected if lanes else expected[0])


@pytest.mark.parametrize('op', NARROW)
@pytest.mark.parametrize('width,general,f32,expected', [
    (32, 'ieee,positive-zero', 'dynamic,preserve-sign', (0x8000, 0x8001)),
    (32, 'positive-zero,ieee', 'ieee', (0, 0)),
    (64, 'preserve-sign,ieee', 'ieee,dynamic', (0x8000, 0x8000)),
    (64, 'ieee,positive-zero', 'dynamic', (0, 0x8001)),
])
def test_half_narrowing_uses_source_and_target_denormal_modes(op, width, general, f32, expected, tmp_path):
    attributes = f'"denormal-fp-math"="{general}" "denormal-fp-math-f32"="{f32}"'
    _, source = cast_source(op, width, 16, mode='downward', attributes=attributes)
    with font(tmp_path, source) as machine:
        assert machine.invoke((1 << (width - 1)) | 1) == expected[0]
        assert machine.invoke(pack(-2**-24, width)) == expected[1]
        assert machine.invoke(pack(-0.0, width)) == 0x8000


@pytest.mark.parametrize('width,general,f32,expected', [
    (32, 'dynamic,preserve-sign', 'ieee,dynamic', -0.0),
    (32, 'ieee', 'positive-zero,dynamic', -2**-24),
    (64, 'ieee,positive-zero', 'dynamic', 0.0),
    (64, 'ieee', 'positive-zero', -2**-24),
])
def test_half_widening_reads_generic_input_denormal_mode(width, general, f32, expected, tmp_path):
    attributes = f'"denormal-fp-math"="{general}" "denormal-fp-math-f32"="{f32}"'
    _, source = cast_source(WIDEN, 16, width, attributes=attributes)
    with font(tmp_path, source) as machine:
        assert machine.invoke(0x8001) == pack(expected, width)
        assert machine.invoke(0x8000) == pack(-0.0, width)


@pytest.mark.parametrize('op', NARROW)
def test_half_precision_intrinsics_keep_poison_lane_local(op, tmp_path):
    name = f'llvm.{op}.v2f16.v2f64'
    constrained = op.startswith('experimental.')
    declaration = ', metadata' if constrained else ''
    exception = ', metadata !"fpexcept.ignore"' if constrained else ''
    strict = 'strictfp' if constrained else ''
    # Use a separate strict function for widening so the ordinary form of
    # fptrunc.round can also be checked without strictfp.
    source = f'''declare <2 x half> @{name}(<2 x double>, metadata{declaration})
    declare <2 x float> @llvm.experimental.constrained.fpext.v2f32.v2f16(<2 x half>, metadata)
    define internal <2 x float> @widen(<2 x half> %bits) strictfp {{
        %result = call <2 x float> @llvm.experimental.constrained.fpext.v2f32.v2f16(
            <2 x half> %bits, metadata !"fpexcept.ignore") strictfp
        ret <2 x float> %result
    }}
    define i32 @compute(i64 %bits, i1 %lane) {strict} {{
        %number = bitcast i64 %bits to double
        %pair = insertelement <2 x double> poison, double %number, i32 0
        %rounded = call <2 x half> @{name}(<2 x double> %pair, metadata !"round.upward"{exception}) {strict}
        %wide = call <2 x float> @widen(<2 x half> %rounded) strictfp
        %selected = extractelement <2 x float> %wide, i1 %lane
        %result = bitcast float %selected to i32
        ret i32 %result
    }}'''
    with font(tmp_path, source, function='compute') as machine:
        assert machine.invoke(pack(1 + 2**-11, 64), 0) == pack(1 + 2**-10, 32)
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(pack(1 + 2**-11, 64), 1)


def test_fptrunc_round_to_half_rejects_dynamic_rounding():
    _, source = cast_source(NARROW[0], 64, 16, mode='dynamic')
    with pytest.raises(LLVMError, match='rounding mode'):
        compile_ir(source, optimize=True)


@pytest.mark.parametrize('behavior', ['maytrap', 'strict'])
def test_constrained_half_narrowing_uses_dynamic_rounding_and_reports_inexact(behavior, tmp_path):
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    declare void @llvm.set.rounding(i32)
    declare i32 @fetestexcept(i32)
    declare half @llvm.experimental.constrained.fptrunc.f16.f64(double, metadata, metadata)
    define {{i16, i32}} @compute(i64 %input, i32 %mode) strictfp {{
        call void @llvm.set.rounding(i32 %mode)
        %value = bitcast i64 %input to double
        %half = call half @llvm.experimental.constrained.fptrunc.f16.f64(
            double %value, metadata !"round.dynamic", metadata !"fpexcept.{behavior}") strictfp
        %bits = bitcast half %half to i16
        %status = call i32 @fetestexcept(i32 32)
        %first = insertvalue {{i16, i32}} poison, i16 %bits, 0
        %result = insertvalue {{i16, i32}} %first, i32 %status, 1
        ret {{i16, i32}} %result
    }}'''
    with font(tmp_path, source, optimize=True) as machine:
        midpoint = pack(1 + 2**-11, 64)
        assert machine.invoke(midpoint, 1) == (0x3c00, 32)
        assert machine.invoke(midpoint, 2) == (0x3c01, 32)
        assert machine.invoke(pack(1.0, 64), 2) == (0x3c00, 0)


@pytest.mark.parametrize('behavior', ['maytrap', 'strict'])
def test_constrained_half_widening_reports_invalid_for_signaling_nan(behavior, tmp_path):
    source = f'''target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare float @llvm.experimental.constrained.fpext.f32.f16(half, metadata)
    define i32 @compute(i16 %input) strictfp {{
        %value = bitcast i16 %input to half
        %widened = call float @llvm.experimental.constrained.fpext.f32.f16(
            half %value, metadata !"fpexcept.{behavior}") strictfp
        %status = call i32 @fetestexcept(i32 1)
        ret i32 %status
    }}'''
    with font(tmp_path, source, optimize=True) as machine:
        assert machine.invoke(0x7c01) == 1
        assert machine.invoke(0x7e01) == 0
        assert machine.invoke(0x3c00) == 0


@pytest.mark.parametrize('op,before,after,attributes,error', [
    (NARROW[0], 32, 16, '"denormal-fp-math"="dynamic,ieee"', 'output'),
    (NARROW[1], 32, 16, '"denormal-fp-math-f32"="ieee,dynamic"', 'input'),
    (WIDEN, 16, 32, '"denormal-fp-math"="ieee,dynamic"', 'input'),
    (WIDEN, 16, 32, '"denormal-fp-math-f32"="dynamic,ieee"', 'output'),
])
def test_half_precision_intrinsics_reject_dynamic_input_or_output(op, before, after, attributes, error):
    _, source = cast_source(op, before, after, attributes=attributes)
    with pytest.raises(LLVMError, match=rf'dynamic {error} denormal mode'):
        compile_ir(source, optimize=True)
