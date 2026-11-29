# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""GEP no-wrap contracts at truncation, scaling, and each addition."""

import pytest

from test_bits_hints import bitcode
from test_llvm import WasmTrap, font, signed
from test_vectors import native_vector


UINT64_MAX = (1 << 64) - 1
INT64_MIN = -(1 << 63)
INT64_MAX = (1 << 63) - 1


def reference_address(flags, address, first, second):
    for mode in flags.split():
        mixed = mode == 'nusw'
        minimum, maximum = (INT64_MIN, INT64_MAX) if mixed else (0, UINT64_MAX)
        first64 = first & UINT64_MAX
        index = signed(first64, 64) if mixed else first64
        if first != index:
            return None
        total = 0
        current = address
        for step in (index * 3, second if mixed else second & UINT64_MAX):
            total += step
            current += step
            if not (minimum <= step <= maximum and minimum <= total <= maximum and 0 <= current <= UINT64_MAX):
                return None
    return (address + first * 3 + second) & UINT64_MAX


@pytest.mark.parametrize('flags', ['nuw', 'nusw', 'nuw nusw'])
@pytest.mark.parametrize('optimize', [False, True])
def test_gep_no_wrap_with_wide_indices_and_multiple_offsets(flags, optimize, tmp_path):
    source = f'''
    define i64 @compute(i64 %address, i128 %first, i64 %second) {{
      %base = inttoptr i64 %address to ptr
      %pointer = getelementptr {flags} [3 x i8], ptr %base, i128 %first, i64 %second
      %result = ptrtoint ptr %pointer to i64
      ret i64 %result
    }}'''
    cases = [
        (50, 4, 2), (0, 0, 0), (1, 0, -1), (0, 0, -1), (UINT64_MAX, 0, 1),
        (0, 0, INT64_MIN), (1, 1 << 64, 0), (1, -(1 << 64), 0),
        (4, -1, 2), (1, -1, 3),  # The latter wraps on the first step alone.
        (0, UINT64_MAX // 3, 0), (0, UINT64_MAX // 3 + 1, 0),
        (0, UINT64_MAX // 3, 1), (1, UINT64_MAX // 3, 0),
        (0, INT64_MAX // 3, 1), (0, INT64_MAX // 3, 2), (0, INT64_MAX // 3 + 1, 0),
        (1 << 63, INT64_MIN // 3 + 1, -2),
        ((1 << 63) + 1, INT64_MIN // 3 + 1, -3),
        ((1 << 63) + 2, INT64_MIN // 3, 0),
    ]
    with native_vector(tmp_path, source) as native, font(
            tmp_path, bitcode(source) if optimize else source, optimize=optimize, pointer_model='virtual') as machine:
        if optimize:
            assert machine.manifest['optimization_skipped'] == {'reason': 'gep-no-wrap'}
        for address, first, second in cases:
            args = address, first & UINT64_MAX, (first >> 64) & UINT64_MAX, second & UINT64_MAX
            expected = reference_address(flags, address, first, second)
            if expected is None:
                with pytest.raises(WasmTrap, match='poison_result'):
                    machine.invoke(*args)
            else:
                assert machine.invoke(*args) == native(*args) == expected


def test_vector_gep_poison_is_lane_local(tmp_path):
    source = '''
    define i64 @compute(i64 %a, i64 %b, i1 %lane) {
      %partial = insertelement <2 x i64> poison, i64 %a, i32 0
      %indices = insertelement <2 x i64> %partial, i64 %b, i32 1
      %pointers = getelementptr nuw i8, ptr inttoptr (i64 5 to ptr), <2 x i64> %indices
      %addresses = ptrtoint <2 x ptr> %pointers to <2 x i64>
      %result = extractelement <2 x i64> %addresses, i1 %lane
      ret i64 %result
    }'''
    with font(tmp_path, bitcode(source), pointer_model='virtual') as machine:
        assert machine.invoke(UINT64_MAX, 1, 1) == 6
        assert machine.invoke(4, UINT64_MAX, 0) == 9
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(UINT64_MAX, 1, 0)


@pytest.mark.parametrize('flags', ['nuw', 'nusw'])
def test_gep_extends_narrow_indices_as_signed(flags, tmp_path):
    source = f'''
    define i64 @compute(i64 %address, i8 %index) {{
      %base = inttoptr i64 %address to ptr
      %pointer = getelementptr {flags} i8, ptr %base, i8 %index
      %result = ptrtoint ptr %pointer to i64
      ret i64 %result
    }}'''
    valid, invalid, expected = (0, 1, UINT64_MAX) if flags == 'nuw' else (1, 0, 0)
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(valid, 255) == expected
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(invalid, 255)


@pytest.mark.parametrize('optimize', [False, True])
def test_constant_gep_flags_and_inrange_retain_pointer_identity(optimize, tmp_path):
    source = '''
    @data = constant [4 x i8] c"abcd"
    @address = constant ptr getelementptr nusw nuw inrange(-1, 3) ([4 x i8], ptr @data, i64 0, i64 1)
    define i8 @compute(i64 %index) {
      %base = load ptr, ptr @address
      %element = getelementptr nusw i8, ptr %base, i64 %index
      %result = load i8, ptr %element
      ret i8 %result
    }'''
    with font(tmp_path, source, optimize=optimize) as machine:
        for index, expected in enumerate(b'abcd', start=-1):
            assert machine.invoke(index & UINT64_MAX) == expected


def test_gep_no_wrap_does_not_grant_authority_for_the_next_allocation(tmp_path):
    source = '''
    @first = global i8 1
    @second = global i8 2
    define i8 @compute(i1 %read_other) {
      %from = ptrtoint ptr @first to i64
      %to = ptrtoint ptr @second to i64
      %delta = sub i64 %to, %from
      %step = select i1 %read_other, i64 %delta, i64 0
      %address = getelementptr nuw i8, ptr @first, i64 %step
      %result = load i8, ptr %address
      ret i8 %result
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(0) == 1
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(1)
