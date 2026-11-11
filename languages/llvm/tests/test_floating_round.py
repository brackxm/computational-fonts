# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""IEEE integral rounding through scalar and fixed-vector LLVM intrinsics."""

import json
import math
import random
import struct

import pytest

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, font
from build_examples import demo_options
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_integer import FLOATS, float_bits
from test_vectors import native_vector


OPERATIONS = ('floor', 'ceil', 'trunc', 'round', 'roundeven', 'rint', 'nearbyint')


def rounding_ir(width, operations=OPERATIONS, *, attributes=''):
    typ = FLOATS[width][0]
    result = f'<{len(operations)} x i{width}>'
    lines = [f'declare {typ} @llvm.{op}.f{width}({typ})' for op in operations]
    lines.extend([
        f'define {result} @compute(i{width} %bits) {attributes} {{',
        f'%value = bitcast i{width} %bits to {typ}',
    ])
    previous = 'poison'
    for index, op in enumerate(operations):
        lines.extend([
            f'%f{index} = call {typ} @llvm.{op}.f{width}({typ} %value)',
            f'%i{index} = bitcast {typ} %f{index} to i{width}',
            f'%r{index} = insertelement {result} {previous}, i{width} %i{index}, i32 {index}',
        ])
        previous = f'%r{index}'
    return '\n'.join(lines + [f'ret {result} {previous}', '}'])


def reference(op, raw, value, width):
    if math.isnan(value):
        return 0x7fc00000 if width == 32 else 0x7ff8000000000000
    if math.isinf(value) or value.is_integer():
        return raw
    if op == 'floor':
        rounded = math.floor(value)
    elif op == 'ceil':
        rounded = math.ceil(value)
    elif op == 'trunc':
        rounded = math.trunc(value)
    elif op == 'round':
        fraction, whole = math.modf(abs(value))
        rounded = whole + int(fraction >= 0.5)
    else:
        rounded = round(value)
    return float_bits(math.copysign(abs(rounded), value), width)


