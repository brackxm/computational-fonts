# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""LLVM fixed-vector floating extrema against native and bitwise references."""

from functools import reduce
import json
import math
import random

import pytest

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, font
from build_examples import demo_options
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_integer import FLOATS, float_bits
from test_floating_minmax import number, reference
from test_vectors import native_vector


EXTREMA = {'fmin': 'minnum', 'fmax': 'maxnum', 'fminimum': 'minimum', 'fmaximum': 'maximum'}


def extrema_ir(width, lanes, operation, *, attributes='', flags='', call_attributes=''):
    typ = FLOATS[width][0]
    integers = f'<{lanes} x i{width}>'
    vector = f'<{lanes} x {typ}>'
    intrinsic = f'@llvm.vector.reduce.{operation}.v{lanes}f{width}'
    return f'''declare {typ} {intrinsic}({vector})
    define i{width} @compute({integers} %bits) {attributes} {{
        %values = bitcast {integers} %bits to {vector}
        %extreme = call {flags}{typ} {intrinsic}({vector} %values) {call_attributes}
        %result = bitcast {typ} %extreme to i{width}
        ret i{width} %result
    }}'''


@pytest.mark.parametrize('width', [32, 64])
@pytest.mark.parametrize('operation', EXTREMA)
def test_extrema_matches_native_and_ieee_reference(width, operation, tmp_path):
    source = extrema_ir(width, 3, operation)
    inputs = payloads(width)
    sign = 1 << (width - 1)
    rng = random.Random(290)
    cases = [(0, sign, sign), (sign, sign, 0)]
    for index, value in enumerate(inputs):
        cases.extend([(value, value, value), (0, value, inputs[-index - 1])])
    cases += [tuple(rng.getrandbits(width) for _ in range(3)) for _ in range(30)]
    with native_vector(tmp_path, source) as native, font(
        tmp_path, source if width == 32 else bitcode(source), optimize=width == 64
    ) as machine:
        assert machine.manifest['floating_bit_intrinsics'] == [f'llvm.vector.reduce.{operation}.v3f{width}']
        for bits in cases:
            expected = reduce(lambda a, b: reference(EXTREMA[operation], a, b, width), bits)
            assert machine.invoke(*bits) == expected, tuple(map(hex, bits))
            native_bits = native(*bits)
            if any(math.isnan(number(bits_value, width)) for bits_value in bits):
                # Some native targets quiet NaNs or choose a different payload.
                continue
            if operation in ('fmin', 'fmax') and expected & (sign - 1) == 0:
                assert native_bits & (sign - 1) == 0
            else:
                assert native_bits == expected


@pytest.mark.parametrize('width', [32, 64])
@pytest.mark.parametrize('operation', EXTREMA)
def test_extrema_singleton(width, operation, tmp_path):
    sign = 1 << (width - 1)
    snan = float_bits(float('inf'), width) | 1
    nan = float_bits(float('nan'), width)
    with font(tmp_path, extrema_ir(width, 1, operation)) as machine:
        assert machine.invoke(sign) == sign
        assert machine.invoke(sign | 1) == sign | 1
        assert machine.invoke(snan) == nan


@pytest.mark.parametrize('mode,expected', [('positive-zero,ieee', 0x80000000), ('ieee,positive-zero', 0)])
def test_extrema_flushes_inputs_and_only_the_final_output(mode, expected, tmp_path):
    source = extrema_ir(32, 3, 'fmaximum', attributes=f'"denormal-fp-math"="{mode}"')
    with font(tmp_path, source) as machine:
        assert machine.invoke(0x80000002, 0x80000001, 0x80000000) == expected
        assert machine.invoke(0x80000002, 0x80000001, 0x80000003) == 0


def test_extrema_applies_binary32_denormal_override(tmp_path):
    source = extrema_ir(32, 3, 'fmaximum', attributes='"denormal-fp-math"="positive-zero" "denormal-fp-math-f32"="ieee"')
    with font(tmp_path, source) as machine:
        assert machine.invoke(0x80000002, 0x80000001, 0x80000003) == 0x80000001


@pytest.mark.parametrize('operation', EXTREMA)
def test_extrema_propagates_unselected_poison(operation, tmp_path):
    source = f'''declare float @llvm.vector.reduce.{operation}.v3f32(<3 x float>)
    define i32 @compute(i1 %active) {{
        %v = call float @llvm.vector.reduce.{operation}.v3f32(<3 x float> <float 1.0, float poison, float -1.0>)
        %bits = bitcast float %v to i32
        %r = select i1 %active, i32 %bits, i32 11
        ret i32 %r
    }}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == 11
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


def test_extrema_preserves_only_the_winning_pointer_origin(tmp_path):
    source = '''declare double @llvm.vector.reduce.fminimum.v3f64(<3 x double>)
    define i32 @compute(i64 %raw) {
        %p = alloca [2 x i32]
        store i32 19, ptr %p
        %q = getelementptr [2 x i32], ptr %p, i32 0, i32 1
        store i32 42, ptr %q
        %address = ptrtoint ptr %q to i64
        %v0 = insertelement <3 x i64> <i64 9218868437227405312, i64 poison, i64 poison>, i64 %address, i32 1
        %v1 = insertelement <3 x i64> %v0, i64 %raw, i32 2
        %values = bitcast <3 x i64> %v1 to <3 x double>
        %extreme = call double @llvm.vector.reduce.fminimum.v3f64(<3 x double> %values)
        %bits = bitcast double %extreme to i64
        %ptr = inttoptr i64 %bits to ptr
        %r = load i32, ptr %ptr
        ret i32 %r
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke((1 << 32) + 8) == 42
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(1 << 32)


@pytest.mark.parametrize('attributes,flags,call_attributes,error', [
    ('"denormal-fp-math"="ieee,dynamic"', '', '', 'dynamic input denormal mode'),
    ('"denormal-fp-math"="dynamic,ieee"', '', '', 'dynamic output denormal mode'),
    ('strictfp', '', '', 'strictfp'),
    ('', '', 'strictfp', 'strictfp'),
    ('', 'nnan ', '', 'fast-math'),
])
def test_extrema_rejects_unsupported_environment(attributes, flags, call_attributes, error):
    source = extrema_ir(64, 3, 'fmin', attributes=attributes, flags=flags, call_attributes=call_attributes)
    with pytest.raises(LLVMError, match=error):
        compile_ir(source, optimize=True)


def test_extrema_builds_full_dynamic_sixteen_lane_binary64_font(tmp_path):
    with font(tmp_path, extrema_ir(64, 16, 'fmaximum')) as machine:
        values = tuple(float_bits(float(n), 64) for n in range(-4, 12))
        assert machine.invoke(*values) == values[-1]
        assert machine.invoke(*reversed(values)) == values[-1]


def test_clang_extrema_bitcode_reproduces_font(tmp_path):
    source = HERE / 'examples/clang-floating-reduce-extrema.bc'
    bundled = HERE / 'fonts/clang_floating_reduce_extrema.ttf'
    with font(tmp_path, source, function='floating_reduce_extrema', **demo_options(source.with_suffix('.ll').name)) as machine:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        assert machine.manifest == json.loads(bundled.with_suffix('.json').read_text())
        assert machine.invoke(0x3f800000, 0x7f800001, 0xbf800000, 1) == 0x3f800000
        assert machine.invoke(0x3f800000, 0x7f800001, 0xbf800000, 3) == 0x7fc00000
