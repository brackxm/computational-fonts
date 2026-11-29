# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""LLVM fixed-vector floating extrema against native and bitwise references."""

from functools import reduce
import json
import math
import random

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, evaluate, font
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


@pytest.mark.parametrize('width,binary', [(16, False), (16, True), (32, False), (64, True)])
@pytest.mark.parametrize('operation', EXTREMA)
def test_extrema_matches_native_and_ieee_reference(width, binary, operation, tmp_path):
    source = extrema_ir(width, 3, operation)
    inputs = payloads(width)
    sign = 1 << (width - 1)
    rng = random.Random(290)
    cases = [(0, sign, sign), (sign, sign, 0)]
    for index, value in enumerate(inputs):
        cases.extend([(value, value, value), (0, value, inputs[-index - 1])])
    cases += [tuple(rng.getrandbits(width) for _ in range(3)) for _ in range(30)]
    with native_vector(tmp_path, source) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=binary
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


@pytest.mark.parametrize('width', [16, 32, 64])
@pytest.mark.parametrize('operation', EXTREMA)
def test_extrema_singleton(width, operation, tmp_path):
    sign = 1 << (width - 1)
    snan = float_bits(float('inf'), width) | 1
    nan = float_bits(float('nan'), width)
    with font(tmp_path, extrema_ir(width, 1, operation)) as machine:
        assert machine.invoke(sign) == sign
        assert machine.invoke(sign | 1) == sign | 1
        assert machine.invoke(snan) == nan


@pytest.mark.parametrize('width', [16, 32])
@pytest.mark.parametrize('mode,negative_zero', [('positive-zero,ieee', True), ('ieee,positive-zero', False)])
def test_extrema_flushes_inputs_and_only_the_final_output(width, mode, negative_zero, tmp_path):
    sign = 1 << (width - 1)
    source = extrema_ir(width, 3, 'fmaximum', attributes=f'"denormal-fp-math"="{mode}"')
    with font(tmp_path, source) as machine:
        assert machine.invoke(sign | 2, sign | 1, sign) == (sign if negative_zero else 0)
        assert machine.invoke(sign | 2, sign | 1, sign | 3) == 0


def test_extrema_applies_binary32_denormal_override(tmp_path):
    source = extrema_ir(32, 3, 'fmaximum', attributes='"denormal-fp-math"="positive-zero" "denormal-fp-math-f32"="ieee"')
    with font(tmp_path, source) as machine:
        assert machine.invoke(0x80000002, 0x80000001, 0x80000003) == 0x80000001


def test_half_extrema_use_generic_denormal_mode(tmp_path):
    attributes = '"denormal-fp-math"="preserve-sign" "denormal-fp-math-f32"="ieee"'
    source = extrema_ir(16, 3, 'fmaximum', attributes=attributes)
    with font(tmp_path, source) as machine:
        assert machine.invoke(0x8002, 0x8001, 0x8003) == 0x8000


@pytest.mark.parametrize('width', [16, 32])
@pytest.mark.parametrize('operation', EXTREMA)
def test_extrema_propagates_unselected_poison(width, operation, tmp_path):
    typ = FLOATS[width][0]
    intrinsic = f'@llvm.vector.reduce.{operation}.v3f{width}'
    source = f'''declare {typ} {intrinsic}(<3 x {typ}>)
    define i{width} @compute(i1 %active) {{
        %v = call {typ} {intrinsic}(<3 x {typ}> <{typ} 1.0, {typ} poison, {typ} -1.0>)
        %bits = bitcast {typ} %v to i{width}
        %r = select i1 %active, i{width} %bits, i{width} 11
        ret i{width} %r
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


def test_half_extrema_preserves_only_the_winning_pointer_origin(tmp_path):
    source = '''declare half @llvm.vector.reduce.fminimum.v3f16(<3 x half>)
    define i32 @compute(i16 %raw) {
        %p = alloca [3 x i32]
        store i32 19, ptr %p
        %q = getelementptr [3 x i32], ptr %p, i32 0, i32 1
        store i32 42, ptr %q
        %offset = ptrtoint ptr %q to i16
        %v0 = insertelement <3 x i16> <i16 31744, i16 poison, i16 poison>, i16 %offset, i32 1
        %v1 = insertelement <3 x i16> %v0, i16 %raw, i32 2
        %values = bitcast <3 x i16> %v1 to <3 x half>
        %extreme = call half @llvm.vector.reduce.fminimum.v3f16(<3 x half> %values)
        %bits = bitcast half %extreme to i16
        %relative = zext i16 %bits to i64
        %address = add i64 %relative, 4294967296
        %ptr = inttoptr i64 %address to ptr
        %r = load i32, ptr %ptr
        ret i32 %r
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(8) == 42
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(0)


@pytest.mark.parametrize('width', [16, 64])
@pytest.mark.parametrize('attributes,flags,call_attributes,error', [
    ('"denormal-fp-math"="ieee,dynamic"', '', '', 'dynamic input denormal mode'),
    ('"denormal-fp-math"="dynamic,ieee"', '', '', 'dynamic output denormal mode'),
    ('strictfp', '', '', 'strictfp'),
    ('', '', 'strictfp', 'strictfp'),
    ('', 'nnan ', '', 'fast-math'),
])
def test_extrema_rejects_unsupported_environment(width, attributes, flags, call_attributes, error):
    source = extrema_ir(width, 3, 'fmin', attributes=attributes, flags=flags, call_attributes=call_attributes)
    with pytest.raises(LLVMError, match=error):
        compile_ir(source, optimize=True)


@pytest.mark.parametrize('operation,start,lanes,expected', [
    ('fadd', 0x0401, (0x8400,0x0001), 0x0002),
    ('fmul', 0x0400, (0x3800,0x4000), 0x0400),
])
def test_half_ordered_reductions_preserve_subnormal_intermediates(operation,start,lanes,expected):
    intrinsic = f'@llvm.vector.reduce.{operation}.v2f16'
    source = f'''declare half {intrinsic}(half, <2 x half>)
    define i16 @compute(<2 x i16> %bits) {{
        %values = bitcast <2 x i16> %bits to <2 x half>
        %result = call half {intrinsic}(half 0xH{start:04X}, <2 x half> %values)
        %raw = bitcast half %result to i16
        ret i16 %raw
    }}'''
    assert evaluate(compile_ir(source,optimize=True),lanes) == ((expected,),set())


@pytest.mark.parametrize('width', [16, 64])
def test_extrema_builds_full_dynamic_sixteen_lane_font(width, tmp_path):
    with font(tmp_path, extrema_ir(width, 16, 'fmaximum')) as machine:
        values = tuple(float_bits(float(n), width) for n in range(-4, 12))
        assert machine.invoke(*values) == values[-1]
        assert machine.invoke(*reversed(values)) == values[-1]


def test_clang_extrema_bitcode_reproduces_font(tmp_path):
    source = HERE / 'examples/clang-floating-reduce-extrema.bc'
    bundled = HERE / 'fonts/clang_floating_reduce_extrema.ttf'
    with font(tmp_path, source, function='floating_reduce_extrema', **demo_options(source.with_suffix('.ll').name)) as machine:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest == {**manifest, 'llvm_version': list(llvm.llvm_version_info)}
        assert machine.invoke(0x3f800000, 0x7f800001, 0xbf800000, 1) == 0x3f800000
        assert machine.invoke(0x3f800000, 0x7f800001, 0xbf800000, 3) == 0x7fc00000
