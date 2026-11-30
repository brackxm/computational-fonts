# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Binary32 remainder in VP lanes with shared vector mask and length semantics."""

import pytest

from test_llvm import LLVMError, Limits, ResourceLimit, build, compile_ir, evaluate, font
from test_bits_hints import bitcode
from test_floating_remainder import preferred_nan, remainder_ir
from test_vectors import native_vector


def vp_remainder_ir(lanes=1, *, width=32, disable_tail=False, attributes='', flags='', call_attributes=''):
    ints, floats = f'<{lanes} x i{width}>', f'<{lanes} x {"float" if width == 32 else "double"}>'
    mask, lengths = f'<{lanes} x i1>', f'<{lanes} x i32>'
    operation = f'@llvm.vp.frem.v{lanes}f{width}'
    indices = ', '.join(f'i32 {lane}' for lane in range(lanes))
    mask_argument = 'i1 %first' if disable_tail else f'{mask} %mask'
    fixed_mask = f'%mask = insertelement {mask} zeroinitializer, i1 %first, i32 0' if disable_tail else ''
    return f'''declare {floats} {operation}({floats}, {floats}, {mask}, i32)
    define {ints} @compute({ints} %x, {ints} %y, {mask_argument}, i32 %evl) {attributes} {{
        %a = bitcast {ints} %x to {floats}
        %b = bitcast {ints} %y to {floats}
        {fixed_mask}
        %r = call {flags}{floats} {operation}({floats} %a, {floats} %b, {mask} %mask, i32 %evl) {call_attributes}
        %bits = bitcast {floats} %r to {ints}
        %length_lane = insertelement {lengths} poison, i32 %evl, i32 0
        %length = shufflevector {lengths} %length_lane, {lengths} poison, {lengths} zeroinitializer
        %within = icmp ult {lengths} <{indices}>, %length
        %active = and {mask} %within, %mask
        %result = select {mask} %active, {ints} %bits, {ints} zeroinitializer
        ret {ints} %result
    }}'''


CASES = [
    (0x40e00000, 0x40000000),
    (0xc0800000, 0x40000000),
    (0x7f7fffff, 0x00800001),
    (0x7f7fffff, 0x007ffffd),
    (0x00800000, 0x007fffff),
    (0xc0500000, 0x7f800000),
    (0x3f800000, 0x80000000),
    (0x7f800000, 0x3f800000),
    (0x3f800000, 0x7f800001),
]


def test_vp_remainder_dynamic_lane_matches_native(tmp_path):
    source = vp_remainder_ir()
    program = compile_ir(bitcode(source), optimize=True)
    with native_vector(tmp_path, remainder_ir(), link_flags=('-lm',)) as native:
        for a, b in CASES:
            expected = preferred_nan(native(a, b))
            assert evaluate(program, (a, b, 1, 1)) == ((expected,), set())
            assert evaluate(program, (a, b, 0, 1)) == ((0,), set())
            assert evaluate(program, (a, b, 1, 0)) == ((0,), set())


def test_vp_remainder_shapes_with_statically_disabled_second_lane(tmp_path):
    source = vp_remainder_ir(2, disable_tail=True)
    with font(tmp_path, source) as machine, native_vector(
        tmp_path, remainder_ir(), link_flags=('-lm',)
    ) as native:
        assert machine.manifest['vp_intrinsics'] == ['llvm.vp.frem.v2f32']
        for a, b in CASES:
            args = a, 0x7f800000, b, 0, 1, 2
            assert machine.invoke(*args) == (preferred_nan(native(a, b)), 0)
        assert machine.invoke(0x40e00000, 0, 0x40000000, 0, 0, 2) == (0, 0)
        assert machine.invoke(0x40e00000, 0, 0x40000000, 0, 1, 0) == (0, 0)


def test_vp_remainder_propagates_poison_in_enabled_lanes_and_controls():
    source = '''declare <2 x float> @llvm.vp.frem.v2f32(<2 x float>, <2 x float>, <2 x i1>, i32)
    define i32 @compute(i1 %lane, i1 %enable_tail, i1 %poison_mask, i1 %poison_length, i32 %evl) {
        %length = select i1 %poison_length, i32 poison, i32 %evl
        %tail = select i1 %poison_mask, i1 poison, i1 %enable_tail
        %mask = insertelement <2 x i1> <i1 true, i1 poison>, i1 %tail, i32 1
        %values = call <2 x float> @llvm.vp.frem.v2f32(<2 x float> <float 7.0, float 0.0>,
            <2 x float> <float 2.0, float poison>, <2 x i1> %mask, i32 %length)
        %selected = extractelement <2 x float> %values, i1 %lane
        %bits = bitcast float %selected to i32
        ret i32 %bits
    }'''
    program = compile_ir(source)
    assert evaluate(program, (0, 1, 1, 0, 1)) == ((0x3f800000,), set())
    assert evaluate(program, (0, 1, 0, 0, 2)) == ((0x3f800000,), set())
    for args, trap in [
        ((1, 1, 0, 0, 2), 'poison_result'),
        ((1, 0, 0, 0, 2), 'poison_result'),
        ((1, 1, 0, 0, 1), 'poison_result'),
        ((0, 1, 1, 0, 2), 'unsupported_poison_vp_control'),
        ((0, 1, 0, 1, 1), 'unsupported_poison_vp_control'),
        ((0, 1, 0, 0, 3), 'undefined_behavior'),
        ((0, 1, 0, 0, 0xffffffff), 'undefined_behavior'),
    ]:
        assert f'trap.{trap}' in evaluate(program, args)[1]


@pytest.mark.parametrize('attributes,expected', [
    ('', 0x80000002),
    ('"denormal-fp-math"="preserve-sign,ieee"', 0x80000000),
    ('"denormal-fp-math"="positive-zero,ieee"', 0),
    ('"denormal-fp-math"="ieee,preserve-sign"', 0x7fc00000),
    ('"denormal-fp-math"="ieee,positive-zero"', 0x7fc00000),
    ('"denormal-fp-math"="positive-zero" "denormal-fp-math-f32"="ieee"', 0x80000002),
])
def test_vp_remainder_applies_static_denormal_modes(attributes, expected):
    program = compile_ir(vp_remainder_ir(attributes=attributes))
    assert evaluate(program, (0x80800000, 3, 1, 1)) == ((expected,), set())
    assert evaluate(program, (0x80800000, 3, 0, 1)) == ((0,), set())


@pytest.mark.parametrize('options,error', [
    ({'width': 64}, 'binary64 remainder requires literal divisors or two binary32 extensions'),
    ({'attributes': 'strictfp'}, 'strictfp VP frem'),
    ({'call_attributes': 'strictfp'}, 'strictfp VP frem'),
    ({'attributes': '"denormal-fp-math"="ieee,dynamic"'}, 'dynamic input denormal mode'),
    ({'attributes': '"denormal-fp-math"="dynamic,ieee"'}, 'dynamic output denormal mode'),
    ({'flags': 'nnan '}, 'fast-math'),
])
def test_vp_remainder_rejects_unsupported_widths_and_modes(options, error):
    with pytest.raises(LLVMError, match=error):
        compile_ir(vp_remainder_ir(**options), optimize=True)


def test_vp_remainder_is_bounded_for_two_independently_dynamic_lanes(tmp_path):
    source = vp_remainder_ir(2)
    with pytest.raises(ResourceLimit, match='max_gates=24000'):
        compile_ir(source)
    with pytest.raises(ResourceLimit, match='GSUB lookup layout capacity exceeded'):
        build(source, tmp_path/'too-large.ttf', limits=Limits(max_gates=32000))
