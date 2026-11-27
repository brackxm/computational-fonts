# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Constrained floating-point rounding through integer entry registers."""

import math
import struct

import pytest

from test_bits_hints import bitcode
from test_floating_integer import FLOATS, float_bits
from test_floating_integer_round import OPERATIONS as INTEGER_OPERATIONS, rounded_integer, rounding_cases
from test_floating_round import OPERATIONS as FLOAT_OPERATIONS, reference
from test_llvm import LLVMError, WasmTrap, compile_ir, font
from test_vectors import native_vector


MODE_OPERATIONS = ('rint', 'nearbyint', 'lrint', 'llrint')


def rounding_ir(operation, width, *, lanes=0, integer_width=None, attributes='strictfp',
                rounding='round.tonearest', exceptions='fpexcept.ignore'):
    floating = FLOATS[width][0]
    bits = f'i{width}'
    shape = f'v{lanes}' if lanes else ''
    if lanes:
        floating, bits = (f'<{lanes} x {typ}>' for typ in (floating, bits))
    overload = f'{shape}f{width}'
    result = f'i{integer_width}' if integer_width is not None else floating
    if integer_width is not None:
        if lanes:
            result = f'<{lanes} x {result}>'
        overload = f'{shape}i{integer_width}.{overload}'
    intrinsic = f'llvm.experimental.constrained.{operation}.{overload}'
    controls = [rounding, exceptions] if operation in MODE_OPERATIONS else [exceptions]
    signature = ', '.join([floating] + ['metadata'] * len(controls))
    arguments = ', '.join([f'{floating} %value'] + [f'metadata !"{value}"' for value in controls])
    if integer_width is None:
        encode = f'%encoded = bitcast {result} %rounded to {bits}'
        return_type, returned = bits, '%encoded'
    else:
        encode = ''
        return_type, returned = result, '%rounded'
    return f'''declare {result} @{intrinsic}({signature})
    define {return_type} @compute({bits} %bits) {attributes} {{
        %value = bitcast {bits} %bits to {floating}
        %rounded = call {result} @{intrinsic}({arguments}) strictfp
        {encode}
        ret {return_type} {returned}
    }}'''


@pytest.mark.parametrize('operation', FLOAT_OPERATIONS)
@pytest.mark.parametrize('width,lanes', [(32, 0), (64, 3)])
def test_constrained_floating_rounding(operation, width, lanes, tmp_path):
    source = rounding_ir(operation, width, lanes=lanes)
    inputs = [float_bits(value, width) for value in (-0.25, -0.5, -0.75, -0.0, 0.0, 0.5, 1.5, 2.5, math.inf)]
    inputs.extend([1 << (width - 1) | 1, float_bits(math.nan, width)])
    with font(tmp_path, bitcode(source) if lanes else source, optimize=True) as machine:
        assert machine.manifest['optimization_skipped']['reason'] == 'floating-bit-operations'
        shape = f'v{lanes}' if lanes else ''
        assert machine.manifest['floating_bit_intrinsics'] == [
            f'llvm.experimental.constrained.{operation}.{shape}f{width}'
        ]
        for index in range(0, len(inputs), lanes or 1):
            group = tuple(inputs[(index + lane) % len(inputs)] for lane in range(lanes or 1))
            values = tuple(struct.unpack(FLOATS[width][1], raw.to_bytes(width // 8, 'big'))[0] for raw in group)
            expected = tuple(reference(operation, raw, value, width) for raw, value in zip(group, values))
            assert machine.invoke(*group) == (expected if lanes else expected[0])


@pytest.mark.parametrize('operation', INTEGER_OPERATIONS)
@pytest.mark.parametrize('width', [32, 64])
def test_constrained_integer_rounding_matches_native(operation, width, tmp_path):
    result_width = 64 if operation.startswith('ll') else 32
    source = rounding_ir(operation, width, integer_width=result_width)
    with native_vector(tmp_path, source, link_flags=('-lm',)) as native, font(
        tmp_path, bitcode(source), optimize=True
    ) as machine:
        for raw in rounding_cases(width, result_width):
            expected = rounded_integer(operation, raw, width, result_width)
            if expected is not None:
                assert native(raw) == expected
            assert machine.invoke(raw) == (expected or 0)


def test_constrained_rounding_uses_static_input_denormal_mode(tmp_path):
    attributes = 'strictfp "denormal-fp-math"="dynamic,dynamic" "denormal-fp-math-f32"="dynamic,positive-zero"'
    source = rounding_ir('floor', 32, attributes=attributes)
    with font(tmp_path, source) as machine:
        assert machine.invoke(0x80000001) == 0
        assert machine.invoke(0x80000000) == 0x80000000


def test_constrained_integer_rounding_ignores_denormal_mode(tmp_path):
    attributes = 'strictfp "denormal-fp-math"="dynamic"'
    source = rounding_ir('lrint', 32, integer_width=7, attributes=attributes)
    with font(tmp_path, source) as machine:
        assert machine.invoke(0x80000001) == 0
        assert machine.invoke(float_bits(-1.5, 32)) == 126
        assert machine.invoke(float_bits(63.5, 32)) == 0


def test_constrained_rounding_propagates_poison_per_lane(tmp_path):
    source = '''declare <2 x float> @llvm.experimental.constrained.floor.v2f32(<2 x float>, metadata)
    define i32 @compute(i32 %index) strictfp {
        %r = call <2 x float> @llvm.experimental.constrained.floor.v2f32(
            <2 x float> <float -0.5, float poison>, metadata !"fpexcept.ignore") strictfp
        %lane = extractelement <2 x float> %r, i32 %index
        %encoded = bitcast float %lane to i32
        ret i32 %encoded
    }'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == float_bits(-1.0, 32)
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


@pytest.mark.parametrize('operation,kwargs,error', [
    ('ceil', dict(exceptions='fpexcept.strict'), 'requires fpexcept.ignore'),
    ('nearbyint', dict(rounding='round.upward'), 'requires round.tonearest'),
    ('rint', dict(rounding='round.dynamic'), 'requires round.tonearest'),
    ('llround', dict(integer_width=64, exceptions='fpexcept.maytrap'), 'requires fpexcept.ignore'),
    ('lrint', dict(integer_width=32, rounding='round.downward'), 'requires round.tonearest'),
    ('round', dict(attributes='strictfp "denormal-fp-math"="ieee,dynamic"'), 'dynamic input denormal mode'),
])
def test_constrained_rounding_rejects_unsupported_environment(operation, kwargs, error):
    with pytest.raises(LLVMError, match=error):
        compile_ir(rounding_ir(operation, 32, **kwargs))


@pytest.mark.parametrize('operation', INTEGER_OPERATIONS)
def test_constrained_integer_rounding_is_scalar_in_llvm_20(operation):
    with pytest.raises(LLVMError, match='Intrinsic does not support vectors'):
        compile_ir(rounding_ir(operation, 32, lanes=2, integer_width=32))
