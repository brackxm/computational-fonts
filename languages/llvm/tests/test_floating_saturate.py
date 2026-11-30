# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Saturating conversions in scalar and vector forms through the integer ABI."""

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
from test_floating_integer import FLOATS, float_bits
from test_masked_memory import encode
from test_vectors import native_vector


def saturating_ir(width, fp_width, lanes=0, attributes=''):
    typ = FLOATS[fp_width][0]
    bits, integer = f'i{fp_width}', f'i{width}'
    shape = f'v{lanes}' if lanes else ''
    if lanes:
        typ, bits, integer = (f'<{lanes} x {t}>' for t in (typ, bits, integer))
    suffix = f'{shape}i{width}.{shape}f{fp_width}'
    result = '{'+integer+', '+integer+'}'
    return f'''declare {integer} @llvm.fptosi.sat.{suffix}({typ})
    declare {integer} @llvm.fptoui.sat.{suffix}({typ})
    define {result} @compute({bits} %bits) {attributes} {{
        %f = bitcast {bits} %bits to {typ}
        %s = call {integer} @llvm.fptosi.sat.{suffix}({typ} %f)
        %u = call {integer} @llvm.fptoui.sat.{suffix}({typ} %f)
        %a = insertvalue {result} poison, {integer} %s, 0
        %r = insertvalue {result} %a, {integer} %u, 1
        ret {result} %r
    }}'''


