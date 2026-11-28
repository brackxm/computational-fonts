# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Signed integer rounders across LLVM types, ties, and invalid conversions."""

import math
import struct

import pytest

from test_llvm import LLVMError, WasmTrap, compile_ir, font
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_integer import FLOATS, float_bits
from test_masked_memory import encode
from test_vectors import native_vector


OPERATIONS = ('lround', 'llround', 'lrint', 'llrint')


def integer_round_ir(operation, width, result_width, *, lanes=0, attributes='', call_attributes='', reference=False):
    prefix = f'v{lanes}' if lanes else ''
    typ = FLOATS[width][0]
    bits, result = f'i{width}', f'i{result_width}'
    if lanes:
        typ, bits, result = (f'<{lanes} x {value}>' for value in (typ, bits, result))
    if reference:
        policy = 'round' if operation in ('lround', 'llround') else 'roundeven'
        declaration = f'declare {typ} @llvm.{policy}.{prefix}f{width}({typ})'
        conversion = f'%rounded = call {typ} @llvm.{policy}.{prefix}f{width}({typ} %input)\n'
        conversion += f'%result = fptosi {typ} %rounded to {result}'
    else:
        name = f'llvm.{operation}.{prefix}i{result_width}.{prefix}f{width}'
        declaration = f'declare {result} @{name}({typ})'
        conversion = f'%result = call {result} @{name}({typ} %input) {call_attributes}'
    return f'''{declaration}
    define {result} @compute({bits} %bits) {attributes} {{
        %input = bitcast {bits} %bits to {typ}
        {conversion}
        ret {result} %result
    }}'''


def rounded_integer(operation, raw, width, result_width):
    value = struct.unpack(FLOATS[width][1], raw.to_bytes(width // 8, 'big'))[0]
    if not math.isfinite(value):
        return None
    if operation in ('lround', 'llround'):
        fraction, whole = math.modf(abs(value))
        magnitude = int(whole) + int(fraction >= 0.5)
        integer = -magnitude if value < 0 else magnitude
    else:
        integer = round(value)
    bound = 1 << (result_width - 1)
    return integer & (2 * bound - 1) if -bound <= integer < bound else None


def rounding_cases(width, result_width):
    inputs = set(payloads(width))
    bound = 1 << (result_width - 1)
    for value in (0.5, 1.5, 2.5, 3.5, 17.5, bound, bound - 0.5, bound + 0.5):
        for sign in (-1, 1):
            raw = float_bits(sign * value, width)
            inputs.update((raw - 1, raw, raw + 1))
    return sorted(inputs)


@pytest.mark.parametrize('operation', OPERATIONS)
@pytest.mark.parametrize('width', [32, 64])
def test_scalar_integer_round_matches_native(operation, width, tmp_path):
    result_width = 64 if operation.startswith('ll') else 32
    source = integer_round_ir(operation, width, result_width)
    with native_vector(tmp_path, source, link_flags=('-lm',)) as native, font(
        tmp_path, bitcode(source) if width == 64 else source, optimize=width == 64
    ) as machine:
        for raw in rounding_cases(width, result_width):
            expected = rounded_integer(operation, raw, width, result_width)
            if expected is not None:
                assert native(raw) == expected, (operation, hex(raw))
            assert machine.invoke(raw) == (expected or 0), (operation, hex(raw))


@pytest.mark.parametrize('operation,width,result_width', [
    ('lround', 16, 7), ('llround', 16, 11), ('lrint', 16, 7), ('llrint', 16, 11),
    ('lround', 32, 1), ('llround', 64, 7), ('lrint', 32, 33), ('llrint', 64, 128),
])
def test_vector_integer_round_uses_requested_signed_width(operation, width, result_width, tmp_path):
    source = integer_round_ir(operation, width, result_width, lanes=2)
    native_source = integer_round_ir(operation, width, result_width, lanes=2, reference=True)
    cases = rounding_cases(width, result_width)
    with native_vector(tmp_path, native_source, link_flags=('-lm',)) as native, font(
        tmp_path, bitcode(source), optimize=True
    ) as machine:
        for lhs, rhs in zip(cases, reversed(cases)):
            results = [rounded_integer(operation, raw, width, result_width) for raw in (lhs, rhs)]
            expected = tuple(encode([value or 0 for value in results], result_width))
            assert machine.invoke(lhs, rhs) == expected
            # The native expansion uses fptosi and only serves as an oracle on
            # representable results.
            if None not in results:
                assert native(lhs, rhs) == expected


@pytest.mark.parametrize('operation', OPERATIONS)
def test_integer_round_distinguishes_invalid_inputs_from_poison(operation, tmp_path):
    suffix = f'llvm.{operation}.v3i64.v3f64'
    source = f'''declare <3 x i64> @{suffix}(<3 x double>)
    define i64 @compute(i32 %index) {{
        %r = call <3 x i64> @{suffix}(<3 x double> <double 3.25, double 0x7FF0000000000001, double poison>)
        %lane = extractelement <3 x i64> %r, i32 %index
        ret i64 %lane
    }}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == 3
        assert machine.invoke(1) == 0
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(2)


def test_integer_round_preserves_only_selected_valid_origins(tmp_path):
    source = '''declare <3 x i64> @llvm.lrint.v3i64.v3f64(<3 x double>)
    define i32 @compute(i32 %value, i32 %index) {
        %p = alloca i32
        store i32 %value, ptr %p
        %address = ptrtoint ptr %p to i64
        %float_addr = uitofp i64 %address to double
        %a = insertelement <3 x double> <double poison, double 4294967296.0, double poison>, double %float_addr, i32 0
        %float_bits = bitcast double %float_addr to i64
        %nan_bits = or i64 %float_bits, 9218868437227405313
        %nan = bitcast i64 %nan_bits to double
        %input = insertelement <3 x double> %a, double %nan, i32 2
        %converted = call <3 x i64> @llvm.lrint.v3i64.v3f64(<3 x double> %input)
        %raw = extractelement <3 x i64> %converted, i32 %index
        %bits = or i64 %raw, 4294967296
        %q = inttoptr i64 %bits to ptr
        %result = load i32, ptr %q
        ret i32 %result
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(71, 0) == 71
        for lane in (1, 2):
            with pytest.raises(WasmTrap, match='invalid_memory'):
                machine.invoke(71, lane)


@pytest.mark.parametrize('attributes,call_attributes', [('strictfp', ''), ('', 'strictfp')])
def test_integer_round_rejects_strictfp(attributes, call_attributes):
    source = integer_round_ir('lrint', 64, 64, attributes=attributes, call_attributes=call_attributes)
    with pytest.raises(LLVMError, match='strictfp'):
        compile_ir(source, optimize=True)


def test_integer_round_allows_irrelevant_dynamic_denormal_mode(tmp_path):
    source = integer_round_ir('lrint', 32, 32, attributes='"denormal-fp-math-f32"="dynamic"')
    with font(tmp_path, source) as machine:
        assert machine.invoke(1) == machine.invoke(0x80000001) == 0
