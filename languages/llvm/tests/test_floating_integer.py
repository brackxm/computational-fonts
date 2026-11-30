# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Check integer/float casts, rounding, and poison at destination bounds."""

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
from test_masked_memory import encode
from test_vectors import native_vector


FLOATS = {16: ('half', '>e'), 32: ('float', '>f'), 64: ('double', '>d')}


def int_to_float_ir(width, fp_widths=(32, 64)):
    casts = [(op, fp_width) for op in ('sitofp', 'uitofp') for fp_width in fp_widths]
    result = '{' + ', '.join(f'i{fp_width}' for _, fp_width in casts) + '}'
    lines = [f'define {result} @compute(i{width} %value) {{']
    previous = 'poison'
    for index, (op, fp_width) in enumerate(casts):
        typ = FLOATS[fp_width][0]
        lines.extend([
            f'%f{index} = {op} i{width} %value to {typ}',
            f'%bits{index} = bitcast {typ} %f{index} to i{fp_width}',
            f'%r{index} = insertvalue {result} {previous}, i{fp_width} %bits{index}, {index}',
        ])
        previous = f'%r{index}'
    return '\n'.join(lines + [f'ret {result} {previous}', '}'])


def float_to_int_ir(width, fp_width, attributes=''):
    typ = FLOATS[fp_width][0]
    return f'''define i{width} @compute(i{fp_width} %bits, i1 %signed) {attributes} {{
        %f = bitcast i{fp_width} %bits to {typ}
        %s = fptosi {typ} %f to i{width}
        %u = fptoui {typ} %f to i{width}
        %r = select i1 %signed, i{width} %s, i{width} %u
        ret i{width} %r
    }}'''


def float_bits(value, width):
    fmt = FLOATS[width][1]
    try:
        packed = struct.pack(fmt, value)
    except OverflowError:
        packed = struct.pack(fmt, math.copysign(math.inf, value))
    return int.from_bytes(packed, 'big')


@pytest.mark.parametrize('width', [1, 8, 24, 33, 64, 65, 128])
def test_integer_to_float_against_native(width, tmp_path):
    source = int_to_float_ir(width)
    maximum = (1 << width) - 1
    sign = 1 << (width - 1)
    inputs = {0, 1, sign, sign - 1, min(sign + 1, maximum), maximum}
    rng = random.Random(251)
    inputs.update(rng.getrandbits(width) for _ in range(36))
    for exponent in (24, 53):
        halfway = (1 << exponent) + 1
        if halfway + 2 <= maximum:
            inputs.update(range(halfway - 1, halfway + 3))
    binary = width > 32
    with native_vector(tmp_path, source) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=binary
    ) as machine:
        for value in sorted(inputs):
            args = encode([value], width)
            assert machine.invoke(*args) == native(*args), (width, hex(value))


def test_unsigned_i128_rounds_directly_to_float_at_ties_and_overflow(tmp_path):
    source = '''define i32 @compute(i128 %value) {
        %f = uitofp i128 %value to float
        %r = bitcast float %f to i32
        ret i32 %r
    }'''
    halfway = (1 << 126) + (1 << 102)
    overflow = (1 << 128) - (1 << 103)
    with font(tmp_path, source) as machine:
        for value, expected in [
            (halfway - 1, 0x7e800000),
            (halfway, 0x7e800000),
            (halfway + 1, 0x7e800001),
            (overflow - 1, 0x7f7fffff),
            (overflow, 0x7f800000),
            ((1 << 128) - 1, 0x7f800000),
        ]:
            assert machine.invoke(*encode([value], 128)) == expected


@pytest.mark.parametrize('width', [1, 8, 16, 17, 33, 65, 128])
def test_integer_to_half_rounds_directly_at_ties_and_overflow(width, tmp_path):
    source = int_to_float_ir(width, (16,))
    maximum = (1 << width) - 1
    sign = 1 << (width - 1)
    inputs = {0, 1, sign, sign - 1, maximum}
    for edge in (2049, 2051, 65504, 65520, 65536, 2**32, 2**64, 2**126):
        for value in range(edge - 1, edge + 2):
            if value <= maximum:
                inputs.update((value, -value & maximum))
    binary = width > 16
    with font(tmp_path, bitcode(source) if binary else source, optimize=binary) as machine:
        for value in sorted(inputs):
            signed = value - (1 << width) if value & sign else value
            # Integers near the binary16 finite range are exact as binary64.
            expected = float_bits(float(signed), 16), float_bits(float(value), 16)
            assert machine.invoke(*encode([value], width)) == expected, (width, value)


