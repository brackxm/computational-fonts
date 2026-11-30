# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Single rounding and exceptional operands for LLVM fused multiply-add."""

from itertools import product
import json
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, evaluate, font
from build_examples import demo_options
from test_bits_hints import bitcode
from test_floating_integer import FLOATS, float_bits
from test_vectors import native_vector


def fma_ir(width, attributes='', call_flags='', call_attributes=''):
    typ = FLOATS[width][0]
    return f'''declare {typ} @llvm.fma.f{width}({typ}, {typ}, {typ})
    define i{width} @compute(i{width} %a, i{width} %b, i{width} %c) {attributes} {{
        %x = bitcast i{width} %a to {typ}
        %y = bitcast i{width} %b to {typ}
        %z = bitcast i{width} %c to {typ}
        %fused = call {call_flags}{typ} @llvm.fma.f{width}({typ} %x, {typ} %y, {typ} %z) {call_attributes}
        %result = bitcast {typ} %fused to i{width}
        ret i{width} %result
    }}'''


@pytest.mark.parametrize('width', [32, 64])
def test_fma_matches_native_and_rounds_once(width, tmp_path):
    source = fma_ir(width)
    fraction = 23 if width == 32 else 52
    sign = 1 << (width - 1)
    infinity = float_bits(float('inf'), width)
    nan = infinity | (1 << (fraction - 1))
    one = float_bits(1.0, width)
    two = float_bits(2.0, width)
    half = float_bits(0.5, width)
    one_and_half = float_bits(1.5, width)
    largest = infinity - 1
    boundary = (0, sign, infinity, sign | infinity, infinity | 1, nan, one, sign | one)
    rng = random.Random(width + 751)
    cases = list(product(boundary, repeat=3))
    cases += [tuple(rng.getrandbits(width) for _ in range(3)) for _ in range(100)]
    for _ in range(100):
        # At least one product bit lies below the addend's least significant bit.
        x = one | rng.getrandbits(fraction)
        y = one | rng.getrandbits(fraction)
        z = (one + rng.randrange(2) * (1 << fraction)) | rng.getrandbits(fraction)
        cases.append((x, y, sign | z))
    compiler_input = bitcode(source) if width == 64 else source
    program = compile_ir(compiler_input, optimize=width == 64)
    with native_vector(tmp_path, source, link_flags=('-lm',)) as native, font(
        tmp_path, compiler_input, optimize=width == 64
    ) as machine:
        for index, args in enumerate(cases):
            result = native(*args)
            expected = nan if (result & (sign - 1)) > infinity else result
            assert evaluate(program, args) == ((expected,), set()), tuple(map(hex, args))
            if index % 8 == 0:
                assert machine.invoke(*args) == expected, tuple(map(hex, args))
        assert machine.invoke(one + 1, one - 2, sign | one) == float_bits(-2.0**(-2 * fraction), width)
        assert machine.invoke(largest, two, sign | largest) == largest
        assert machine.invoke(1, half, 1) == 2
        assert machine.invoke(one + 1, one_and_half, 1) == one_and_half + 2
        assert machine.invoke(one + 1, one_and_half, sign | 1) == one_and_half + 1
        assert machine.invoke(sign | 1, half, 0) == sign
        assert machine.invoke(sign | one, one, one) == 0
        assert machine.invoke(sign, one, sign) == sign


@pytest.mark.parametrize('width', [32, 64])
def test_fmuladd_chooses_a_fused_result(width):
    source = fma_ir(width).replace('@llvm.fma.', '@llvm.fmuladd.')
    program = compile_ir(bitcode(source), optimize=True)
    one = float_bits(1.0, width)
    fraction = 23 if width == 32 else 52
    args = (one + 1, one - 2, float_bits(-1.0, width))
    assert evaluate(program, args) == ((float_bits(-2.0**(-2 * fraction), width),), set())
    assert program.metadata['floating_bit_intrinsics'] == [f'llvm.fmuladd.f{width}']