@pytest.mark.parametrize('width', [32, 64])
def test_rounding_policies_against_reference_and_native(width, tmp_path):
    source = rounding_ir(width)
    fraction, bias = (23, 127) if width == 32 else (52, 1023)
    inputs = set(payloads(width))
    for value in (0.5, 1.0, 1.5, 2.0, 2.5, 3.5, 17.5, 2.0**fraction - 0.5, 2.0**fraction):
        for signed_value in (value, -value):
            raw = float_bits(signed_value, width)
            inputs.update((raw - 1, raw, raw + 1))
    rng = random.Random(196)
    inputs.update((exponent << fraction) | rng.getrandbits(fraction) | (rng.getrandbits(1) << (width - 1))
                  for exponent in range(bias - 2, bias + fraction + 2))
    with native_vector(tmp_path, source, link_flags=('-lm',)) as native, font(
        tmp_path, bitcode(source) if width == 64 else source, optimize=width == 64
    ) as machine:
        for raw in sorted(inputs):
            value = struct.unpack(FLOATS[width][1], raw.to_bytes(width // 8, 'big'))[0]
            expected = tuple(reference(op, raw, value, width) for op in OPERATIONS)
            assert machine.invoke(raw) == expected, hex(raw)
            if not math.isnan(value):
                assert native(raw) == expected, hex(raw)


def test_vector_rounding_preserves_signed_zero_and_ties(tmp_path):
    source = '''declare <3 x float> @llvm.roundeven.v3f32(<3 x float>)
    define <3 x i32> @compute(<3 x i32> %bits) {
        %value = bitcast <3 x i32> %bits to <3 x float>
        %rounded = call <3 x float> @llvm.roundeven.v3f32(<3 x float> %value)
        %r = bitcast <3 x float> %rounded to <3 x i32>
        ret <3 x i32> %r
    }'''
    args = tuple(float_bits(x, 32) for x in (-0.5, 1.5, 2.5))
    expected = (0x80000000, 0x40000000, 0x40000000)
    with native_vector(tmp_path, source, link_flags=('-lm',)) as native, font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(*args) == native(*args) == expected


@pytest.mark.parametrize('width,attributes,negative,positive', [
    (64, '"denormal-fp-math"="ieee"', (-1.0, -0.0), (0.0, 1.0)),
    (64, '"denormal-fp-math"="preserve-sign"', (-0.0, -0.0), (0.0, 0.0)),
    (64, '"denormal-fp-math"="ieee,positive-zero"', (0.0, 0.0), (0.0, 0.0)),
    (64, '"denormal-fp-math"="dynamic,ieee"', (-1.0, -0.0), (0.0, 1.0)),
    (32, '"denormal-fp-math"="preserve-sign" "denormal-fp-math-f32"="ieee"', (-1.0, -0.0), (0.0, 1.0)),
])
def test_rounding_uses_input_denormal_mode(width, attributes, negative, positive, tmp_path):
    source = rounding_ir(width, ('floor', 'ceil'), attributes=attributes)
    sign = 1 << (width - 1)
    with font(tmp_path, source) as machine:
        assert machine.invoke(sign | 1) == tuple(float_bits(x, width) for x in negative)
        assert machine.invoke(1) == tuple(float_bits(x, width) for x in positive)
        assert machine.invoke(sign) == (sign, sign)


def test_rounding_propagates_poison_per_lane(tmp_path):
    source = '''declare <2 x double> @llvm.floor.v2f64(<2 x double>)
    define i64 @compute(i1 %index) {
        %v = call <2 x double> @llvm.floor.v2f64(<2 x double> <double 0.5, double poison>)
        %value = extractelement <2 x double> %v, i1 %index
        %r = bitcast double %value to i64
        ret i64 %r
    }'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == 0
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


def test_rounding_keeps_numeric_origin_and_drops_nan_origin(tmp_path):
    source = '''declare double @llvm.floor.f64(double)
    define i32 @compute(i32 %value, i1 %nan) {
        %p = alloca i32
        store i32 %value, ptr %p
        %address = ptrtoint ptr %p to i64
        %f = uitofp i64 %address to double
        %bits = bitcast double %f to i64
        %nanbits = or i64 %bits, 9218868437227405313
        %encoded = select i1 %nan, i64 %nanbits, i64 %bits
        %input = bitcast i64 %encoded to double
        %rounded = call double @llvm.floor.f64(double %input)
        %normal = fptoui double %rounded to i64
        %result_bits = bitcast double %rounded to i64
        %cleared = and i64 %result_bits, 0
        %forged = or i64 %cleared, 4294967296
        %recovered = select i1 %nan, i64 %forged, i64 %normal
        %q = inttoptr i64 %recovered to ptr
        %r = load i32, ptr %q
        ret i32 %r
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(42, 0) == 42
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(42, 1)


@pytest.mark.parametrize('attributes,flags,call_attributes,error', [
    ('"denormal-fp-math"="ieee,dynamic"', '', '', 'dynamic input denormal mode'),
    ('strictfp', '', '', 'strictfp floating rounding'),
    ('', '', 'strictfp', 'strictfp'),
    ('', 'nnan ', '', 'fast-math'),
])
def test_unsupported_rounding_environment(attributes, flags, call_attributes, error):
    source = f'''declare double @llvm.nearbyint.f64(double)
    define i64 @compute(i64 %bits) {attributes} {{
        %value = bitcast i64 %bits to double
        %r = call {flags}double @llvm.nearbyint.f64(double %value) {call_attributes}
        %encoded = bitcast double %r to i64
        ret i64 %encoded
    }}'''
    with pytest.raises(LLVMError, match=error):
        compile_ir(source, optimize=True)


def test_clang_rounding_bitcode(tmp_path):
    source = HERE / 'examples/clang-floating-round.bc'
    bundled = HERE / 'fonts/clang_floating_round.ttf'
    options = demo_options(source.with_suffix('.ll').name)
    with font(tmp_path, source, function='floating_round', **options) as machine:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        assert machine.manifest == json.loads(bundled.with_suffix('.json').read_text())
        assert machine.invoke(float_bits(2.5, 64), 0) == float_bits(2.0, 64)
        assert machine.invoke(float_bits(2.5, 64), 1) == float_bits(3.0, 64)
        assert machine.invoke(float_bits(-0.5, 64), 0) == 0x8000000000000000
        assert machine.invoke(float_bits(-0.5, 64), 1) == float_bits(-1.0, 64)