@pytest.mark.parametrize('width,fp_width', [
    (width, fp_width) for width in (1, 8, 33, 65, 128) for fp_width in (16, 32, 64)
] + [(15, 16), (16, 16), (17, 16)])
def test_float_to_integer_ranges_after_truncation(width, fp_width, tmp_path):
    source = float_to_int_ir(width, fp_width)
    values = set(payloads(fp_width))
    signed_bound, unsigned_bound = 2.0**(width - 1), 2.0**width
    for value in (-1.0, -0.75, 0.75, 1.0, -signed_bound - 0.75,
                  -signed_bound - 1, -signed_bound, signed_bound, unsigned_bound):
        raw = float_bits(value, fp_width)
        values.update(bits for bits in (raw - 1, raw, raw + 1) if 0 <= bits < 1 << fp_width)
    with native_vector(tmp_path, source) as native, font(tmp_path, bitcode(source)) as machine:
        for raw in sorted(values):
            value = struct.unpack(FLOATS[fp_width][1], raw.to_bytes(fp_width // 8, 'big'))[0]
            for signed in (0, 1):
                lower = -int(signed_bound) if signed else 0
                upper = int(signed_bound if signed else unsigned_bound)
                if math.isfinite(value) and lower <= int(value) < upper:
                    parts = encode([int(value) & ((1 << width) - 1)], width)
                    expected = parts[0] if len(parts) == 1 else tuple(parts)
                    assert machine.invoke(raw, signed) == native(raw, signed) == expected
                else:
                    with pytest.raises(WasmTrap, match='poison_result'):
                        machine.invoke(raw, signed)


def test_fixed_vector_signed_cast_roundtrip_against_native(tmp_path):
    source = '''define <3 x i33> @compute(<3 x i33> %value) {
        %f = sitofp <3 x i33> %value to <3 x double>
        %r = fptosi <3 x double> %f to <3 x i33>
        ret <3 x i33> %r
    }'''
    args = (0, 1 << 32, (1 << 32) - 1)
    with native_vector(tmp_path, source) as native, font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(*args) == native(*args) == args


@pytest.mark.parametrize('signed', [False, True])
def test_fixed_vector_half_cast_roundtrip(signed, tmp_path):
    to_half, from_half = ('sitofp', 'fptosi') if signed else ('uitofp', 'fptoui')
    source = f'''define <3 x i32> @compute(<3 x i17> %value) {{
        %f = {to_half} <3 x i17> %value to <3 x half>
        %r = {from_half} <3 x half> %f to <3 x i32>
        ret <3 x i32> %r
    }}'''
    args = (2049, 2051, -65519 if signed else 65519)
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(*(x & 0x1ffff for x in args)) == (
            2048, 2052, (-65504 if signed else 65504) & 0xffffffff
        )
        outside = (-65520 if signed else 65520) & 0x1ffff
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(args[0], args[1], outside)


@pytest.mark.parametrize('operation,result,expected', [
    pytest.param('uitofp nneg <2 x i8> <i8 127, i8 -1> to <2 x float>', 'float', 0x42fe0000, id='nneg'),
    pytest.param('uitofp nneg <2 x i8> <i8 127, i8 -1> to <2 x half>', 'half', 0x57f0, id='half-nneg'),
    pytest.param('uitofp nneg <2 x i128> <i128 32768, i128 -65536> to <2 x half>',
                 'half', 0x7800, id='wide-half-nneg'),
    pytest.param('sitofp <2 x i8> <i8 -1, i8 poison> to <2 x half>', 'half', 0xbc00, id='half-signed'),
    pytest.param('fptosi <2 x double> <double -128.75, double 128.0> to <2 x i8>', 'i8', 128, id='range'),
    pytest.param('fptosi <2 x half> <half 0xHD806, half 0xH5800> to <2 x i8>', 'i8', 128, id='half-range'),
    pytest.param('fptoui <2 x half> <half 0xHBBFF, half 0xHFC01> to <2 x i8>', 'i8', 0, id='half-unsigned'),
])
def test_cast_poison_is_lane_local(operation, result, expected, tmp_path):
    width = {'half': 16, 'float': 32, 'i8': 8}[result]
    cast = f'%r = bitcast {result} %lane to i{width}' if result != 'i8' else ''
    source = f'''define i{width} @compute(i1 %index) {{
        %vector = {operation}
        %lane = extractelement <2 x {result}> %vector, i1 %index
        {cast}
        ret i{width} {'%r' if cast else '%lane'}
    }}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == expected
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


@pytest.mark.parametrize('width', [16, 32])
def test_denormal_modes_do_not_change_integer_cast_results(width, tmp_path):
    typ = FLOATS[width][0]
    source = f'''define i8 @compute(i{width} %bits) "denormal-fp-math"="dynamic" {{
        %f = bitcast i{width} %bits to {typ}
        %i = fptoui {typ} %f to i8
        %g = uitofp i8 %i to {typ}
        %r = fptoui {typ} %g to i8
        ret i8 %r
    }}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke((1 << (width - 1)) | 1) == 0
        assert machine.invoke(float_bits(19.75, width)) == 19


def test_integer_float_roundtrip_retains_virtual_pointer_origin(tmp_path):
    source = '''define i32 @compute(i32 %value) {
        %p = alloca i32
        store i32 %value, ptr %p
        %address = ptrtoint ptr %p to i64
        %f = uitofp i64 %address to double
        %recovered = fptoui double %f to i64
        %q = inttoptr i64 %recovered to ptr
        %r = load i32, ptr %q
        ret i32 %r
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(42) == 42


@pytest.mark.parametrize('source,message', [
    ('define i32 @compute(i32 %x) strictfp { %f = uitofp i32 %x to float\n'
     '%r = bitcast float %f to i32\nret i32 %r }', 'strictfp integer/float conversions'),
    ('define i129 @compute() { %r = fptosi ppc_fp128 poison to i129\nret i129 %r }', 'unsupported integer type'),
    ('define i32 @compute() { %f = sitofp i129 0 to float\n'
     '%r = bitcast float %f to i32\nret i32 %r }', 'unsupported integer type'),
])
def test_integer_float_cast_rejects_unsupported_profiles(source, message):
    with pytest.raises(LLVMError, match=message):
        compile_ir(source, optimize=True)


def test_clang_integer_float_bitcode(tmp_path):
    source = HERE / 'examples/clang-floating-integer.bc'
    bundled = HERE / 'fonts/clang_integer_float_roundtrip.ttf'
    options = demo_options(source.with_suffix('.ll').name)
    with font(tmp_path, source, function='integer_float_roundtrip', **options) as machine:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest == {**manifest, 'llvm_version': list(llvm.llvm_version_info)}
        assert machine.invoke(16777217) == 16777216
        assert machine.invoke(16777219) == 16777220
        assert machine.invoke(0xffffffff) == 1 << 32