def test_clang_contracted_expression_emits_fmuladd(tmp_path):
    clang = shutil.which('clang')
    if not clang:
        pytest.skip('Clang required to emit llvm.fmuladd from C')
    source = HERE / 'examples/floating-fmuladd.c'
    compiled = subprocess.run(
        [clang, '-O1', '-ffp-contract=on', '-S', '-emit-llvm', str(source), '-o', '-'],
        check=True, capture_output=True, text=True,
    ).stdout
    with font(tmp_path, bitcode(compiled), function='floating_fmuladd') as machine:
        assert machine.manifest['floating_bit_intrinsics'] == ['llvm.fmuladd.f32']
        assert machine.invoke(0x3f800001, 0x3f7ffffe, 0xbf800000) == float_bits(-2.0**-46, 32)
        assert machine.invoke(1, 0x3f000000, 1) == 2
        assert machine.invoke(0, 0x7f800000, 0x3f800000) == 0x7fc00000


@pytest.mark.parametrize('attributes,scaled,added,negative', [
    ('', 0x34000000, 0x00000002, 0x80400000),
    ('"denormal-fp-math"="ieee,preserve-sign"', 0, 0x00000001, 0x80400000),
    ('"denormal-fp-math"="preserve-sign,ieee"', 0x34000000, 0, 0x80000000),
    ('"denormal-fp-math"="positive-zero,ieee"', 0x34000000, 0, 0),
    ('"denormal-fp-math"="positive-zero" "denormal-fp-math-f32"="ieee"', 0x34000000, 2, 0x80400000),
])
def test_fma_applies_denormal_modes_to_inputs_and_final_result(attributes, scaled, added, negative):
    program = compile_ir(fma_ir(32, attributes))
    assert evaluate(program, (1, 0x7e800000, 0)) == ((scaled,), set())
    assert evaluate(program, (0x00800000, 0x34000000, 1)) == ((added,), set())
    assert evaluate(program, (0x80800000, 0x3f000000, 0)) == ((negative,), set())


@pytest.mark.parametrize('intrinsic', ['fma', 'fmuladd'])
def test_vector_fma_keeps_lane_poison_local(intrinsic, tmp_path):
    source = '''declare <2 x double> @llvm.fma.v2f64(<2 x double>, <2 x double>, <2 x double>)
    define i64 @compute(i64 %bits, i1 %lane) {
        %x = bitcast i64 %bits to double
        %a = insertelement <2 x double> poison, double %x, i32 0
        %fused = call <2 x double> @llvm.fma.v2f64(<2 x double> %a,
            <2 x double> <double 2.0, double 2.0>, <2 x double> <double 1.0, double 1.0>)
        %value = extractelement <2 x double> %fused, i1 %lane
        %result = bitcast double %value to i64
        ret i64 %result
    }'''
    with font(tmp_path, bitcode(source.replace('@llvm.fma.', f'@llvm.{intrinsic}.'))) as machine:
        assert machine.invoke(float_bits(4.0, 64), 0) == float_bits(9.0, 64)
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(float_bits(4.0, 64), 1)


@pytest.mark.parametrize('width', [32, 64])
def test_vector_fma_rounds_each_lane_independently(width, tmp_path):
    integer = f'<2 x i{width}>'
    vector = f'<2 x {FLOATS[width][0]}>'
    source = f'''declare {vector} @llvm.fma.v2f{width}({vector}, {vector}, {vector})
    define {integer} @compute({integer} %a, {integer} %b, {integer} %c) {{
        %x = bitcast {integer} %a to {vector}
        %y = bitcast {integer} %b to {vector}
        %z = bitcast {integer} %c to {vector}
        %fused = call {vector} @llvm.fma.v2f{width}({vector} %x, {vector} %y, {vector} %z)
        %result = bitcast {vector} %fused to {integer}
        ret {integer} %result
    }}'''
    one = float_bits(1.0, width)
    args = (one + 1, 1, one - 2, float_bits(0.5, width), float_bits(-1.0, width), 1)
    fraction = 23 if width == 32 else 52
    with native_vector(tmp_path, source, link_flags=('-lm',)) as native, font(tmp_path, source) as machine:
        assert machine.invoke(*args) == native(*args) == (float_bits(-2.0**(-2 * fraction), width), 2)


