# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Ordered LLVM sum and product reductions with explicit start values."""

import json
import random

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, evaluate, font
from build_examples import demo_options
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_integer import FLOATS, float_bits
from test_vectors import native_vector
from fontcircuit.gsub.circuit import ResourceLimit


def arithmetic_reduce_ir(width, lanes, operation, *, attributes='', flags=''):
    typ = FLOATS[width][0]
    integers = f'<{lanes} x i{width}>'
    vector = f'<{lanes} x {typ}>'
    intrinsic = f'@llvm.vector.reduce.{operation}.v{lanes}f{width}'
    return f'''declare {typ} {intrinsic}({typ}, {vector})
    define i{width} @compute(i{width} %initial, {integers} %bits) {attributes} {{
        %start = bitcast i{width} %initial to {typ}
        %values = bitcast {integers} %bits to {vector}
        %reduced = call {flags}{typ} {intrinsic}({typ} %start, {vector} %values)
        %result = bitcast {typ} %reduced to i{width}
        ret i{width} %result
    }}'''


@pytest.mark.parametrize('width', [16, 32, 64])
@pytest.mark.parametrize('operation', ['fadd', 'fmul'])
def test_ordered_reduction_matches_native(width, operation, tmp_path):
    source = arithmetic_reduce_ir(width, 2, operation)
    input_data = source if width == 32 else bitcode(source)
    program = compile_ir(input_data, optimize=width == 64)
    sign = 1 << (width - 1)
    infinity = float_bits(float('inf'), width)
    preferred_nan = float_bits(float('nan'), width)
    inputs = payloads(width)
    rng = random.Random(444 + width)
    cases = [(value, inputs[-index - 1], inputs[index // 2]) for index, value in enumerate(inputs)]
    cases += [tuple(rng.getrandbits(width) for _ in range(3)) for _ in range(72)]
    with native_vector(tmp_path, source) as native, font(
        tmp_path, input_data, optimize=width == 64
    ) as machine:
        assert machine.manifest['floating_bit_intrinsics'] == [f'llvm.vector.reduce.{operation}.v2f{width}']
        for index, args in enumerate(cases):
            expected = native(*args)
            if (expected & (sign - 1)) > infinity:
                expected = preferred_nan
            assert evaluate(program, args) == ((expected,), set()), tuple(map(hex, args))
            if index % 8 == 0:
                assert machine.invoke(*args) == expected, tuple(map(hex, args))
        if operation == 'fadd':
            significance = float_bits(2.0**{16: 11, 32: 24, 64: 53}[width], width)
            one = float_bits(1.0, width)
            assert machine.invoke(significance, one, significance | sign) == 0
            assert machine.invoke(significance, significance | sign, one) == one
            assert machine.invoke(sign, sign, sign) == sign
        else:
            half, two = float_bits(0.5, width), float_bits(2.0, width)
            largest = infinity - 1
            assert machine.invoke(largest, two, half) == infinity
            assert machine.invoke(largest, half, two) == largest
            assert machine.invoke(1, half, two) == 0
            assert machine.invoke(1, two, half) == 1


@pytest.mark.parametrize('mode', ['positive-zero,ieee', 'ieee,positive-zero'])
def test_ordered_sum_applies_denormal_mode_at_each_step(mode, tmp_path):
    source = arithmetic_reduce_ir(32, 2, 'fadd', attributes=f'"denormal-fp-math"="{mode}"')
    with font(tmp_path, source) as machine:
        assert machine.invoke(0x00800000, 0x80800001, 0x00800000) == 0x00800000


@pytest.mark.parametrize('mode,expected', [
    ('positive-zero,ieee', 0),
    ('ieee,positive-zero', 0),
    ('preserve-sign,ieee', 0x80000000),
    ('ieee,preserve-sign', 0x80000000),
    ('ieee', 0x80800000),
])
def test_ordered_product_applies_denormal_mode_at_each_step(mode, expected, tmp_path):
    source = arithmetic_reduce_ir(32, 2, 'fmul', attributes=f'"denormal-fp-math"="{mode}"')
    with font(tmp_path, source) as machine:
        assert machine.invoke(0x80800000, 0x3f000000, 0x40000000) == expected


@pytest.mark.parametrize('operation', ['fadd', 'fmul'])
def test_ordered_reduction_propagates_poison_in_start_and_lanes(operation, tmp_path):
    intrinsic = f'@llvm.vector.reduce.{operation}.v1f32'
    source = f'''declare float {intrinsic}(float, <1 x float>)
    define i32 @compute(i1 %poison_start, i1 %poison_lane) {{
        %start = select i1 %poison_start, float poison, float 2.0
        %lane = select i1 %poison_lane, float poison, float 3.0
        %values = insertelement <1 x float> poison, float %lane, i32 0
        %reduced = call float {intrinsic}(float %start, <1 x float> %values)
        %bits = bitcast float %reduced to i32
        ret i32 %bits
    }}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0, 0) == float_bits(5.0 if operation == 'fadd' else 6.0, 32)
        for args in ((1, 0), (0, 1), (1, 1)):
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(*args)


@pytest.mark.parametrize('operation', ['fadd', 'fmul'])
def test_reassociation_remains_outside_the_ordered_profile(operation):
    with pytest.raises(LLVMError, match='fast-math'):
        compile_ir(arithmetic_reduce_ir(32, 2, operation, flags='reassoc '), optimize=True)


def test_large_dynamic_binary64_product_is_budgeted():
    with pytest.raises(ResourceLimit, match='max_gates'):
        compile_ir(arithmetic_reduce_ir(64, 16, 'fmul'))


@pytest.mark.parametrize('function,inputs,expected', [
    ('floating_reduce_sum', (1266679808, 1065353216, 3414163456), 0),
    ('floating_reduce_product', (2139095039, 1073741824, 1056964608), 2139095040),
])
def test_clang_ordered_reduction_bitcode_reproduces_font(function, inputs, expected, tmp_path):
    source = HERE / 'examples/clang-floating-reduce-ordered.bc'
    bundled = HERE / 'fonts' / f'clang_{function}.ttf'
    with font(tmp_path, source, function=function, **demo_options(source.with_suffix('.ll').name)) as machine:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest == {**manifest, 'llvm_version': list(llvm.llvm_version_info)}
        assert machine.invoke(*inputs) == expected
