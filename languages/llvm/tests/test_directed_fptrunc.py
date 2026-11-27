# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Static binary64-to-binary32 rounding through integer registers."""

import math
import random
import struct

import pytest

from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_convert import convert_ir, double_bits
from test_llvm import LLVMError, WasmTrap, compile_ir, font
from test_vectors import native_vector


MODES = ('tonearest', 'tonearestaway', 'upward', 'downward', 'towardzero')
MIDPOINTS = (
    1 + 2**-24, 1 + 3 * 2**-24, 2 - 2**-24,
    2**-150, 3 * 2**-150, 2**-126 - 2**-150, 2**128 - 2**103,
)
F32_INFINITY = 0x7f800000
F32_MAX = F32_INFINITY - 1


def trunc_ir(mode, attributes='', *, lanes=0, call_attributes=''):
    source, target = 'double', 'float'
    source_bits, target_bits = 'i64', 'i32'
    shape = ''
    if lanes:
        shape = f'v{lanes}'
        source, target, source_bits, target_bits = (
            f'<{lanes} x {typ}>' for typ in (source, target, source_bits, target_bits)
        )
    intrinsic = f'@llvm.fptrunc.round.{shape}f32.{shape}f64'
    return f'''declare {target} {intrinsic}({source}, metadata)
    define {target_bits} @compute({source_bits} %bits) {attributes} {{
        %value = bitcast {source_bits} %bits to {source}
        %rounded = call {target} {intrinsic}({source} %value, metadata !"{mode}") {call_attributes}
        %r = bitcast {target} %rounded to {target_bits}
        ret {target_bits} %r
    }}'''


def reference(bits, mode):
    value = abs(struct.unpack('>d', bits.to_bytes(8, 'big'))[0])
    sign = (bits >> 63) << 31
    if math.isnan(value):
        return 0x7fc00000
    if math.isinf(value):
        return sign | F32_INFINITY
    nearest = mode in ('tonearest', 'tonearestaway')
    away = mode == ('downward' if sign else 'upward')
    if value >= 2**128:
        return sign | (F32_INFINITY if nearest or away else F32_MAX)

    # The representable grid uses the binade's spacing down to the fixed
    # subnormal spacing. Scaling by a power of two keeps the tie exact.
    spacing = max(math.frexp(value)[1] - 24, -149)
    scaled = math.ldexp(value, -spacing)
    lower = math.floor(scaled)
    fraction = scaled - lower
    if nearest:
        increment = fraction > 0.5 or (fraction == 0.5 and (mode == 'tonearestaway' or lower % 2 != 0))
    else:
        increment = away and fraction != 0
    rounded = math.ldexp(lower + increment, spacing)
    magnitude = F32_INFINITY if rounded == 2**128 else int.from_bytes(struct.pack('>f', rounded), 'big')
    return sign | magnitude


def cases():
    rng = random.Random(5401)
    positive = [double_bits(x) + offset for x in MIDPOINTS for offset in (-1, 0, 1)]
    positive += [double_bits(x) for x in (2**-149, 2**-126, 1, 2**128 - 2**104, 2**128)]
    positive += [(exponent << 52) | rng.getrandbits(52) for exponent in range(873, 1151, 13)]
    return payloads(64) + positive + [x | (1 << 63) for x in positive]


@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('lanes', [0, 3])
def test_static_rounding_in_harfbuzz(mode, lanes, tmp_path):
    source = trunc_ir(f'round.{mode}', lanes=lanes)
    args = cases()
    with font(tmp_path, bitcode(source) if lanes else source, optimize=True) as machine:
        if lanes:
            for i in range(0, len(args), lanes):
                group = tuple(args[(i + lane) % len(args)] for lane in range(lanes))
                assert machine.invoke(*group) == tuple(reference(bits, mode) for bits in group)
        else:
            for bits in args:
                assert machine.invoke(bits) == reference(bits, mode), (mode, hex(bits))
        assert machine.manifest['optimization_skipped']['reason'] == 'floating-bit-operations'
        shape = f'v{lanes}' if lanes else ''
        assert machine.manifest['floating_bit_intrinsics'] == [f'llvm.fptrunc.round.{shape}f32.{shape}f64']


