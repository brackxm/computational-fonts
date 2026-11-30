# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Fixed float vector permutations through the integer register ABI."""

import random

import pytest
from llvmlite import binding as llvm

from test_llvm import LLVMError, ResourceLimit, WasmTrap, compile_ir, evaluate, font
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_masked_memory import encode
from test_vector_structure import directional_bitcode, structure_ir
from test_vectors import native_vector


OPERATIONS = ('reverse', 'splice', 'interleave2', 'deinterleave2', 'insert', 'extract')


def floating_structure_ir(op, width, count, index, *, poison_lane=None, freeze=False, bfloat=False):
    element = 'bfloat' if bfloat else {16: 'half', 32: 'float', 64: 'double', 128: 'fp128'}[width]
    suffix = 'bf16' if bfloat else f'f{width}'
    integer = f'i{width}'
    source, inputs, result = structure_ir(op, integer, count, index)
    source = source.replace('@compute(', '@permute(')
    floating_result = result
    for lanes in (count, 2 * count):
        source = source.replace(f'v{lanes}{integer}', f'v{lanes}{suffix}')
        source = source.replace(f'<{lanes} x {integer}>', f'<{lanes} x {element}>')
        floating_result = floating_result.replace(f'<{lanes} x {integer}>', f'<{lanes} x {element}>')

    parameters, body, arguments = [], [], []
    for argument, lanes in zip('ab', inputs):
        integers = f'<{lanes} x {integer}>'
        floats = f'<{lanes} x {element}>'
        parameters.append(f'{integers} %{argument}')
        value = f'%{argument}_fp'
        body.append(f'{value} = bitcast {integers} %{argument} to {floats}')
        if argument == 'a' and poison_lane is not None:
            body.append(f'%poisoned = insertelement {floats} {value}, {element} poison, i32 {poison_lane}')
            value = '%poisoned'
        arguments.append(f'{floats} {value}')
    body.append(f'%lanes = call {floating_result} @permute({", ".join(arguments)})')
    value = '%lanes'
    if freeze:
        body.append(f'%frozen = freeze {floating_result} %lanes')
        value = '%frozen'
    if op == 'deinterleave2':
        floats, integers = f'<{count} x {element}>', f'<{count} x {integer}>'
        body += [
            f'%even = extractvalue {floating_result} {value}, 0',
            f'%odd = extractvalue {floating_result} {value}, 1',
            f'%even_bits = bitcast {floats} %even to {integers}',
            f'%odd_bits = bitcast {floats} %odd to {integers}',
            f'%pair = insertvalue {result} poison, {integers} %even_bits, 0',
            f'%bits = insertvalue {result} %pair, {integers} %odd_bits, 1',
        ]
    else:
        body.append(f'%bits = bitcast {floating_result} {value} to {result}')
    body.append(f'ret {result} %bits')
    attributes = ' "denormal-fp-math"="positive-zero,dynamic"' if width == 16 else ''
    source += f'\ndefine {result} @compute({", ".join(parameters)}){attributes} {{\n'
    return source + '\n'.join(body) + '\n}', inputs


