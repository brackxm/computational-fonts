# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Binary32/binary64 casts through the integer register interface."""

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


FORMATS = {'fpext': (32, 'float', 64, 'double'), 'fptrunc': (64, 'double', 32, 'float')}


def convert_ir(op, attributes='', lanes=0, flags=''):
    width, source, result_width, target = FORMATS[op]
    source_bits, result_bits = f'i{width}', f'i{result_width}'
    if lanes:
        source, target = f'<{lanes} x {source}>', f'<{lanes} x {target}>'
        source_bits, result_bits = f'<{lanes} x {source_bits}>', f'<{lanes} x {result_bits}>'
    return f'''define {result_bits} @compute({source_bits} %bits) {attributes} {{
        %value = bitcast {source_bits} %bits to {source}
        %converted = {op} {flags}{source} %value to {target}
        %r = bitcast {target} %converted to {result_bits}
        ret {result_bits} %r
    }}'''


def double_bits(value):
    return int.from_bytes(struct.pack('>d', value), 'big')


@pytest.mark.parametrize('op', FORMATS)
@pytest.mark.parametrize('binary', [False, True])
def test_floating_cast_against_native(op, binary, tmp_path):
    width, _, result_width, _ = FORMATS[op]
    source = convert_ir(op)
    rng = random.Random(158)
    inputs = payloads(width)
    if op == 'fpext':
        inputs += [1 << bit for bit in range(23)]
    else:
        # Cover every source exponent that can yield a finite, nonzero float.
        inputs += [(exponent << 52) | rng.getrandbits(52) for exponent in range(873, 1151)]
    inputs += [rng.getrandbits(width) for _ in range(160)]
    unpack = '>f' if width == 32 else '>d'
    preferred_nan = 0x7fc00000 if result_width == 32 else 0x7ff8000000000000
    with native_vector(tmp_path, source) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=binary
    ) as machine:
        for bits in inputs:
            value = struct.unpack(unpack, bits.to_bytes(width // 8, 'big'))[0]
            expected = preferred_nan if math.isnan(value) else native(bits)
            assert machine.invoke(bits) == expected, (op, hex(bits))


def test_narrowing_rounds_once_at_each_boundary(tmp_path):
    cases = [
        # Midpoint, result immediately below, result at tie, result immediately above.
        (1.0 + 2**-24, 0x3f800000, 0x3f800000, 0x3f800001),
        (1.0 + 3 * 2**-24, 0x3f800001, 0x3f800002, 0x3f800002),
        (2.0 - 2**-24, 0x3fffffff, 0x40000000, 0x40000000),
        (2**-150, 0, 0, 1),
        (3 * 2**-150, 1, 2, 2),
        (2**-126 - 2**-150, 0x007fffff, 0x00800000, 0x00800000),
        (2**128 - 2**103, 0x7f7fffff, 0x7f800000, 0x7f800000),
    ]
    with font(tmp_path, convert_ir('fptrunc')) as machine:
        for midpoint, *results in cases:
            bits = double_bits(midpoint)
            for delta, expected in zip((-1, 0, 1), results):
                assert machine.invoke(bits + delta) == expected
                assert machine.invoke((bits + delta) | (1 << 63)) == expected | (1 << 31)


@pytest.mark.parametrize('op', FORMATS)
def test_fixed_vector_floating_casts(op, tmp_path):
    source = convert_ir(op, lanes=3)
    inputs = (1, 0x80000000, 0x3f800001) if op == 'fpext' else (
        double_bits(3 * 2**-150), 0x8000000000000000, double_bits(1.0 + 3 * 2**-24)
    )
    with native_vector(tmp_path, source) as native, font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(*inputs) == native(*inputs)


@pytest.mark.parametrize('op', FORMATS)
def test_float_cast_vector_poison_is_lane_local(op, tmp_path):
    _, source, width, target = FORMATS[op]
    ir = f'''define i{width} @compute(i1 %index) {{
        %converted = {op} <2 x {source}> <{source} 1.0, {source} poison> to <2 x {target}>
        %value = extractelement <2 x {target}> %converted, i1 %index
        %r = bitcast {target} %value to i{width}
        ret i{width} %r
    }}'''
    with font(tmp_path, ir) as machine:
        assert machine.invoke(0) == (0x3f800000 if width == 32 else double_bits(1.0))
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


@pytest.mark.parametrize('op,f32_mode,result', [
    ('fpext', 'ieee,preserve-sign', 0x8000000000000000),
    ('fpext', 'ieee,positive-zero', 0),
    ('fpext', 'dynamic,ieee', double_bits(-2**-149)),
    ('fptrunc', 'preserve-sign,dynamic', 0x80000000),
    ('fptrunc', 'positive-zero,ieee', 0),
    ('fptrunc', 'ieee,positive-zero', 0x80000001),
])
def test_conversion_denormal_modes_use_source_input_and_target_output(op, f32_mode, result, tmp_path):
    attributes = f'"denormal-fp-math"="ieee" "denormal-fp-math-f32"="{f32_mode}"'
    with font(tmp_path, convert_ir(op, attributes)) as machine:
        tiny = 0x80000001 if op == 'fpext' else double_bits(-2**-149)
        assert machine.invoke(tiny) == result
        width, _, result_width, _ = FORMATS[op]
        assert machine.invoke(1 << (width - 1)) == 1 << (result_width - 1)


def test_numeric_cast_roundtrip_preserves_pointer_origin_without_donating_nan_origin(tmp_path):
    source = '''define i32 @compute(i32 %value, i1 %nan) {
        %p = alloca i32
        store i32 %value, ptr %p
        %address = ptrtoint ptr %p to i64
        %high = lshr i64 %address, 32
        %id = trunc i64 %high to i32
        %nan_bits = or i32 %id, 2139095040
        %bits = select i1 %nan, i32 %nan_bits, i32 %id
        %f = bitcast i32 %bits to float
        %wide = fpext float %f to double
        %roundtrip = fptrunc double %wide to float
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


@pytest.mark.parametrize('op,attributes,flags,message', [
    ('fpext', '"denormal-fp-math-f32"="ieee,dynamic"', '', 'dynamic input denormal mode'),
    ('fptrunc', '"denormal-fp-math-f32"="dynamic,ieee"', '', 'dynamic output denormal mode'),
    ('fpext', 'strictfp', '', 'strictfp floating conversions'),
    ('fpext', '', 'afn ', 'fast-math'),
    ('fptrunc', '', 'ninf reassoc ', 'fast-math'),
])
def test_conversion_rejects_unsupported_modes(op, attributes, flags, message):
    with pytest.raises(LLVMError, match=message):
        compile_ir(convert_ir(op, attributes, flags=flags), optimize=True)


def test_conversion_rejects_other_formats():
    source = '''define i32 @compute() {
        %value = fpext bfloat poison to float
        %r = bitcast float %value to i32
        ret i32 %r
    }'''
    with pytest.raises(LLVMError, match='expected binary16, binary32 or binary64'):
        compile_ir(source)


@pytest.mark.parametrize('expression', [
    'fpext nnan bfloat undef to float',
    'fptrunc nsz float undef to bfloat',
])
def test_precision_cast_flags_require_supported_float_formats(expression):
    source = f'''define i1 @compute() {{
        %converted = {expression}
        ret i1 false
    }}'''
    with pytest.raises(LLVMError, match='fast-math flags requires scalar or fixed-vector binary16, binary32, or binary64'):
        compile_ir(source, optimize=True)


def test_clang_floating_convert_bitcode(tmp_path):
    source = HERE / 'examples/clang-floating-convert.bc'
    bundled = HERE / 'fonts/clang_floating_roundtrip.ttf'
    options = demo_options(source.with_suffix('.ll').name)
    with font(tmp_path, source, function='floating_roundtrip', **options) as machine:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest == {**manifest, 'llvm_version': list(llvm.llvm_version_info)}
        assert machine.invoke(double_bits(16777217.0)) == double_bits(16777216.0)
        assert machine.invoke(double_bits(-2**-150)) == double_bits(-0.0)
        assert machine.invoke(double_bits(2**128)) == double_bits(float('inf'))
        assert machine.invoke(0x7ff0000000000001) == 0x7ff8000000000000