@pytest.mark.parametrize('intrinsic', ['fma', 'fmuladd'])
@pytest.mark.parametrize('attributes,call_flags,call_attributes,error', [
    ('"denormal-fp-math"="ieee,dynamic"', '', '', 'dynamic input denormal mode'),
    ('"denormal-fp-math"="dynamic,ieee"', '', '', 'dynamic output denormal mode'),
    ('strictfp', '', '', 'strictfp floating fused multiply-add'),
    ('', '', 'strictfp', 'strictfp floating fused multiply-add'),
    ('', 'afn ', '', 'fast-math'),
])
def test_fma_rejects_unsupported_modes(intrinsic, attributes, call_flags, call_attributes, error):
    source = fma_ir(64, attributes, call_flags, call_attributes).replace('@llvm.fma.', f'@llvm.{intrinsic}.')
    with pytest.raises(LLVMError, match=error):
        compile_ir(source, optimize=True)


def half_fma_reference(a, b, c):
    """Round the exact sum of a product and an addend to binary16."""
    sign_bit = 0x8000
    infinity = 0x7c00
    quiet_nan = 0x7e00
    x, y, z = (bits & 0x7fff for bits in (a, b, c))
    product_sign = (a ^ b) & sign_bit
    if max(x, y, z) > infinity:
        return quiet_nan
    if infinity in (x, y):
        if min(x, y) == 0 or (z == infinity and product_sign != (c & sign_bit)):
            return quiet_nan
        return product_sign | infinity
    if z == infinity:
        return c

    def units(bits):
        magnitude = bits & 0x7fff
        exponent, fraction = divmod(magnitude, 1024)
        # All finite binary16 values are multiples of 2**-24.
        significand = (1024 + fraction) << (exponent - 1) if exponent else fraction
        return -significand if bits & sign_bit else significand

    exact = units(a) * units(b) + (units(c) << 24)
    if exact == 0:
        return product_sign & c
    sign = sign_bit if exact < 0 else 0
    # The exact result is in units of 2**-48. The minimum output spacing is 2**-24.
    shift = max(24, abs(exact).bit_length() - 11)
    quantum = 1 << shift
    retained, discarded = divmod(abs(exact), quantum)
    if 2 * discarded > quantum or (2 * discarded == quantum and retained & 1):
        retained += 1
    exponent = shift - 23
    if retained == 2048:
        retained = 1024
        exponent += 1
    if retained < 1024:
        return sign | retained
    if exponent >= 31:
        return sign | infinity
    return sign | (exponent << 10) | (retained - 1024)


@pytest.mark.parametrize('intrinsic,binary', [('fma', False), ('fmuladd', True)])
def test_half_fused_rounds_exact_product_sum_once(intrinsic, binary, tmp_path):
    source = fma_ir(16).replace('@llvm.fma.', f'@llvm.{intrinsic}.')
    boundary = (0, 0x8000, 0x7c00, 0xfc00, 0x7c01, 0x3c00, 0xbc00, 1)
    rng = random.Random(627)
    cases = list(product(boundary, repeat=3))
    cases += [tuple(rng.getrandbits(16) for _ in range(3)) for _ in range(256)]
    cases += [
        (0x3c01, 0x3bfe, 0xbc00),  # Cancellation exposes the low product bits.
        (0x7bff, 0x4000, 0xfbff),  # The exact product alone would overflow.
        (0x3c01, 0x3e00, 1),      # A subnormal addend tips a halfway product.
        (0x3c01, 0x3e00, 0x8001),
        (1, 0x3800, 1),           # A subnormal halfway result rounds to even.
        (0x8001, 0x3800, 0),      # A negative halfway result rounds to -0.
        (0x7bff, 0x3c00, 0x4c00),  # The overflow midpoint rounds to infinity.
    ]
    with font(tmp_path, bitcode(source) if binary else source, optimize=binary) as machine:
        assert machine.manifest['floating_bit_intrinsics'] == [f'llvm.{intrinsic}.f16']
        for args in cases:
            assert machine.invoke(*args) == half_fma_reference(*args), tuple(map(hex, args))