def permute(op, a, b, index):
    if op == 'reverse':
        return a[::-1]
    if op == 'splice':
        start = index % len(a)
        return (a + b)[start:start + len(a)]
    if op in ('splice.left', 'splice.right'):
        start = index if op == 'splice.left' else len(a) - index
        return (a + b)[start:start + len(a)]
    if op == 'interleave2':
        return tuple(lane for pair in zip(a, b) for lane in pair)
    if op == 'deinterleave2':
        return a[::2] + a[1::2]
    if op == 'insert':
        return a[:index] + b + a[index + len(b):]
    return a[index:index + len(a) // 2]


@pytest.mark.parametrize('op', (*OPERATIONS, 'splice.left', 'splice.right'))
@pytest.mark.parametrize('width',[16,128])
def test_bfloat_and_fp128_vector_structure_preserve_lane_bits(op,width,tmp_path):
    directional = op.startswith('splice.')
    count = 3 if directional else 2
    index = 1 if directional else 2 if op in ('insert', 'extract') else -1
    source, inputs = floating_structure_ir(op, width, count, index, bfloat=width==16)
    fraction = 7 if width==16 else 112
    exponent = (1<<(width-fraction-1))-1
    inf,sign = exponent<<fraction,1<<(width-1)
    bits = (sign|inf|1, sign, 1, inf|(1<<(fraction-1))|5, sign|(1<<fraction), inf)[:sum(inputs)]
    data = directional_bitcode(source) if directional else bitcode(source)
    with font(tmp_path, data, function='compute', optimize=True) as machine:
        expected = permute(op, bits[:inputs[0]], bits[inputs[0]:], index)
        assert machine.invoke(*encode(bits,width)) == tuple(encode(expected,width))


@pytest.mark.parametrize('op', OPERATIONS)
@pytest.mark.parametrize('width', [16, 32, 64])
def test_floating_structure_matches_native(op, width, tmp_path):
    index = 3 if op in ('insert', 'extract') else -1
    source, inputs = floating_structure_ir(op, width, 3, index)
    with llvm.parse_assembly(source) as module:
        intrinsic, = (function.name for function in module.functions if function.is_declaration)
    values = payloads(width)
    rng = random.Random(712 + width)
    vectors = [tuple(values[(start + lane) % len(values)] for lane in range(sum(inputs)))
               for start in range(len(values))]
    vectors.extend(tuple(rng.getrandbits(width) for _ in range(sum(inputs))) for _ in range(4))
    binary = width == 64
    with native_vector(tmp_path, source, optimize=True) as native, font(
        tmp_path, bitcode(source) if binary else source, function='compute', optimize=binary
    ) as machine:
        assert machine.manifest['vector_structure_intrinsics'] == [intrinsic]
        for bits in vectors:
            expected = permute(op, bits[:inputs[0]], bits[inputs[0]:], index)
            assert machine.invoke(*bits) == native(*bits) == expected


@pytest.mark.parametrize('op', OPERATIONS)
@pytest.mark.parametrize('width', [16, 32])
def test_floating_structure_only_retains_selected_poison_lanes(op, width, tmp_path):
    index = 2 if op in ('insert', 'extract') else 1
    source, inputs = floating_structure_ir(op, width, 2, index, poison_lane=0)
    bits = tuple(payloads(width)[1:sum(inputs) + 1])
    expected = permute(op, (0,) + bits[1:inputs[0]], bits[inputs[0]:], index)
    result, flags = evaluate(compile_ir(source, function='compute'), bits)
    assert result == expected
    assert flags == ({'trap.poison_result'} if 0 in expected else set())
    frozen, _ = floating_structure_ir(op, width, 2, index, poison_lane=0, freeze=True)
    with font(tmp_path, bitcode(frozen) if width == 16 else frozen, function='compute') as machine:
        assert machine.invoke(*bits) == expected


def test_float_reverse_moves_pointer_origin_with_its_lane(tmp_path):
    source = '''declare <2 x double> @llvm.vector.reverse.v2f64(<2 x double>)
define i32 @compute(i64 %raw, i32 %value, i1 %lane) {
  %object = alloca i32
  store i32 %value, ptr %object
  %address = ptrtoint ptr %object to i64
  %real = bitcast i64 %address to double
  %forged = bitcast i64 %raw to double
  %first = insertelement <2 x double> poison, double %real, i32 0
  %values = insertelement <2 x double> %first, double %forged, i32 1
  %reversed = call <2 x double> @llvm.vector.reverse.v2f64(<2 x double> %values)
  %bits = bitcast <2 x double> %reversed to <2 x i64>
  %selected = extractelement <2 x i64> %bits, i1 %lane
  %pointer = inttoptr i64 %selected to ptr
  %result = load i32, ptr %pointer
  ret i32 %result
}'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(1 << 32, 42, 1) == 42
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(1 << 32, 42, 0)


@pytest.mark.parametrize('op,index', [('splice', 4), ('insert', 1), ('extract', 8)])
def test_floating_structure_requires_valid_static_indices(op, index):
    source, _ = floating_structure_ir(op, 64, 4, index)
    with pytest.raises(LLVMError, match='verification|index'):
        compile_ir(source, function='compute', optimize=True)


def test_floating_interleave_respects_result_lane_limit():
    source, _ = floating_structure_ir('interleave2', 32, 9, 0)
    with pytest.raises(ResourceLimit, match='16 lanes'):
        compile_ir(source, function='compute', optimize=True)


@pytest.mark.parametrize('width,element', [(16,'half'),(32,'float'),(64,'double')])
def test_deinterleave3_preserves_float_payloads_and_discarded_poison(width,element,tmp_path):
    integer = f'i{width}'
    group = f'<2 x {element}>'
    groups = '{'+', '.join([group]*3)+'}'
    narrow = f'<2 x {integer}>'
    result = f'{{{narrow}, {narrow}}}'
    name = f'@llvm.vector.deinterleave3.v6f{width}'
    source = f'''declare {groups} {name}(<6 x {element}>)
define {result} @compute(<6 x {integer}> %bits) {{
  %data = bitcast <6 x {integer}> %bits to <6 x {element}>
  %input = insertelement <6 x {element}> %data, {element} poison, i32 1
  %groups = call {groups} {name}(<6 x {element}> %input)
  %first = extractvalue {groups} %groups, 0
  %last = extractvalue {groups} %groups, 2
  %a = bitcast {group} %first to {narrow}
  %b = bitcast {group} %last to {narrow}
  %pair = insertvalue {result} poison, {narrow} %a, 0
  %kept = insertvalue {result} %pair, {narrow} %b, 1
  ret {result} %kept
}}'''
    values = payloads(width)
    snan, qnan = values[7], values[9]
    bits = (snan, 1, 1<<(width-1), qnan, 2, 1)
    with font(tmp_path, bitcode(source) if width==16 else source) as machine:
        assert machine.invoke(*bits)==(bits[0],bits[3],bits[2],bits[5])
