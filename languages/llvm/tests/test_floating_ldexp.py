# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Power-of-two scaling for binary16, binary32, and binary64."""

import json
import math
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, evaluate, font
from build_examples import demo_options
from test_bits_hints import bitcode
from test_floating_bits import IEEE_FIELDS, payloads
from test_floating_integer import FLOATS, float_bits
from test_vectors import native_vector


I32_MIN = -(1 << 31)
I32_MAX = (1 << 31) - 1
I32_MASK = (1 << 32) - 1


def ldexp_ir(width, *, lanes=0, exponent_width=32, attributes='', flags='', call_attributes=''):
    floating = FLOATS[width][0]
    integer = f'i{width}'
    exponent = f'i{exponent_width}'
    suffix = f'f{width}.{exponent}'
    if lanes:
        suffix = f'v{lanes}f{width}.v{lanes}{exponent}'
        floating, integer, exponent = (f'<{lanes} x {typ}>' for typ in (floating, integer, exponent))
    intrinsic = f'@llvm.ldexp.{suffix}'
    return f'''declare {floating} {intrinsic}({floating}, {exponent})
    define {integer} @compute({integer} %bits, {exponent} %exponent) {attributes} {{
        %value = bitcast {integer} %bits to {floating}
        %scaled = call {flags}{floating} {intrinsic}({floating} %value, {exponent} %exponent) {call_attributes}
        %result = bitcast {floating} %scaled to {integer}
        ret {integer} %result
    }}'''


@pytest.mark.parametrize('width', [16, 32, 64])
@pytest.mark.parametrize('binary', [False, True])
def test_ldexp_matches_native_ieee_scaling(width, binary, tmp_path):
    source = ldexp_ir(width)
    sign = 1 << (width - 1)
    infinity = float_bits(float('inf'), width)
    steps = (I32_MIN, I32_MIN + 1, -(1 << 30), -2048, -1, 0, 1, 2048, 1 << 30, I32_MAX - 1, I32_MAX)
    cases = [(bits, step) for bits in payloads(width) for step in steps]
    rng = random.Random(273 + width)
    radius = 40 if width == 16 else 2048
    cases += [(rng.getrandbits(width), rng.randrange(-radius, radius + 1)) for _ in range(128)]
    # Libm may quiet signaling NaNs. Test raw NaNs separately.
    cases = [(bits, step) for bits, step in cases if (bits & (sign - 1)) <= infinity]
    encoded = bitcode(source) if binary else source
    program = compile_ir(encoded, optimize=binary)
    with native_vector(tmp_path, source, link_flags=('-lm',)) as native, font(
        tmp_path, encoded, optimize=binary
    ) as machine:
        for index, (bits, step) in enumerate(cases):
            args = (bits, step & I32_MASK)
            expected = native(*args)
            assert evaluate(program, args) == ((expected,), set()), (hex(bits), step)
            if index % 4 == 0:
                assert machine.invoke(*args) == expected, (hex(bits), step)


@pytest.mark.parametrize('width,fraction_width,bias', [(16, 10, 15), (32, 23, 127), (64, 52, 1023)])
def test_ldexp_rounds_subnormals_with_ties_to_even(width, fraction_width, bias, tmp_path):
    sign = 1 << (width - 1)
    one = float_bits(1.0, width)
    normal = 1 << fraction_width
    minimum_subnormal_exponent = 1 - bias - fraction_width
    halfway_exponent = minimum_subnormal_exponent - 1
    cases = [
        (one - 1, halfway_exponent, 0),
        (one, halfway_exponent, 0),
        (one + 1, halfway_exponent, 1),
        (one, minimum_subnormal_exponent, 1),
        (1, fraction_width, normal),
        (3, -1, 2),
        (2 * normal - 2, -1, normal - 1),
        (2 * normal - 1, -1, normal),
        (one, bias + 1, float_bits(float('inf'), width)),
    ]
    with font(tmp_path, ldexp_ir(width)) as machine:
        for bits, step, expected in cases:
            assert machine.invoke(bits, step & I32_MASK) == expected
            assert machine.invoke(bits | sign, step & I32_MASK) == expected | sign


