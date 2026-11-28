# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Binary16 subtraction with exact payloads and lane-local poison."""

from itertools import product
import random

import pytest

from test_llvm import LLVMError, WasmTrap, compile_ir, font
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_vectors import native_vector


def subtraction_ir(lanes=1, attributes='', flags=''):
    bits, floating = ('i16', 'half') if lanes == 1 else (f'<{lanes} x i16>', f'<{lanes} x half>')
    return f'''define {bits} @compute({bits} %x, {bits} %y) {attributes} {{
        %left = bitcast {bits} %x to {floating}
        %right = bitcast {bits} %y to {floating}
        %difference = fsub {flags}{floating} %left, %right
        %result = bitcast {floating} %difference to {bits}
        ret {bits} %result
    }}'''


@pytest.mark.parametrize('lanes', [1, 3])
@pytest.mark.parametrize('binary', [False, True])
def test_binary16_subtraction_matches_native(lanes, binary, tmp_path):
    source = subtraction_ir(lanes)
    rng = random.Random(752)
    pairs = list(product(payloads(16), repeat=2))
    pairs += [(rng.getrandbits(16), rng.getrandbits(16)) for _ in range(128)]
    for _ in range(80):
        left = rng.randrange(0x0400, 0x7c00)
        right = left + rng.randrange(-7, 8)
        sign = rng.choice((0, 0x8000))
        pairs.append((left | sign, right | sign))

    with native_vector(tmp_path, source) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=binary
    ) as machine:
        for offset in range(0, len(pairs), lanes):
            arguments = pairs[offset:offset + lanes]
            if len(arguments) < lanes:
                arguments += [(0, 0)] * (lanes - len(arguments))
            left, right = zip(*arguments)
            raw = native(*left, *right)
            if lanes == 1:
                raw = (raw,)
            # Arithmetic permits different NaN payloads. The font uses the
            # preferred positive quiet NaN for every NaN result.
            expected = tuple(0x7e00 if (value & 0x7fff) > 0x7c00 else value for value in raw)
            assert machine.invoke(*left, *right) == (expected[0] if lanes == 1 else expected), arguments


def test_binary16_subtraction_rounds_at_signed_boundaries(tmp_path):
    cases = [
        (0x3c00, 0x0c00, 0x3c00),
        (0x3c00, 0x0c01, 0x3bff),
        (0x3bff, 0x0c00, 0x3bfe),
        (0x3c00, 0x3bff, 0x1000),
        (0x0400, 0x03ff, 0x0001),
        (0x03ff, 0x0400, 0x8001),
        (0x7bff, 0xcbff, 0x7bff),
        (0x7bff, 0xcc00, 0x7c00),
        (0xfbff, 0x4c00, 0xfc00),
        (0x8000, 0x0000, 0x8000),
        (0x8000, 0x8000, 0x0000),
        (0x3c00, 0x3c00, 0x0000),
        (0x7c00, 0x7c00, 0x7e00),
        (0xfc00, 0xfc00, 0x7e00),
        (0x7c00, 0xfc00, 0x7c00),
    ]
    with font(tmp_path, subtraction_ir()) as machine:
        for left, right, expected in cases:
            assert machine.invoke(left, right) == expected, (hex(left), hex(right))


@pytest.mark.parametrize('mode,negative,positive', [
    ('ieee', 0x8001, 1),
    ('ieee,preserve-sign', 0x8000, 0x0400),
    ('ieee,positive-zero', 0, 0x0400),
    ('preserve-sign,ieee', 0x8000, 0),
    ('positive-zero,ieee', 0, 0),
])
def test_binary16_subtraction_uses_generic_denormal_modes(mode, negative, positive, tmp_path):
    attributes = f'"denormal-fp-math"="{mode}" "denormal-fp-math-f32"="dynamic"'
    with font(tmp_path, bitcode(subtraction_ir(attributes=attributes))) as machine:
        assert machine.invoke(0x8001, 0) == negative
        assert machine.invoke(0x0400, 0x03ff) == positive
        assert machine.invoke(0x8000, 0) == 0x8000


def test_binary16_subtraction_propagates_poison_per_lane(tmp_path):
    source = '''define i16 @compute(i2 %index) {
        %difference = fsub <3 x half> <half 1.0, half poison, half 1.0>, <half 1.0, half 0.0, half poison>
        %lane = extractelement <3 x half> %difference, i2 %index
        %result = bitcast half %lane to i16
        ret i16 %result
    }'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0) == 0
        for lane in (1, 2):
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(lane)


@pytest.mark.parametrize('attributes,flags,error', [
    ('strictfp', '', 'strictfp floating addition and subtraction'),
    ('"denormal-fp-math"="ieee,dynamic"', '', 'dynamic input denormal mode'),
    ('"denormal-fp-math"="dynamic,ieee"', '', 'dynamic output denormal mode'),
    ('', 'reassoc ', 'fast-math'),
])
def test_binary16_subtraction_rejects_unsupported_environment(attributes, flags, error):
    with pytest.raises(LLVMError, match=error):
        compile_ir(subtraction_ir(attributes=attributes, flags=flags), optimize=True)
