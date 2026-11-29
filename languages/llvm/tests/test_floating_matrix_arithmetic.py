# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Fixed IEEE matrix intrinsics checked against LLVM's native matrix lowering."""

import math
import random

import pytest
from llvmlite import binding as llvm

from test_llvm import evaluate, font
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_integer import float_bits
from test_floating_minmax import number
from test_matrices import native_matrix
from llvmfont import LLVMError, compile_ir
from fontcircuit.runtime import WasmTrap


def float_type(width):
    return {16: 'half', 32: 'float', 64: 'double'}[width]


def transpose_ir(width, rows, columns):
    count = rows * columns
    ints, floats = f'<{count} x i{width}>', f'<{count} x {float_type(width)}>'
    name = f'@llvm.matrix.transpose.v{count}f{width}'
    return f'''declare {floats} {name}({floats}, i32, i32)
define {ints} @compute({ints} %bits) "denormal-fp-math"="positive-zero" {{
  %values = bitcast {ints} %bits to {floats}
  %matrix = call {floats} {name}({floats} %values, i32 {rows}, i32 {columns})
  %result = bitcast {floats} %matrix to {ints}
  ret {ints} %result
}}'''


def multiply_ir(width, rows, inner, columns, *, attributes='', flags='', unit_rhs=False):
    result, left, right = rows * columns, rows * inner, inner * columns
    out_int, a_int, b_int = (f'<{n} x i{width}>' for n in (result, left, right))
    typ = float_type(width)
    out_float, a_float, b_float = (f'<{n} x {typ}>' for n in (result, left, right))
    name = f'@llvm.matrix.multiply.v{result}f{width}.v{left}f{width}.v{right}f{width}'
    inputs = f'{a_int} %a_bits'
    if unit_rhs:
        rhs = '<' + ', '.join(f'{typ} 1.0' for _ in range(right)) + '>'
        rhs_cast = ''
    else:
        inputs += f', {b_int} %b_bits'
        rhs = '%b'
        rhs_cast = f'  %b = bitcast {b_int} %b_bits to {b_float}'
    return f'''declare {out_float} {name}({a_float}, {b_float}, i32, i32, i32)
define {out_int} @compute({inputs}) {attributes} {{
  %a = bitcast {a_int} %a_bits to {a_float}
{rhs_cast}
  %matrix = call {flags}{out_float} {name}({a_float} %a, {b_float} {rhs}, i32 {rows}, i32 {inner}, i32 {columns})
  %result = bitcast {out_float} %matrix to {out_int}
  ret {out_int} %result
}}'''


@pytest.mark.parametrize('width', [16, 32, 64])
@pytest.mark.parametrize('binary,optimize', [(False, False), (True, True)])
def test_floating_matrix_transpose_preserves_raw_payloads(width, binary, optimize, tmp_path):
    source = transpose_ir(width, 2, 3)
    values = tuple(payloads(width)[i] for i in (11, 6, 7, 8, 9, 10))
    expected = (values[0], values[2], values[4], values[1], values[3], values[5])
    with native_matrix(tmp_path, source) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=optimize
    ) as machine:
        assert machine.invoke(*values) == native(*values) == expected
        assert machine.manifest['matrix_intrinsics'] == [f'llvm.matrix.transpose.v6f{width}']


@pytest.mark.parametrize('width,rows,binary', [(16, 2, False), (16, 2, True), (32, 2, False), (64, 1, True)])
def test_floating_matrix_multiply_matches_uncontracted_native_lowering(width, rows, binary, tmp_path):
    source = multiply_ir(width, rows, 2, 1)
    one = float_bits(1.0, width)
    sign = 1 << (width - 1)
    # The second product rounds to 1.0 separately. Contracting it with
    # the first product would leave a nonzero negative residual.
    cases = [
        ((sign | one,) * rows + (one + 1,) * rows, (one, one - 2), (0,) * rows),
        ((sign,) * (2 * rows), (one, one), (sign,) * rows),
        ((1,) * rows + (0,) * rows, (one, one), (1,) * rows),
        ((0,) * rows + (one,) * rows, (payloads(width)[6], one), (payloads(width)[8],) * rows),
    ]
    rng = random.Random(421)
    with native_matrix(tmp_path, source) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=binary
    ) as machine:
        name = f'llvm.matrix.multiply.v{rows}f{width}.v{2*rows}f{width}.v2f{width}'
        assert machine.manifest['matrix_intrinsics'] == [name]
        for a, b, expected in cases + [
            (tuple(rng.getrandbits(width) for _ in range(2 * rows)),
             tuple(rng.getrandbits(width) for _ in range(2)), None)
            for _ in range(6)
        ]:
            args = (*a, *b)
            native_value = native(*args)
            native_values = (native_value,) if rows == 1 else native_value
            canonical = tuple(
                payloads(width)[8] if math.isnan(number(value, width)) else value
                for value in native_values
            )
            if expected is not None:
                assert canonical == expected
            assert machine.invoke(*args) == (canonical[0] if rows == 1 else canonical)


