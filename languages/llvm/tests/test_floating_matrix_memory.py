# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Floating matrix memory preserves the payload bits and typed column layout."""

import pytest

from test_llvm import WasmTrap, font
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_matrix_arithmetic import float_type
from test_matrices import native_matrix


def matrix_memory_ir(op, width, stride_width, *, slots=6, layout=''):
    element = float_type(width)
    vector = f'<4 x {element}>'
    bits = f'<4 x i{width}>'
    bank = f'<{slots} x i{width}>'
    stride = f'i{stride_width}'
    name = f'@llvm.matrix.column.major.{op}.v4f{width}.{stride}'
    signature = f'ptr, {stride}, i1 immarg, i32 immarg, i32 immarg'
    args = f'ptr %base, {stride} %stride, i1 false, i32 2, i32 2'
    if op == 'load':
        declaration = f'declare {vector} {name}({signature})'
        result = bits
        access = f'''%matrix = call {vector} {name}({args})
        %result = bitcast {vector} %matrix to {bits}'''
    else:
        declaration = f'declare void {name}({vector}, {signature})'
        result = bank
        access = f'''%matrix = bitcast {bits} %values to {vector}
        call void {name}({vector} %matrix, {args})
        %result = load {bank}, ptr %bank, align 32'''
    return f'''{layout}
    {declaration}
    define {result} @compute({bank} %initial, {bits} %values, {stride} %stride,
                            i32 %byte_offset) "denormal-fp-math"="positive-zero" {{
        %bank = alloca [{slots} x i{width}], align 32
        store {bank} %initial, ptr %bank, align 32
        %base = getelementptr i8, ptr %bank, i32 %byte_offset
        {access}
        ret {result} %result
    }}'''


def expected_memory(op, initial, values, second_column, offset=0):
    slots = (offset, offset + 1, offset + second_column, offset + second_column + 1)
    if op == 'load':
        return tuple(initial[slot] for slot in slots)
    stored = list(initial)
    for slot, value in zip(slots, values):
        stored[slot] = value
    return tuple(stored)


@pytest.mark.parametrize('op', ['load', 'store'])
@pytest.mark.parametrize('width,stride_width', [(16, 32), (16, 64), (32, 32), (64, 64)])
def test_floating_matrix_memory_matches_native(op, width, stride_width, tmp_path):
    source = matrix_memory_ir(op, width, stride_width)
    sign = 1 << (width - 1)
    snan = payloads(width)[7]
    initial = (snan, sign, 1, sign | snan, sign | 1, 0)
    values = (sign | snan, 1, snan, sign)
    binary = stride_width == 64
    with native_matrix(tmp_path, source) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=binary
    ) as machine:
        assert machine.manifest['matrix_intrinsics'] == [
            f'llvm.matrix.column.major.{op}.v4f{width}.i{stride_width}'
        ]
        for stride, offset in ((2, 0), (3, 0), (3, 1)):
            args = (*initial, *values, stride, offset * (width // 8))
            assert machine.invoke(*args) == native(*args) == expected_memory(op, initial, values, stride, offset)
        for stride, byte_offset, trap in [
            (1, 0, 'undefined_behavior'), (7, 0, 'invalid_memory'), (2, 1, 'invalid_memory'),
        ]:
            with pytest.raises(WasmTrap, match=trap):
                machine.invoke(*initial, *values, stride, byte_offset)


@pytest.mark.parametrize('op', ['load', 'store'])
@pytest.mark.parametrize('width', [16, 32, 64])
def test_floating_matrix_memory_distinguishes_allocation_stride_from_packed_rows(op, width, tmp_path):
    # Each scalar occupies two slots for GEPs. Each loaded or stored column
    # still covers two consecutive packed slots rather than four slots.
    layout = f'target datalayout = "e-p:64:64-i32:32-i64:64-f{width}:{2 * width}"'
    source = matrix_memory_ir(op, width, 64, slots=8, layout=layout)
    initial = (11, 22, 33, 44, 55, 66, 77, 88)
    values = (payloads(width)[7], 1, 1 << (width - 1), 0)
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(*initial, *values, 2, 0) == expected_memory(op, initial, values, 4)
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(*initial, *values, 2, width // 8)


def test_floating_matrix_memory_preserves_selected_virtual_origins(tmp_path):
    source = '''declare void @llvm.matrix.column.major.store.v2f64.i64(<2 x double>, ptr, i64, i1, i32, i32)
    declare <2 x double> @llvm.matrix.column.major.load.v2f64.i64(ptr, i64, i1, i32, i32)
    define i32 @compute(i32 %value, i64 %raw, i1 %choose_raw) {
        %object = alloca i32, align 4
        store i32 %value, ptr %object, align 4
        %address = ptrtoint ptr %object to i64
        %first = insertelement <2 x i64> poison, i64 %address, i32 0
        %both = insertelement <2 x i64> %first, i64 %raw, i32 1
        %payload = bitcast <2 x i64> %both to <2 x double>
        %bank = alloca [3 x i64], align 8
        call void @llvm.matrix.column.major.store.v2f64.i64(<2 x double> %payload, ptr %bank,
                                                          i64 2, i1 false, i32 1, i32 2)
        %loaded = call <2 x double> @llvm.matrix.column.major.load.v2f64.i64(ptr %bank, i64 2, i1 false, i32 1, i32 2)
        %bits = bitcast <2 x double> %loaded to <2 x i64>
        %selected = extractelement <2 x i64> %bits, i1 %choose_raw
        %pointer = inttoptr i64 %selected to ptr
        %result = load i32, ptr %pointer, align 4
        ret i32 %result
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(42, 1 << 32, 0) == 42
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(42, 1 << 32, 1)


@pytest.mark.parametrize('op', ['load', 'store'])
@pytest.mark.parametrize('width', [16, 32])
def test_volatile_floating_matrix_memory_preserves_bits(op, width, tmp_path):
    source = matrix_memory_ir(op, width, 64).replace('i1 false', 'i1 true')
    sign = 1 << (width - 1)
    snan = payloads(width)[7]
    initial = (snan, sign, 1, sign | snan, sign | 1, 0)
    values = (sign | snan, 1, snan, sign)
    with native_matrix(tmp_path, source) as native, font(tmp_path, bitcode(source), optimize=True) as machine:
        for stride, offset in ((2, 0), (3, 1)):
            args = (*initial, *values, stride, offset * (width // 8))
            assert machine.invoke(*args) == native(*args) == expected_memory(op, initial, values, stride, offset)