@pytest.mark.parametrize('width', [16, 32, 64])
def test_ldexp_preserves_raw_nan_payloads_infinities_and_zeros(width, tmp_path):
    sign = 1 << (width - 1)
    infinity = float_bits(float('inf'), width)
    quiet_bit = 1 << (IEEE_FIELDS[width][0] - 1)
    with font(tmp_path, ldexp_ir(width)) as machine:
        for magnitude in (0, infinity, infinity | 0x35, infinity | quiet_bit | 0x72):
            for bits in (magnitude, magnitude | sign):
                for step in (I32_MIN, -1, 0, 1, I32_MAX):
                    assert machine.invoke(bits, step & I32_MASK) == bits


@pytest.mark.parametrize('width,fraction_width', [(16, 10), (32, 23), (64, 52)])
@pytest.mark.parametrize('mode,input_result,output_result', [
    ('ieee', 'normal', 'subnormal'),
    ('ieee,preserve-sign', 'negative zero', 'subnormal'),
    ('ieee,positive-zero', 'positive zero', 'subnormal'),
    ('preserve-sign,ieee', 'normal', 'negative zero'),
    ('positive-zero,ieee', 'normal', 'positive zero'),
    ('positive-zero', 'positive zero', 'positive zero'),
])
def test_ldexp_applies_input_and_output_denormal_modes(width, fraction_width, mode, input_result, output_result):
    attributes = f'"denormal-fp-math"="{mode}"'
    program = compile_ir(ldexp_ir(width, attributes=attributes))
    sign = 1 << (width - 1)
    normal = 1 << fraction_width
    expected = {
        'normal': sign | normal,
        'subnormal': sign | (normal >> 1),
        'negative zero': sign,
        'positive zero': 0,
    }
    assert evaluate(program, (sign | 1, fraction_width)) == ((expected[input_result],), set())
    assert evaluate(program, (sign | normal, I32_MASK)) == ((expected[output_result],), set())
    assert evaluate(program, (sign, I32_MAX)) == ((sign,), set())


def test_f32_denormal_mode_overrides_general_mode():
    attributes = '"denormal-fp-math"="positive-zero" "denormal-fp-math-f32"="preserve-sign,ieee"'
    program = compile_ir(ldexp_ir(32, attributes=attributes))
    assert evaluate(program, (0x80000001, 23)) == ((0x80800000,), set())
    assert evaluate(program, (0x80800000, I32_MASK)) == ((0x80000000,), set())


def test_half_ldexp_ignores_binary32_denormal_override(tmp_path):
    attributes = '"denormal-fp-math"="preserve-sign,ieee" "denormal-fp-math-f32"="positive-zero"'
    with font(tmp_path, ldexp_ir(16, attributes=attributes)) as machine:
        assert machine.invoke(0x8001, 10) == 0x8400
        assert machine.invoke(0x8400, I32_MASK) == 0x8000


@pytest.mark.parametrize('width', [16, 32, 64])
def test_fixed_vector_ldexp_uses_the_corresponding_exponent(width, tmp_path):
    source = ldexp_ir(width, lanes=3)
    sign = 1 << (width - 1)
    values = (float_bits(3.0, width), sign | 1, float_bits(2.0, width))
    exponents = (I32_MASK, I32_MIN & I32_MASK, I32_MAX)
    expected = (float_bits(1.5, width), sign, float_bits(float('inf'), width))
    with native_vector(tmp_path, source, link_flags=('-lm',)) as native, font(tmp_path, bitcode(source)) as machine:
        args = values + exponents
        assert machine.invoke(*args) == native(*args) == expected