@pytest.mark.parametrize('width', [16, 32, 64])
def test_floating_matrix_products_accumulate_in_inner_index_order(width, tmp_path):
    source = multiply_ir(width, 1, 3, 1, unit_rhs=True)
    program = compile_ir(bitcode(source), optimize=True)
    large = float_bits(2**15 if width == 16 else 2**100, width)
    sign = 1 << (width - 1)
    one = float_bits(1.0, width)
    with native_matrix(tmp_path, source) as native:
        assert native(large, large | sign, one) == one
        assert native(large, one, large | sign) == 0
    assert evaluate(program, (large, large | sign, one)) == ((one,), set())
    assert evaluate(program, (large, one, large | sign)) == ((0,), set())


@pytest.mark.parametrize('width', [16, 32])
@pytest.mark.parametrize('mode,expected_scale', [
    ('ieee,ieee', -0.5),
    ('preserve-sign,ieee', -0.0),
    ('ieee,preserve-sign', -0.0),
    ('positive-zero,ieee', 0.0),
])
def test_floating_matrix_multiply_uses_denormal_modes_per_operation(width, mode, expected_scale):
    if width == 16:
        attributes = f'"denormal-fp-math"="{mode}" "denormal-fp-math-f32"="dynamic"'
        minimum_normal = 2**-14
    else:
        attributes = f'"denormal-fp-math-f32"="{mode}"'
        minimum_normal = 2**-126
    program = compile_ir(multiply_ir(width, 1, 2, 1, attributes=attributes))
    # Both products are negative. Flush the subnormal product on output or
    # when the later addition consumes it.
    operands = tuple(float_bits(value, width) for value in (-minimum_normal, -0.0, 0.5, 1.0))
    expected = minimum_normal * expected_scale
    assert evaluate(program, operands) == ((float_bits(expected, width),), set())


@pytest.mark.parametrize('op', ['transpose', 'multiply'])
@pytest.mark.parametrize('width', [16, 32])
def test_floating_matrix_poison_follows_its_lanes(op, width, tmp_path):
    typ = float_type(width)
    v2, v4 = f'<2 x {typ}>', f'<4 x {typ}>'
    if op == 'transpose':
        name = f'@llvm.matrix.transpose.v4f{width}'
        signature = f'{v4}, i32, i32'
        args = f'{v4} <{typ} 1.0, {typ} poison, {typ} 3.0, {typ} 4.0>, i32 2, i32 2'
        result_type = v4
        good_lane, bad_lane, expected = 1, 2, 3.0
    else:
        name = f'@llvm.matrix.multiply.v2f{width}.v4f{width}.v2f{width}'
        signature = f'{v4}, {v2}, i32, i32, i32'
        args = (f'{v4} <{typ} poison, {typ} 2.0, {typ} 3.0, {typ} 4.0>, '
                f'{v2} <{typ} 1.0, {typ} 2.0>, i32 2, i32 2, i32 1')
        result_type = v2
        good_lane, bad_lane, expected = 1, 0, 10.0
    source = f'''declare {result_type} {name}({signature})
define i{width} @compute(i32 %lane) {{
  %m = call {result_type} {name}({args})
  %value = extractelement {result_type} %m, i32 %lane
  %result = bitcast {typ} %value to i{width}
  ret i{width} %result
}}'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(good_lane) == float_bits(expected, width)
        with pytest.raises(WasmTrap, match='^poison_result$'):
            machine.invoke(bad_lane)


@pytest.mark.parametrize('op', ['transpose', 'multiply'])
def test_floating_matrix_shape_contract_poison_taints_result(op, tmp_path):
    one = float_bits(1.0, 32)
    source = (transpose_ir(32, 2, 2) if op == 'transpose' else
              multiply_ir(32, 2, 2, 1, unit_rhs=True))
    source = source.replace('i32 2, i32 2', 'i32 range(i32 0, 2) 2, i32 2')
    if llvm.llvm_version_info >= (21,):
        with pytest.raises(LLVMError,match=r'immarg value 2 out of range'):
            compile_ir(source)
        return
    with font(tmp_path, source) as machine:
        with pytest.raises(WasmTrap, match='^poison_result$'):
            machine.invoke(one, one, one, one)


@pytest.mark.parametrize('attributes,flags,error', [
    ('strictfp', '', 'strictfp floating matrix multiplication'),
    ('"denormal-fp-math"="ieee,dynamic"', '', 'dynamic input denormal'),
    ('"denormal-fp-math"="dynamic,ieee"', '', 'dynamic output denormal'),
    ('', 'contract ', 'fast-math flags'),
])
@pytest.mark.parametrize('width', [16, 32])
def test_floating_matrix_multiply_rejects_unimplemented_semantics(attributes, flags, error, width):
    with pytest.raises(LLVMError, match=error):
        compile_ir(multiply_ir(width, 1, 1, 1, attributes=attributes, flags=flags), optimize=True)
