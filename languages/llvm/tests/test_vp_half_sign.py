# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Exact binary16 payloads and guarded poison for VP sign intrinsics."""

import pytest

from test_llvm import LLVMError, WasmTrap, compile_ir, font
from test_bits_hints import bitcode
from test_floating_bits import payloads


OPERATIONS = ('fneg', 'fabs', 'copysign')


@pytest.mark.parametrize('operation', OPERATIONS)
@pytest.mark.parametrize(('lanes', 'binary'), [(1, False), (4, True)])
def test_vp_half_sign_preserves_payload_bits(operation, lanes, binary, tmp_path):
    floats = f'<{lanes} x half>'
    integers = f'<{lanes} x i16>'
    mask_type = f'<{lanes} x i1>'
    intrinsic = f'llvm.vp.{operation}.v{lanes}f16'
    donor_type = f'{floats}, ' if operation == 'copysign' else ''
    donor_argument = f'{floats} %sign, ' if operation == 'copysign' else ''
    source = f'''declare {floats} @{intrinsic}({floats}, {donor_type}{mask_type}, i32)
define {integers} @compute({integers} %payloads, {integers} %donors, {mask_type} %mask, i32 %evl)
    strictfp "denormal-fp-math"="positive-zero" {{
  %mag = bitcast {integers} %payloads to {floats}
  %sign = bitcast {integers} %donors to {floats}
  %result = call {floats} @{intrinsic}({floats} %mag, {donor_argument}{mask_type} %mask, i32 %evl)
  %frozen = freeze {floats} %result
  %bits = bitcast {floats} %frozen to {integers}
  ret {integers} %bits
}}'''
    with font(tmp_path, bitcode(source) if binary else source, optimize=binary) as machine:
        assert machine.manifest['vp_intrinsics'] == [intrinsic]
        inputs = payloads(16)
        for start in range(len(inputs)):
            magnitudes = tuple(inputs[(start + i) % len(inputs)] for i in range(lanes))
            donors = tuple(inputs[-1 - (start + i) % len(inputs)] for i in range(lanes))
            if operation == 'fneg':
                changed = tuple(value ^ 0x8000 for value in magnitudes)
            elif operation == 'fabs':
                changed = tuple(value & 0x7fff for value in magnitudes)
            else:
                changed = tuple((value & 0x7fff) | (donor & 0x8000) for value, donor in zip(magnitudes, donors))
            for mask in ((1,) * lanes, tuple((start + i) % 2 for i in range(lanes))):
                for evl in range(lanes + 1):
                    expected = tuple(value if i < evl and mask[i] else 0 for i, value in enumerate(changed))
                    assert machine.invoke(*magnitudes, *donors, *mask, evl) == (expected if lanes > 1 else expected[0])


@pytest.mark.parametrize('operation', OPERATIONS)
def test_vp_half_sign_poison_depends_on_the_lane(operation, tmp_path):
    intrinsic = f'llvm.vp.{operation}.v3f16'
    donor_type = '<3 x half>, ' if operation == 'copysign' else ''
    donor = '<3 x half> <half -0.0, half 0.0, half poison>, ' if operation == 'copysign' else ''
    source = f'''declare <3 x half> @{intrinsic}(<3 x half>, {donor_type}<3 x i1>, i32)
define i16 @compute(i32 %lane, i1 %enable, i1 %poison_mask, i1 %poison_length, i32 %evl) {{
  %middle = select i1 %poison_mask, i1 poison, i1 %enable
  %mask = insertelement <3 x i1> <i1 true, i1 poison, i1 true>, i1 %middle, i32 1
  %length = select i1 %poison_length, i32 poison, i32 %evl
  %result = call <3 x half> @{intrinsic}(<3 x half> <half 0xHFC01, half poison, half 0xH0001>,
      {donor}<3 x i1> %mask, i32 %length)
  %selected = extractelement <3 x half> %result, i32 %lane
  %bits = bitcast half %selected to i16
  ret i16 %bits
}}'''
    with font(tmp_path, source) as machine:
        expected = 0xfc01 if operation == 'copysign' else 0x7c01
        assert machine.invoke(0, 1, 1, 0, 1) == expected
        assert machine.invoke(0, 0, 0, 0, 3) == expected
        assert machine.invoke(0, 1, 0, 0, 3) == expected
        for args, diagnostic in [
            ((1, 1, 0, 0, 1), 'poison_result'),
            ((1, 0, 0, 0, 3), 'poison_result'),
            ((1, 1, 0, 0, 3), 'poison_result'),
            ((0, 1, 1, 0, 2), 'unsupported_poison_vp_control'),
            ((0, 1, 0, 1, 2), 'unsupported_poison_vp_control'),
            ((0, 1, 0, 0, 4), 'undefined_behavior'),
            ((0, 1, 0, 0, 0xffffffff), 'undefined_behavior'),
        ]:
            with pytest.raises(WasmTrap, match=diagnostic):
                machine.invoke(*args)
        if operation == 'copysign':
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(2, 0, 0, 0, 3)
        else:
            assert machine.invoke(2, 0, 0, 0, 3) == (0x8001 if operation == 'fneg' else 1)


def test_vp_half_copysign_pointer_authority_comes_from_magnitude(tmp_path):
    source = '''declare <2 x half> @llvm.vp.copysign.v2f16(<2 x half>, <2 x half>, <2 x i1>, i32)
define i32 @compute(i32 %data, i1 %forged, i1 %enable) {
  %target = alloca i32
  store i32 %data, ptr %target
  %address = ptrtoint ptr %target to i64
  %high = lshr i64 %address, 32
  %id = trunc i64 %high to i16
  %chosen = select i1 %forged, i16 1, i16 %id
  %mag = bitcast i16 %chosen to half
  %sign = bitcast i16 %id to half
  %magnitudes = insertelement <2 x half> poison, half %mag, i32 0
  %donors = insertelement <2 x half> poison, half %sign, i32 0
  %mask = insertelement <2 x i1> zeroinitializer, i1 %enable, i32 0
  %result = call <2 x half> @llvm.vp.copysign.v2f16(<2 x half> %magnitudes, <2 x half> %donors, <2 x i1> %mask, i32 1)
  %first = extractelement <2 x half> %result, i32 0
  %bits = bitcast half %first to i16
  %restored_high = zext i16 %bits to i64
  %restored_address = shl i64 %restored_high, 32
  %ptr = inttoptr i64 %restored_address to ptr
  %loaded = load i32, ptr %ptr
  ret i32 %loaded
}'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(109, 0, 1) == 109
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(109, 1, 1)


@pytest.mark.parametrize(('op', 'flags', 'error'), [
    ('minimum', '', 'unsupported intrinsic'),
    ('copysign', 'nnan ', 'fast-math'),
])
def test_vp_half_binary_operation_rejections(op, flags, error):
    intrinsic = f'llvm.vp.{op}.v2f16'
    source = f'''declare <2 x half> @{intrinsic}(<2 x half>, <2 x half>, <2 x i1>, i32)
define void @compute() {{
  %result = call {flags}<2 x half> @{intrinsic}(<2 x half> zeroinitializer, <2 x half> zeroinitializer,
      <2 x i1> zeroinitializer, i32 0)
  ret void
}}'''
    with pytest.raises(LLVMError, match=error):
        compile_ir(source, optimize=True)
