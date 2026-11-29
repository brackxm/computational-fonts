# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Exercise floating min/max overloads and their distinct NaN and zero rules."""

from itertools import product
import json
import math
import random
import struct

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, font
from build_examples import demo_options
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_vectors import native_vector


NATIVE_OPERATIONS = ('minimum', 'maximum', 'minnum', 'maxnum')
OPERATIONS = NATIVE_OPERATIONS + ('minimumnum', 'maximumnum')
FORMATS = {16: ('half', 'e', 0x7e00), 32: ('float', 'f', 0x7fc00000),
           64: ('double', 'd', 0x7ff8000000000000)}


def number(bits, width):
    return struct.unpack('>' + FORMATS[width][1], bits.to_bytes(width // 8, 'big'))[0]


def reference(operation, a, b, width):
    x, y = number(a, width), number(b, width)
    a_nan, b_nan = math.isnan(x), math.isnan(y)
    if a_nan or b_nan:
        if operation in ('minimum', 'maximum') or (a_nan and b_nan):
            return FORMATS[width][2]
        return b if a_nan else a
    if x == y == 0.0:
        return a | b if operation.startswith('min') else a & b
    if operation.startswith('min'):
        return a if x < y else b
    return a if x > y else b


def minmax_ir(width, operations):
    typ = FORMATS[width][0]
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


@pytest.mark.parametrize('width', [16, 32, 64])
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
        assert machine.manifest['floating_bit_intrinsics'] == sorted(f'llvm.{op}.f{width}' for op in OPERATIONS)
        for a, b in pairs:
            expected = tuple(reference(op, a, b, width) for op in OPERATIONS)
            assert machine.invoke(a, b) == expected, (hex(a), hex(b))
            x, y = number(a, width), number(b, width)
            # LLVM permits different NaN encodings and legacy signed-zero ties.
            if not (math.isnan(x) or math.isnan(y) or x == y == 0.0):
                assert native(a, b) == expected[:len(NATIVE_OPERATIONS)], (hex(a), hex(b))


@pytest.mark.parametrize('width,operation', [(16, op) for op in OPERATIONS] + [
    (32, 'minimumnum'), (64, 'minimumnum'),
])
def test_fixed_vector_minmax(width, operation, tmp_path):
    typ = FORMATS[width][0]
    ints, floats = f'<3 x i{width}>', f'<3 x {typ}>'
    name = f'llvm.{operation}.v3f{width}'
    source = f'''declare {floats} @{name}({floats}, {floats})
    define {ints} @compute({ints} %a, {ints} %b) {{
        %left = bitcast {ints} %a to {floats}
        %right = bitcast {ints} %b to {floats}
        %value = call {floats} @{name}({floats} %left, {floats} %right)
        %r = bitcast {floats} %value to {ints}
        ret {ints} %r
    }}'''
    snan, qnan = payloads(width)[7:9]
    negative_zero = 1 << (width - 1)
    left, right = (snan, 0, qnan), (1, negative_zero, snan)
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.manifest['floating_bit_intrinsics'] == [name]
        assert machine.invoke(*left, *right) == tuple(reference(operation, a, b, width)
                                                       for a, b in zip(left, right))


@pytest.mark.parametrize('width,one', [(16, 0x3c00), (64, 0x3ff0000000000000)])
@pytest.mark.parametrize('mode,result_low_bit,sign', [
    ('ieee', 1, True),
    ('preserve-sign', 0, True),
    ('ieee,positive-zero', 0, False),
    ('positive-zero,ieee', 0, False),
    ('preserve-sign,ieee', 0, True),
])
def test_minimum_flushes_only_subnormals(width, one, mode, result_low_bit, sign, tmp_path):
    typ = FORMATS[width][0]
    source = f'''declare {typ} @llvm.minimum.f{width}({typ}, {typ})
    define i{width} @compute(i{width} %a, i{width} %b)
      "denormal-fp-math"="{mode}" "denormal-fp-math-f32"="dynamic" {{
        %left = bitcast i{width} %a to {typ}
        %right = bitcast i{width} %b to {typ}
        %value = call {typ} @llvm.minimum.f{width}({typ} %left, {typ} %right)
        %r = bitcast {typ} %value to i{width}
        ret i{width} %r
    }}'''
    negative_zero = 1 << (width - 1)
    with font(tmp_path, source) as machine:
        assert machine.invoke(negative_zero | 1, one) == (negative_zero if sign else 0) | result_low_bit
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


@pytest.mark.parametrize('width,one', [(16, 0x3c00), (32, 0x3f800000)])
def test_minmax_poison_propagates_even_from_unselected_lane_operand(width, one, tmp_path):
    typ = FORMATS[width][0]
    vector = f'<2 x {typ}>'
    source = f'''declare {vector} @llvm.maxnum.v2f{width}({vector}, {vector})
    define i{width} @compute(i1 %lane) {{
        %v = call {vector} @llvm.maxnum.v2f{width}({vector} <{typ} 1.0, {typ} 1.0>,
                                                {vector} <{typ} 0.0, {typ} poison>)
        %x = extractelement {vector} %v, i1 %lane
        %r = bitcast {typ} %x to i{width}
        ret i{width} %r
    }}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == one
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


def test_half_maximum_number_preserves_only_selected_pointer_origin(tmp_path):
    source = '''declare half @llvm.maximumnum.f16(half, half)
    define i32 @compute(i16 %raw) {
        %base = alloca [3 x i32]
        %authorized = getelementptr [3 x i32], ptr %base, i32 0, i32 1
        %other = getelementptr [3 x i32], ptr %base, i32 0, i32 2
        store i32 42, ptr %authorized
        store i32 19, ptr %other
        %offset = ptrtoint ptr %authorized to i16
        %left = bitcast i16 %offset to half
        %right = bitcast i16 %raw to half
        %maximum = call half @llvm.maximumnum.f16(half %left, half %right)
        %bits = bitcast half %maximum to i16
        %relative = zext i16 %bits to i64
        %address = add i64 %relative, 4294967296
        %ptr = inttoptr i64 %address to ptr
        %r = load i32, ptr %ptr
        ret i32 %r
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(0) == 42
        assert machine.invoke(0xfc01) == 42
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(8)


@pytest.mark.parametrize('width', [16, 32])
@pytest.mark.parametrize('attributes,flags,call_attributes,error', [
    ('"denormal-fp-math"="ieee,dynamic"', '', '', 'dynamic input denormal mode'),
    ('"denormal-fp-math"="dynamic,ieee"', '', '', 'dynamic output denormal mode'),
    ('strictfp', '', '', 'strictfp'),
    ('', '', 'strictfp', 'strictfp'),
    ('', 'nnan ', '', 'fast-math'),
])
def test_minmax_rejects_unsupported_modes(width, attributes, flags, call_attributes, error):
    typ = FORMATS[width][0]
    source = f'''declare {typ} @llvm.minnum.f{width}({typ}, {typ})
    define i{width} @compute(i{width} %a) {attributes} {{
        %left = bitcast i{width} %a to {typ}
        %value = call {flags}{typ} @llvm.minnum.f{width}({typ} %left, {typ} 0.0) {call_attributes}
        %r = bitcast {typ} %value to i{width}
        ret i{width} %r
    }}'''
    with pytest.raises(LLVMError, match=error):
        compile_ir(source, optimize=True)


def test_clang_floating_minmax_bitcode(tmp_path):
    source = HERE / 'examples/clang-floating-minmax.bc'
    bundled = HERE / 'fonts/clang_floating_minmax.ttf'
    with font(tmp_path, source, function='floating_minmax', **demo_options(source.with_suffix('.ll').name)) as machine:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest == {**manifest, 'llvm_version': list(llvm.llvm_version_info)}
        assert machine.invoke(0, 0x8000000000000000, 0) == 0x8000000000000000
        assert machine.invoke(0, 0x8000000000000000, 1) == 0
        assert machine.invoke(0x7ff0000000000001, 1, 0) == 0x7ff8000000000000
        assert machine.invoke(0x7ff0000000000001, 1, 1) == 1
