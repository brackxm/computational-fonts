# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Exercise floating min/max overloads and their distinct NaN and zero rules."""

from itertools import product
import json
import math
import random
import struct

import pytest

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, font
from build_examples import demo_options
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_vectors import native_vector


NATIVE_OPERATIONS = ('minimum', 'maximum', 'minnum', 'maxnum')
OPERATIONS = NATIVE_OPERATIONS + ('minimumnum', 'maximumnum')


def number(bits, width):
    return struct.unpack('>f' if width == 32 else '>d', bits.to_bytes(width // 8, 'big'))[0]


def reference(operation, a, b, width):
    x, y = number(a, width), number(b, width)
    a_nan, b_nan = math.isnan(x), math.isnan(y)
    if a_nan or b_nan:
        if operation in ('minimum', 'maximum') or (a_nan and b_nan):
            return 0x7fc00000 if width == 32 else 0x7ff8000000000000
        return b if a_nan else a
    if x == y == 0.0:
        return a | b if operation.startswith('min') else a & b
    if operation.startswith('min'):
        return a if x < y else b
    return a if x > y else b


def minmax_ir(width, operations):
    typ = 'float' if width == 32 else 'double'
    source = [f'declare {typ} @llvm.{op}.f{width}({typ}, {typ})' for op in operations]
    vector = f'<{len(operations)} x i{width}>'
    source += [
        f'define {vector} @compute(i{width} %a, i{width} %b) {{',
        f'%left = bitcast i{width} %a to {typ}',
        f'%right = bitcast i{width} %b to {typ}',
    ]
    previous = 'poison'
    for index, operation in enumerate(operations):
        source += [
            f'%value{index} = call {typ} @llvm.{operation}.f{width}({typ} %left, {typ} %right)',
            f'%bits{index} = bitcast {typ} %value{index} to i{width}',
            f'%r{index} = insertelement {vector} {previous}, i{width} %bits{index}, i32 {index}',
        ]
        previous = f'%r{index}'
    return '\n'.join(source + [f'ret {vector} {previous}', '}'])


@pytest.mark.parametrize('width', [32, 64])
@pytest.mark.parametrize('binary', [False, True])
def test_scalar_minmax_against_reference(width, binary, tmp_path):
    source = minmax_ir(width, OPERATIONS)
    # LLVM 20's x86 codegen disagrees with the LangRef even for ordinary
    # operands to the newer numeric pair. Check that pair against the reference.
    native_source = minmax_ir(width, NATIVE_OPERATIONS)
    rng = random.Random(355)
    pairs = list(product(payloads(width), repeat=2))
    pairs += [(rng.getrandbits(width), rng.getrandbits(width)) for _ in range(24)]
    with native_vector(tmp_path, native_source) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=binary
    ) as machine:
        for a, b in pairs:
            expected = tuple(reference(op, a, b, width) for op in OPERATIONS)
            assert machine.invoke(a, b) == expected, (hex(a), hex(b))
            x, y = number(a, width), number(b, width)
            # LLVM permits different NaN encodings and legacy signed-zero ties.
            if not (math.isnan(x) or math.isnan(y) or x == y == 0.0):
                assert native(a, b) == expected[:len(NATIVE_OPERATIONS)], (hex(a), hex(b))


@pytest.mark.parametrize('width,typ', [(32, 'float'), (64, 'double')])
def test_fixed_vector_minimum_number(width, typ, tmp_path):
    ints, floats = f'<3 x i{width}>', f'<3 x {typ}>'
    operation = f'llvm.minimumnum.v3f{width}'
    source = f'''declare {floats} @{operation}({floats}, {floats})
    define {ints} @compute({ints} %a, {ints} %b) {{
        %left = bitcast {ints} %a to {floats}
        %right = bitcast {ints} %b to {floats}
        %value = call {floats} @{operation}({floats} %left, {floats} %right)
        %r = bitcast {floats} %value to {ints}
        ret {ints} %r
    }}'''
    snan, qnan = payloads(width)[7:9]
    negative_zero = 1 << (width - 1)
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(snan, 0, qnan, 1, negative_zero, snan) == (
            1, negative_zero, qnan
        )


@pytest.mark.parametrize('mode,negative_subnormal_result', [
    ('ieee', 0x8000000000000001),
    ('preserve-sign', 0x8000000000000000),
    ('ieee,positive-zero', 0),
    ('positive-zero,ieee', 0),
    ('preserve-sign,ieee', 0x8000000000000000),
])
def test_minimum_flushes_only_subnormals(mode, negative_subnormal_result, tmp_path):
    source = f'''declare double @llvm.minimum.f64(double, double)
    define i64 @compute(i64 %a, i64 %b) "denormal-fp-math"="{mode}" {{
        %left = bitcast i64 %a to double
        %right = bitcast i64 %b to double
        %value = call double @llvm.minimum.f64(double %left, double %right)
        %r = bitcast double %value to i64
        ret i64 %r
    }}'''
    one, negative_zero = 0x3ff0000000000000, 0x8000000000000000
    with font(tmp_path, source) as machine:
        assert machine.invoke(0x8000000000000001, one) == negative_subnormal_result
        assert machine.invoke(negative_zero, one) == negative_zero


def test_float_denormal_override_applies_to_vector_lanes(tmp_path):
    source = '''declare <2 x float> @llvm.maximum.v2f32(<2 x float>, <2 x float>)
    define i64 @compute(i64 %a) "denormal-fp-math"="positive-zero" "denormal-fp-math-f32"="ieee" {
        %left = bitcast i64 %a to <2 x float>
        %value = call <2 x float> @llvm.maximum.v2f32(<2 x float> %left, <2 x float> zeroinitializer)
        %r = bitcast <2 x float> %value to i64
        ret i64 %r
    }'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0x8000000100000001) == 1


def test_minmax_poison_propagates_even_from_unselected_lane_operand(tmp_path):
    source = '''declare <2 x float> @llvm.maxnum.v2f32(<2 x float>, <2 x float>)
    define i32 @compute(i1 %lane) {
        %v = call <2 x float> @llvm.maxnum.v2f32(<2 x float> <float 1.0, float 1.0>,
                                                <2 x float> <float 0.0, float poison>)
        %x = extractelement <2 x float> %v, i1 %lane
        %r = bitcast float %x to i32
        ret i32 %r
    }'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == 0x3f800000
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


def test_minmax_preserves_only_selected_pointer_origins(tmp_path):
    source = '''declare double @llvm.minimum.f64(double, double)
    define i32 @compute(i64 %raw) {
        %p = alloca [2 x i32]
        store i32 19, ptr %p
        %q = getelementptr [2 x i32], ptr %p, i32 0, i32 1
        store i32 42, ptr %q
        %address = ptrtoint ptr %q to i64
        %left = bitcast i64 %address to double
        %right = bitcast i64 %raw to double
        %value = call double @llvm.minimum.f64(double %left, double %right)
        %bits = bitcast double %value to i64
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
def test_minmax_rejects_unsupported_modes(attributes, flags, call_attributes, error):
    source = f'''declare float @llvm.minnum.f32(float, float)
    define i32 @compute(i32 %a) {attributes} {{
        %left = bitcast i32 %a to float
        %value = call {flags}float @llvm.minnum.f32(float %left, float 0.0) {call_attributes}
        %r = bitcast float %value to i32
        ret i32 %r
    }}'''
    with pytest.raises(LLVMError, match=error):
        compile_ir(source, optimize=True)


def test_clang_floating_minmax_bitcode(tmp_path):
    source = HERE / 'examples/clang-floating-minmax.bc'
    bundled = HERE / 'fonts/clang_floating_minmax.ttf'
    with font(tmp_path, source, function='floating_minmax', **demo_options(source.with_suffix('.ll').name)) as machine:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        assert machine.manifest == json.loads(bundled.with_suffix('.json').read_text())
        assert machine.invoke(0, 0x8000000000000000, 0) == 0x8000000000000000
        assert machine.invoke(0, 0x8000000000000000, 1) == 0
        assert machine.invoke(0x7ff0000000000001, 1, 0) == 0x7ff8000000000000
        assert machine.invoke(0x7ff0000000000001, 1, 1) == 1