def reference(bits, fp_width, width, *, signed):
    value = struct.unpack(FLOATS[fp_width][1], bits.to_bytes(fp_width // 8, 'big'))[0]
    lower = -(1 << (width - 1)) if signed else 0
    upper = (1 << (width - int(signed))) - 1
    if math.isnan(value):
        return 0
    if value <= lower:
        return lower & ((1 << width) - 1)
    if value >= upper:
        return upper
    return int(value) & ((1 << width) - 1)


@pytest.mark.parametrize('width,fp_width', [
    (width, fp_width) for width in (1, 8, 33, 64, 65, 128) for fp_width in (16, 32, 64)
] + [(15, 16), (16, 16), (17, 16)])
def test_saturation_matches_numeric_reference_and_native(width, fp_width, tmp_path):
    source = saturating_ir(width, fp_width)
    values = set(payloads(fp_width))
    for value in (-129.75, -1.75, -0.5, 0.5, 1.75, 127.75, 255.75,
                  -(1 << (width - 1)), (1 << (width - 1)) - 1, (1 << width) - 1):
        raw = float_bits(float(value), fp_width)
        values.update(bits for bits in (raw - 1, raw, raw + 1) if 0 <= bits < 1 << fp_width)
    rng = random.Random(98)
    values.update(rng.getrandbits(fp_width) for _ in range(24))
    binary = width > 32
    with native_vector(tmp_path, source) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=binary
    ) as machine:
        for raw in sorted(values):
            expected = tuple(encode([
                reference(raw, fp_width, width, signed=True),
                reference(raw, fp_width, width, signed=False),
            ], width))
            assert machine.invoke(raw) == expected, (width, hex(raw))
            assert native(raw) == expected, (width, hex(raw))


@pytest.mark.parametrize('fp_width,width,negative', [(16, 11, -65504.0), (64, 19, -1000000.0)])
def test_fixed_vector_saturation_against_native(fp_width, width, negative, tmp_path):
    source = saturating_ir(width, fp_width, lanes=3)
    args = (float_bits(negative, fp_width), float_bits(23.75, fp_width), payloads(fp_width)[7])
    expected = (1 << (width - 1), 23, 0, 0, 23, 0)
    with native_vector(tmp_path, source) as native, font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(*args) == native(*args) == expected


@pytest.mark.parametrize('fp_width,infinity', [(16, '0xH7C00'), (64, '0x7FF0000000000000')])
def test_saturation_preserves_operand_poison_per_lane(fp_width, infinity, tmp_path):
    typ = FLOATS[fp_width][0]
    name = f'llvm.fptoui.sat.v2i8.v2f{fp_width}'
    source = f'''declare <2 x i8> @{name}(<2 x {typ}>)
    define i8 @compute(i1 %index) {{
        %v = call <2 x i8> @{name}(<2 x {typ}> <{typ} {infinity}, {typ} poison>)
        %r = extractelement <2 x i8> %v, i1 %index
        ret i8 %r
    }}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == 255
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


@pytest.mark.parametrize('fp_width', [16, 64])
def test_saturation_respects_call_site_noundef(fp_width, tmp_path):
    typ = FLOATS[fp_width][0]
    name = f'llvm.fptosi.sat.i8.f{fp_width}'
    source = f'''declare i8 @{name}({typ})
    define i8 @compute() {{
        %r = call i8 @{name}({typ} noundef poison)
        ret i8 %r
    }}'''
    with font(tmp_path, source) as machine:
        with pytest.raises(WasmTrap, match='undefined_behavior'):
            machine.invoke()


@pytest.mark.parametrize('fp_width', [16, 32])
def test_saturation_is_independent_of_denormal_modes(fp_width, tmp_path):
    source = saturating_ir(8, fp_width, attributes='"denormal-fp-math"="dynamic"')
    with font(tmp_path, source) as machine:
        assert machine.invoke((1 << (fp_width - 1)) | 1) == (0, 0)
        assert machine.invoke(1) == (0, 0)
        assert machine.invoke(float_bits(-19.75, fp_width)) == (237, 0)


def test_clamped_and_nan_results_cannot_supply_pointer_origin(tmp_path):
    source = '''declare i64 @llvm.fptoui.sat.i64.f64(double)
    define i32 @compute(i32 %value, i2 %mode) {
        %p = alloca i32
        store i32 %value, ptr %p
        %address = ptrtoint ptr %p to i64
        %f = uitofp i64 %address to double
        %bits = bitcast double %f to i64
        %inf = or i64 %bits, 9218868437227405312
        %nan = or i64 %inf, 1
        %clamp = icmp eq i2 %mode, 1
        %isnan = icmp eq i2 %mode, 2
        %first = select i1 %clamp, i64 %inf, i64 %bits
        %payload = select i1 %isnan, i64 %nan, i64 %first
        %input = bitcast i64 %payload to double
        %converted = call i64 @llvm.fptoui.sat.i64.f64(double %input)
        %a = select i1 %clamp, i64 4294967297, i64 0
        %adjust = select i1 %isnan, i64 4294967296, i64 %a
        %recovered = add i64 %converted, %adjust
        %q = inttoptr i64 %recovered to ptr
        %r = load i32, ptr %q
        ret i32 %r
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(42, 0) == 42
        for mode in (1, 2):
            with pytest.raises(WasmTrap, match='invalid_memory'):
                machine.invoke(42, mode)


def test_half_saturation_tracks_pointer_origins_only_for_valid_results(tmp_path):
    source = '''declare i64 @llvm.fptoui.sat.i64.f16(half)
    define i32 @compute(i32 %value, i2 %mode) {
        %p = alloca i32
        store i32 %value, ptr %p
        %offset = ptrtoint ptr %p to i16
        %is_infinity = icmp eq i2 %mode, 1
        %is_nan = icmp eq i2 %mode, 2
        %special = select i1 %is_nan, i16 31745, i16 0
        %payload = select i1 %is_infinity, i16 31744, i16 %special
        %raw = or i16 %payload, %offset
        %input = bitcast i16 %raw to half
        %converted = call i64 @llvm.fptoui.sat.i64.f16(half %input)
        %base = select i1 %is_infinity, i64 4294967297, i64 4294967296
        %address = add i64 %converted, %base
        %recovered = inttoptr i64 %address to ptr
        %loaded = load i32, ptr %recovered
        ret i32 %loaded
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(42, 0) == 42
        for mode in (1, 2):
            with pytest.raises(WasmTrap, match='invalid_memory'):
                machine.invoke(42, mode)


@pytest.mark.parametrize('source,message', [
    (saturating_ir(8, 64, attributes='strictfp'), 'strictfp saturating float-to-integer casts'),
    ('''declare i8 @llvm.fptoui.sat.i8.f64(double)
        define i8 @compute(double %x) {
            %r = call i8 @llvm.fptoui.sat.i8.f64(double %x) strictfp
            ret i8 %r
        }''', 'strictfp'),
    (saturating_ir(129, 64), 'unsupported integer type'),
    (saturating_ir(129, 16), 'unsupported integer type'),
    (saturating_ir(8, 16, attributes='strictfp'), 'strictfp saturating float-to-integer casts'),
    ('''declare i129 @llvm.fptoui.sat.i129.f128(fp128)
        define i129 @compute() {
            %r = call i129 @llvm.fptoui.sat.i129.f128(fp128 poison)
            ret i129 %r
        }''', 'unsupported integer type'),
])
def test_unsupported_saturation_profiles(source, message):
    with pytest.raises(LLVMError, match=message):
        compile_ir(source, optimize=True)


def test_clang_saturating_cast_bitcode(tmp_path):
    source = HERE / 'examples/clang-floating-saturate.bc'
    bundled = HERE / 'fonts/clang_floating_saturate.ttf'
    options = demo_options(source.with_suffix('.ll').name)
    with font(tmp_path, source, function='floating_saturate', **options) as machine:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest == {**manifest, 'llvm_version': list(llvm.llvm_version_info)}
        assert machine.invoke(0x7ff0000000000000, 1) == 0x7fffffff
        assert machine.invoke(0xfff0000000000000, 1) == 0x80000000
        assert machine.invoke(0x7ff0000000000000, 0) == 0xffffffff
        assert machine.invoke(0xfff0000000000001, 0) == 0