@pytest.mark.parametrize('intrinsic', ['fma', 'fmuladd'])
def test_half_vector_fused_keeps_lane_poison_local(intrinsic, tmp_path):
    source = f'''declare <3 x half> @llvm.{intrinsic}.v3f16(<3 x half>, <3 x half>, <3 x half>)
    define i16 @compute(i16 %bits, i32 %lane) {{
        %x = bitcast i16 %bits to half
        %a = insertelement <3 x half> <half poison, half 0xH3C01, half 0xH3C01>, half %x, i32 0
        %fused = call <3 x half> @llvm.{intrinsic}.v3f16(<3 x half> %a,
            <3 x half> <half 0xH3BFE, half 0xH3E00, half 0xH3E00>,
            <3 x half> <half 0xHBC00, half 0xH8001, half poison>)
        %value = extractelement <3 x half> %fused, i32 %lane
        %result = bitcast half %value to i16
        ret i16 %result
    }}'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(0x3c01, 0) == 0x8010
        assert machine.invoke(0x3c01, 1) == 0x3e01
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x3c01, 2)


@pytest.mark.parametrize('mode,added,negative', [
    ('ieee', 2, 0x8200),
    ('ieee,preserve-sign', 0, 0x8200),
    ('preserve-sign,ieee', 0, 0x8000),
    ('positive-zero,ieee', 0, 0),
])
def test_half_fused_uses_generic_denormal_modes(mode, added, negative, tmp_path):
    attributes = f'"denormal-fp-math"="{mode}" "denormal-fp-math-f32"="dynamic,dynamic"'
    with font(tmp_path, fma_ir(16, attributes)) as machine:
        assert machine.invoke(1, 0x3800, 1) == added
        assert machine.invoke(0x8400, 0x3800, 0) == negative


def test_half_fused_preserves_numeric_origins_and_drops_nan_origins(tmp_path):
    source = '''declare half @llvm.fma.f16(half, half, half)
    define i32 @compute(i32 %value, i1 %invalid) {
        %p = alloca i32
        store i32 %value, ptr %p
        %address = ptrtoint ptr %p to i64
        %high = lshr i64 %address, 32
        %id = trunc i64 %high to i16
        %nan = or i16 %id, 31744
        %bits = select i1 %invalid, i16 %nan, i16 %id
        %input = bitcast i16 %bits to half
        %fused = call half @llvm.fma.f16(half %input, half 0xH3C00, half 0xH0000)
        %result = bitcast half %fused to i16
        %low = and i16 %result, 511
        %add_one = zext i1 %invalid to i16
        %object = or i16 %low, %add_one
        %wide = zext i16 %object to i64
        %restored = shl i64 %wide, 32
        %q = inttoptr i64 %restored to ptr
        %r = load i32, ptr %q
        ret i32 %r
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(42, 0) == 42
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(42, 1)


def test_clang_fma_bitcode_reproduces_font(tmp_path):
    source = HERE / 'examples/clang-floating-fma.bc'
    bundled = HERE / 'fonts/clang_floating_fma.ttf'
    options = demo_options(source.with_suffix('.ll').name)
    with font(tmp_path, source, function='floating_fma', **options) as machine:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest == {**manifest, 'llvm_version': list(llvm.llvm_version_info)}
        assert machine.invoke(0x3f800001, 0x3f7ffffe, 0xbf800000) == float_bits(-2.0**-46, 32)
