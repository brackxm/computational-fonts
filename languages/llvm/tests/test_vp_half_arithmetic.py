# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Fixed-vector binary16 arithmetic with LLVM vector predication."""

import pytest

from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_llvm import LLVMError, WasmTrap, compile_ir, evaluate, font
from test_vectors import native_vector


BINARY_OPERATIONS = ('fadd', 'fsub', 'fmul', 'fdiv', 'frem')


def arithmetic_ir(operation, *, native=False, attributes='', call_attributes='', flags=''):
    intrinsic = f'@llvm.vp.{operation}.v2f16'
    declaration = ''
    if native:
        arithmetic = f'{operation} <2 x half> %left, %right'
    else:
        declaration = f'declare <2 x half> {intrinsic}(<2 x half>, <2 x half>, <2 x i1>, i32)'
        arithmetic = (f'call {flags}<2 x half> {intrinsic}(<2 x half> %left, <2 x half> %right, '
                      f'<2 x i1> %mask, i32 %evl) {call_attributes}')
    return f'''{declaration}
define <2 x i16> @compute(<2 x i16> %a, <2 x i16> %b, <2 x i1> %mask, i32 %evl) {attributes} {{
    %left = bitcast <2 x i16> %a to <2 x half>
    %right = bitcast <2 x i16> %b to <2 x half>
    %value = {arithmetic}
    %bits = bitcast <2 x half> %value to <2 x i16>
    %length = insertelement <2 x i32> poison, i32 %evl, i32 0
    %lengths = shufflevector <2 x i32> %length, <2 x i32> poison, <2 x i32> zeroinitializer
    %prefix = icmp ult <2 x i32> <i32 0, i32 1>, %lengths
    %enabled = and <2 x i1> %prefix, %mask
    %result = select <2 x i1> %enabled, <2 x i16> %bits, <2 x i16> zeroinitializer
    ret <2 x i16> %result
}}'''


@pytest.mark.parametrize('operation', BINARY_OPERATIONS)
@pytest.mark.parametrize('binary', [False, True])
def test_vp_half_arithmetic_matches_native_per_lane(operation, binary, tmp_path):
    source = arithmetic_ir(operation)
    reference = arithmetic_ir(operation, native=True)
    values = payloads(16)
    pairs = [(left, values[(i * 3 + 4) % len(values)]) for i, left in enumerate(values)]
    pairs += [
        (0x3c00, 0x1000), (0x3c01, 0x1000), (0x7bff, 0x7bff), (0x7bff, 0x3fff),
        (0x8400, 3), (0x8001, 0x3800), (0xfbff, 1), (0x8000, 0x8000), (0x3c00, 0x8000),
    ]
    with native_vector(tmp_path, reference, link_flags=('-lm',)) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=binary
    ) as machine:
        assert machine.manifest['vp_intrinsics'] == [f'llvm.vp.{operation}.v2f16']
        for index, (left0, right0) in enumerate(pairs):
            left1, right1 = pairs[(index + 9) % len(pairs)]
            for mask0, mask1, evl in [(1, 1, 2), (0, 1, 2), (1, 1, 1), (1, 0, 0)]:
                args = left0, left1, right0, right1, mask0, mask1, evl
                expected = tuple(0x7e00 if (bits & 0x7fff) > 0x7c00 else bits for bits in native(*args))
                assert machine.invoke(*args) == expected, args


@pytest.mark.parametrize('operation,expected', [
    ('fadd', 0x4700), ('fsub', 0x4200), ('fmul', 0x4900), ('fdiv', 0x4100), ('frem', 0x3c00),
])
def test_vp_half_arithmetic_poison_is_lane_local(operation, expected, tmp_path):
    name = f'@llvm.vp.{operation}.v2f16'
    source = f'''declare <2 x half> {name}(<2 x half>, <2 x half>, <2 x i1>, i32)
define i16 @compute(i1 %lane, i1 %enable, i1 %poison_mask, i1 %poison_evl, i32 %evl) {{
    %second = select i1 %poison_mask, i1 poison, i1 %enable
    %mask = insertelement <2 x i1> <i1 true, i1 poison>, i1 %second, i32 1
    %length = select i1 %poison_evl, i32 poison, i32 %evl
    %result = call <2 x half> {name}(<2 x half> <half 5.0, half poison>,
        <2 x half> <half 2.0, half 0.0>, <2 x i1> %mask, i32 %length)
    %selected = extractelement <2 x half> %result, i1 %lane
    %bits = bitcast half %selected to i16
    ret i16 %bits
}}'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0, 1, 1, 0, 1) == expected
        assert machine.invoke(0, 0, 0, 0, 2) == expected
        assert machine.invoke(0, 1, 0, 0, 2) == expected
        for args, trap in [
            ((1, 1, 1, 0, 1), 'poison_result'),             # tail
            ((1, 0, 0, 0, 2), 'poison_result'),             # masked off
            ((1, 1, 0, 0, 2), 'poison_result'),             # active poisoned input
            ((0, 1, 1, 0, 2), 'unsupported_poison_vp_control'),
            ((0, 1, 0, 1, 2), 'unsupported_poison_vp_control'),
            ((0, 1, 0, 0, 3), 'undefined_behavior'),
        ]:
            with pytest.raises(WasmTrap, match=trap):
                machine.invoke(*args)


@pytest.mark.parametrize('modes,expected', [
    ('ieee', (0x8400, 0x8200)),
    ('ieee,preserve-sign', (0x8000, 0x8200)),
    ('preserve-sign,ieee', (0x8400, 0x8000)),
    ('positive-zero,ieee', (0x8400, 0)),
])
def test_vp_half_arithmetic_uses_generic_denormal_modes(modes, expected):
    attributes = f'"denormal-fp-math"="{modes}" "denormal-fp-math-f32"="dynamic"'
    program = compile_ir(arithmetic_ir('fmul', attributes=attributes))
    assert evaluate(program, (0x8001, 0x8400, 0x6400, 0x3800, 1, 1, 2)) == (expected, set())


@pytest.mark.parametrize('options,error', [
    ({'attributes': '"denormal-fp-math"="ieee,dynamic"'}, 'dynamic input denormal mode'),
    ({'attributes': '"denormal-fp-math"="dynamic,ieee"'}, 'dynamic output denormal mode'),
    ({'attributes': 'strictfp'}, 'strictfp VP fadd'),
    ({'call_attributes': 'strictfp'}, 'strictfp VP fadd'),
    ({'flags': 'nnan '}, 'fast-math'),
])
def test_vp_half_arithmetic_rejects_unsupported_environment(options, error):
    with pytest.raises(LLVMError, match=error):
        compile_ir(arithmetic_ir('fadd', **options), optimize=True)