def test_tonearest_matches_native_fptrunc(tmp_path):
    with native_vector(tmp_path, convert_ir('fptrunc')) as native, font(
        tmp_path, trunc_ir('round.tonearest')
    ) as machine:
        for bits in cases():
            value = struct.unpack('>d', bits.to_bytes(8, 'big'))[0]
            expected = 0x7fc00000 if math.isnan(value) else native(bits)
            assert machine.invoke(bits) == expected


@pytest.mark.parametrize('general,f32,expected', [
    ('ieee', 'ieee', (0x80000001, 0x80000001)),
    ('dynamic,preserve-sign', 'ieee,dynamic', (0x80000000, 0x80000001)),
    ('ieee,positive-zero', 'ieee', (0, 0x80000001)),
    ('ieee', 'preserve-sign,dynamic', (0x80000000, 0x80000000)),
    ('ieee', 'positive-zero', (0, 0)),
])
def test_static_rounding_denormal_modes(general, f32, expected, tmp_path):
    attributes = f'"denormal-fp-math"="{general}" "denormal-fp-math-f32"="{f32}"'
    with font(tmp_path, trunc_ir('round.downward', attributes)) as machine:
        assert machine.invoke(0x8000000000000001) == expected[0]
        assert machine.invoke(double_bits(-2**-149)) == expected[1]
        assert machine.invoke(double_bits(-0.0)) == 0x80000000


def test_rounded_vector_poison_is_lane_local(tmp_path):
    source = '''declare <2 x float> @llvm.fptrunc.round.v2f32.v2f64(<2 x double>, metadata)
    define i32 @compute(i1 %lane) {
        %pair = call <2 x float> @llvm.fptrunc.round.v2f32.v2f64(
            <2 x double> <double 0x3FF0000010000000, double poison>, metadata !"round.upward")
        %f = extractelement <2 x float> %pair, i1 %lane
        %r = bitcast float %f to i32
        ret i32 %r
    }'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == 0x3f800001
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


def test_rounded_pointer_origin_is_retained_only_for_numeric_input(tmp_path):
    source = '''declare float @llvm.fptrunc.round.f32.f64(double, metadata)
    define i32 @compute(i32 %value, i1 %nan) {
        %p = alloca i32
        store i32 %value, ptr %p
        %address = ptrtoint ptr %p to i64
        %high = lshr i64 %address, 32
        %id = trunc i64 %high to i32
        %f = bitcast i32 %id to float
        %wide = fpext float %f to double
        %nan_bits = or i64 %high, 9218868437227405312
        %nan_value = bitcast i64 %nan_bits to double
        %input = select i1 %nan, double %nan_value, double %wide
        %roundtrip = call float @llvm.fptrunc.round.f32.f64(double %input, metadata !"round.upward")
        %recovered = bitcast float %roundtrip to i32
        %low = and i32 %recovered, 4194303
        %add_one = zext i1 %nan to i32
        %object = or i32 %low, %add_one
        %extended = zext i32 %object to i64
        %restored = shl i64 %extended, 32
        %ptr = inttoptr i64 %restored to ptr
        %r = load i32, ptr %ptr
        ret i32 %r
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(42, 0) == 42
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(42, 1)


@pytest.mark.parametrize('mode,attributes,call_attributes,error', [
    ('dynamic', '', '', 'rounding mode'),
    ('invalid', '', '', 'rounding mode'),
    ('upward', 'strictfp', '', 'strictfp'),
    ('upward', '', 'strictfp', 'strictfp'),
    ('upward', '"denormal-fp-math"="ieee,dynamic"', '', 'dynamic input denormal mode'),
    ('upward', '"denormal-fp-math-f32"="dynamic,ieee"', '', 'dynamic output denormal mode'),
])
def test_rounded_narrowing_rejects_unsupported_modes(mode, attributes, call_attributes, error):
    with pytest.raises(LLVMError, match=error):
        compile_ir(trunc_ir(f'round.{mode}', attributes, call_attributes=call_attributes), optimize=True)


def test_rounded_narrowing_requires_string_metadata():
    source = trunc_ir('round.upward').replace('!"round.upward"', '!0')
    with pytest.raises(LLVMError, match='operand should be a string'):
        compile_ir(source + '\n!0 = !{!"round.upward"}\n', optimize=True)
