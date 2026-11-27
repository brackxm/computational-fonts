# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Bit-exact floating vector compaction and last-active selection."""

from itertools import product

import pytest

from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_llvm import ResourceLimit, WasmTrap, compile_ir, font
from test_masked_memory import native_compress
from test_vector_search import last_reference
from test_vectors import native_vector


def floating_lane_ir(operation, width, count=4):
    scalar = 'float' if width == 32 else 'double'
    fp = f'<{count} x {scalar}>'
    bits, mask = f'<{count} x i{width}>', f'<{count} x i1>'
    name = f'llvm.experimental.vector.{operation}.v{count}f{width}'
    passthrough, passthrough_bits = (fp, bits) if operation == 'compress' else (scalar, f'i{width}')
    return f'''declare {passthrough} @{name}({fp}, {mask}, {passthrough})
define {passthrough_bits} @compute({bits} %data, {mask} %mask, {passthrough_bits} %pass) {{
  %values = bitcast {bits} %data to {fp}
  %fallback = bitcast {passthrough_bits} %pass to {passthrough}
  %selected = call {passthrough} @{name}({fp} %values, {mask} %mask, {passthrough} %fallback)
  %result = bitcast {passthrough} %selected to {passthrough_bits}
  ret {passthrough_bits} %result
}}'''


@pytest.mark.parametrize('operation', ['compress', 'extract.last.active'])
@pytest.mark.parametrize('width', [32, 64])
def test_floating_lane_operations_match_native(operation, width, tmp_path):
    source = floating_lane_ir(operation, width)
    compact = operation == 'compress'
    values = payloads(width)
    data = tuple(values[i] for i in (7, 8, 1, 10))
    fallback = tuple(values[i] for i in (19, 11, 0, 6)) if compact else (values[17],)
    oracle = native_compress(tmp_path, width) if compact else native_vector(tmp_path, last_reference(source))
    binary = width == 64
    with oracle as native, font(tmp_path, bitcode(source) if binary else source, optimize=binary) as machine:
        if binary:
            assert machine.manifest['optimization_skipped']['reason'] == 'floating-bit-operations'
        for mask in product((0, 1), repeat=4):
            selected = tuple(value for value, enabled in zip(data, mask) if enabled)
            expected = selected + fallback[len(selected):] if compact else (selected or fallback)[-1]
            args = (*data, *mask, *fallback)
            assert machine.invoke(*args) == native(*args) == expected


def test_floating_compress_moves_poison_with_selected_lanes(tmp_path):
    source = '''declare <4 x float> @llvm.experimental.vector.compress.v4f32(<4 x float>, <4 x i1>, <4 x float>)
define i32 @compute(<4 x i1> %mask, i2 %lane, i1 %poison_mask) {
  %controls = select i1 %poison_mask, <4 x i1> <i1 true, i1 false, i1 poison, i1 false>, <4 x i1> %mask
  %packed = call <4 x float> @llvm.experimental.vector.compress.v4f32(
      <4 x float> <float 1.0, float poison, float 3.0, float poison>, <4 x i1> %controls,
      <4 x float> <float poison, float poison, float -0.0, float poison>)
  %value = extractelement <4 x float> %packed, i2 %lane
  %bits = bitcast float %value to i32
  ret i32 %bits
}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(1, 0, 1, 0, 0, 0) == 0x3f800000
        assert machine.invoke(1, 0, 1, 0, 1, 0) == 0x40400000
        assert machine.invoke(1, 0, 1, 0, 2, 0) == 0x80000000
        for args in [(1, 1, 1, 0, 1, 0), (1, 0, 1, 0, 3, 0), (1, 0, 1, 0, 0, 1)]:
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(*args)


def test_floating_last_active_only_observes_selected_value_and_guards_mask(tmp_path):
    source = '''declare double @llvm.experimental.vector.extract.last.active.v2f64(<2 x double>, <2 x i1>, double)
define i64 @compute(<2 x i1> %mask, i1 %invalid, i1 %run) {
  br i1 %run, label %search, label %skip
search:
  %controls = select i1 %invalid, <2 x i1> <i1 true, i1 poison>, <2 x i1> %mask
  %value = call double @llvm.experimental.vector.extract.last.active.v2f64(
      <2 x double> <double poison, double -0.0>, <2 x i1> %controls, double poison)
  %bits = bitcast double %value to i64
  ret i64 %bits
skip:
  ret i64 17
}'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(1, 1, 0, 1) == 1 << 63
        assert machine.invoke(0, 0, 1, 0) == 17
        for args in [(0, 0, 0, 1), (1, 0, 0, 1)]:
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(*args)
        with pytest.raises(WasmTrap, match='unsupported_poison_mask'):
            machine.invoke(0, 0, 1, 1)


@pytest.mark.parametrize('operation', ['compress', 'extract.last.active'])
def test_floating_lane_selection_preserves_only_the_selected_pointer_origin(operation, tmp_path):
    vector, mask = '<2 x double>', '<2 x i1>'
    name = f'llvm.experimental.vector.{operation}.v2f64'
    result_type = vector if operation == 'compress' else 'double'
    value = '%chosen' if operation == 'compress' else '%result'
    extract = f'%chosen = extractelement {vector} %result, i32 0' if operation == 'compress' else ''
    source = f'''declare {result_type} @{name}({vector}, {mask}, {result_type})
define i32 @compute(i64 %raw, i32 %value, i1 %select_real) {{
  %object = alloca i32
  store i32 %value, ptr %object
  %address = ptrtoint ptr %object to i64
  %real = bitcast i64 %address to double
  %forged = bitcast i64 %raw to double
  %first = insertelement {vector} poison, double %real, i32 0
  %data = insertelement {vector} %first, double %forged, i32 1
  %select_forged = xor i1 %select_real, true
  %head = insertelement {mask} poison, i1 %select_real, i32 0
  %mask = insertelement {mask} %head, i1 %select_forged, i32 1
  %result = call {result_type} @{name}({vector} %data, {mask} %mask, {result_type} poison)
  {extract}
  %bits = bitcast double {value} to i64
  %pointer = inttoptr i64 %bits to ptr
  %loaded = load i32, ptr %pointer
  ret i32 %loaded
}}'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(1 << 32, 42, 1) == 42
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(1 << 32, 42, 0)


@pytest.mark.parametrize('operation', ['compress', 'extract.last.active'])
def test_floating_lane_operations_respect_lane_limit(operation):
    with pytest.raises(ResourceLimit, match='16 lanes'):
        compile_ir(floating_lane_ir(operation, 32, count=17), optimize=True)