@pytest.mark.parametrize('width', [16, 32])
def test_vector_ldexp_propagates_each_operand_poison_in_its_lane(width, tmp_path):
    value_type = FLOATS[width][0]
    vector = f'<4 x {value_type}>'
    intrinsic = f'@llvm.ldexp.v4f{width}.v4i32'
    source = f'''declare {vector} {intrinsic}({vector}, <4 x i32>)
    define i{width} @compute(i32 %index) {{
        %scaled = call {vector} {intrinsic}(
            {vector} <{value_type} -1.5, {value_type} poison, {value_type} 2.0, {value_type} -0.0>,
            <4 x i32> <i32 -1, i32 0, i32 poison, i32 poison>)
        %selected = extractelement {vector} %scaled, i32 %index
        %result = bitcast {value_type} %selected to i{width}
        ret i{width} %result
    }}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == float_bits(-0.75, width)
        for index in (1, 2, 3):
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(index)


@pytest.mark.parametrize('mode', ['ieee', 'ieee,positive-zero', 'positive-zero,ieee'])
def test_half_ldexp_pointer_origin_depends_on_denormal_flushing(mode, tmp_path):
    source = f'''declare half @llvm.ldexp.f16.i32(half, i32)
    define i32 @compute(i32 %input) "denormal-fp-math"="{mode}" {{
        %base = alloca [3 x i32]
        store i32 42, ptr %base
        %pointer = getelementptr [3 x i32], ptr %base, i32 0, i32 1
        %destination = getelementptr [3 x i32], ptr %base, i32 0, i32 2
        store i32 %input, ptr %destination
        %offset = ptrtoint ptr %pointer to i16
        %value = bitcast i16 %offset to half
        %scaled = call half @llvm.ldexp.f16.i32(half %value, i32 1)
        %bits = bitcast half %scaled to i16
        %relative = zext i16 %bits to i64
        %address = add i64 %relative, 4294967296
        %rebuilt = inttoptr i64 %address to ptr
        %result = load i32, ptr %rebuilt
        ret i32 %result
    }}'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        if mode == 'ieee':
            assert machine.invoke(19) == 19
        else:
            with pytest.raises(WasmTrap, match='invalid_memory'):
                machine.invoke(19)


@pytest.mark.parametrize('width', [16, 64])
@pytest.mark.parametrize('attributes,flags,call_attributes,message', [
    ('"denormal-fp-math"="ieee,dynamic"', '', '', 'dynamic input denormal mode'),
    ('"denormal-fp-math"="dynamic,ieee"', '', '', 'dynamic output denormal mode'),
    ('strictfp', '', '', 'strictfp'),
    ('', '', 'strictfp', 'strictfp'),
    ('', 'nnan ', '', 'fast-math'),
])
def test_ldexp_rejects_unsupported_modes(width, attributes, flags, call_attributes, message):
    source = ldexp_ir(width, attributes=attributes, flags=flags, call_attributes=call_attributes)
    with pytest.raises(LLVMError, match=message):
        compile_ir(source, optimize=True)


@pytest.mark.parametrize('width', [1, 8, 16, 64, 128])
def test_ldexp_accepts_signed_exponent_overloads(width):
    program = compile_ir(bitcode(ldexp_ir(64, exponent_width=width)), optimize=True)
    for exponent in (-(1 << (width - 1)), -1, 0, (1 << (width - 1)) - 1):
        encoded = exponent & ((1 << width) - 1)
        arguments = (encoded,) if width <= 64 else (encoded & ((1 << 64) - 1), encoded >> 64)
        if exponent > 1023:
            value = -math.inf
        elif exponent < -1075:
            value = -0.0
        else:
            value = math.ldexp(-1.5, exponent)
        assert evaluate(program, (float_bits(-1.5, 64), *arguments)) == ((float_bits(value, 64),), set())


def test_actual_clang_ldexp_bits(tmp_path):
    clang = shutil.which('clang')
    if not clang:
        pytest.skip('Clang is required to compile the C example')
    source = HERE / 'examples/floating-ldexp.c'
    ir = subprocess.run(
        [clang, '-O1', '-fno-math-errno', '-S', '-emit-llvm', str(source), '-o', '-'],
        capture_output=True, check=True, text=True,
    ).stdout
    if '@llvm.ldexp.f32.i32' not in ir:
        pytest.skip('Installed Clang lowers ldexpf to a library call')
    with font(tmp_path, ir, function='floating_ldexp') as machine:
        assert machine.invoke(0x3fc00000, 3) == 0x41400000
        assert machine.invoke(1, 23) == 0x00800000
        assert machine.invoke(0xff800035, I32_MAX) == 0xff800035


def test_clang_ldexp_bitcode_reproduces_font(tmp_path):
    path = HERE / 'examples/clang-floating-ldexp.bc'
    bundled = HERE / 'fonts/clang_floating_ldexp.ttf'
    with font(tmp_path, path, function='floating_ldexp', **demo_options(path.with_suffix('.ll').name)) as machine:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest == {**manifest, 'llvm_version': list(llvm.llvm_version_info)}
        assert machine.invoke(0x3fc00000, 3) == 0x41400000
