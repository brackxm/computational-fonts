# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Experimental VP lane mappings and controls through native LLVM and fonts."""
from itertools import product

import pytest

from test_llvm import LLVMError, WasmTrap, compile_ir, font
from test_bits_hints import bitcode
from test_masked_memory import encode
from test_vectors import native_vector
from fontcircuit.gsub.circuit import ResourceLimit


OPERATIONS = ('splat', 'reverse', 'splice')
TYPES = (
    ('i7', 7, (1, 127, 65), (10, 20, 30)),
    ('f16', 16, (0x7c01, 0x8000, 1), (0x7e42, 0x7c00, 0xfc01)),
    ('bf16', 16, (0x7f81, 0x8000, 1), (0x7fc2, 0x7f80, 0xff81)),
    ('f32', 32, (0x7f800001, 0x80000000, 1), (0x7fc00123, 0x7f800000, 0xff800001)),
    ('f64', 64, (0x7ff0000000000001, 1 << 63, 1), (0x7ff8000000000123, 0x7ff0000000000000, 0xfff0000000000001)),
    ('f128', 128, (0x7fff << 112 | 1, 1 << 127, 1), (0x7fff << 112 | 19, 2, 1 << 126)),
    ('i128', 128, (1 << 127, (1 << 128) - 1, 1), (2, (1 << 80) - 1, 1 << 70)),
)


def vp_ir(op, suffix, width, *, offset, native):
    """Use ordinary native LLVM instructions to avoid VP legalization limitations."""
    raw = f'i{width}'
    integer = f'<3 x {raw}>'
    element = {'f16': 'half', 'bf16': 'bfloat', 'f32': 'float', 'f64': 'double', 'f128': 'fp128'}.get(suffix, raw)
    vector = f'<3 x {element}>'
    first = element if op == 'splat' else vector
    first_raw = raw if op == 'splat' else integer
    formals, actuals = [first], [f'{first} %a']
    parameters = [f'{first_raw} %input']
    if op == 'splice':
        formals += [vector, 'i32']
        actuals += [f'{vector} %b', f'i32 {offset}']
        parameters.append(f'{integer} %second')
    mask = '<3 x i1>'
    formals += [mask, 'i32']
    actuals += [f'{mask} %mask']
    parameters.append(f'{mask} %mask')
    if op == 'splice':
        formals.append('i32')
        actuals.append('i32 %source_length')
        parameters.append('i32 %source_length')
    actuals.append('i32 %evl')
    parameters.append('i32 %evl')
    name = f'@llvm.experimental.vp.{op}.v3{suffix}'
    lines = [] if native else [f'declare {vector} {name}({", ".join(formals)})']
    attributes = ' "denormal-fp-math"="positive-zero,dynamic"' if suffix in ('f16', 'bf16') else ''
    lines.append(f'define {integer} @compute({", ".join(parameters)}){attributes} {{')
    if not native:
        lines.append(f'%a = bitcast {first_raw} %input to {first}')
        if op == 'splice':
            lines.append(f'%b = bitcast {integer} %second to {vector}')
        lines += [f'%value = call {vector} {name}({", ".join(actuals)})',
                  f'%bits = bitcast {vector} %value to {integer}']
    result = 'poison'
    for lane in range(3):
        candidate = f'%candidate{lane}'
        if not native:
            lines.append(f'{candidate} = extractelement {integer} %bits, i32 {lane}')
        elif op == 'splat':
            candidate = '%input'
        elif op == 'reverse':
            lines += [f'%index{lane} = sub i32 %evl, {lane + 1}',
                      f'{candidate} = extractelement {integer} %input, i32 %index{lane}']
        else:
            length = '%source_length' if offset < 0 else '0'
            lines += [f'%index{lane} = add i32 {length}, {offset + lane}',
                      f'%in_first{lane} = icmp ult i32 %index{lane}, %source_length',
                      f'%next{lane} = sub i32 %index{lane}, %source_length',
                      f'%head{lane} = extractelement {integer} %input, i32 %index{lane}',
                      f'%tail{lane} = extractelement {integer} %second, i32 %next{lane}',
                      f'{candidate} = select i1 %in_first{lane}, {raw} %head{lane}, {raw} %tail{lane}']
        lines += [f'%within{lane} = icmp ugt i32 %evl, {lane}',
                  f'%predicate{lane} = extractelement {mask} %mask, i32 {lane}',
                  f'%enabled{lane} = and i1 %within{lane}, %predicate{lane}',
                  f'%safe{lane} = select i1 %enabled{lane}, {raw} {candidate}, {raw} 0',
                  f'%result{lane} = insertelement {integer} {result}, {raw} %safe{lane}, i32 {lane}']
        result = f'%result{lane}'
    return '\n'.join(lines + [f'ret {integer} {result}', '}'])


@pytest.mark.parametrize('op,offset', [('splat', 0), ('reverse', 0), ('splice', 1), ('splice', -2)])
@pytest.mark.parametrize('suffix,width,a,b', TYPES, ids=[item[0] for item in TYPES])
def test_vp_structure_matches_native(op, offset, suffix, width, a, b, tmp_path):
    source = vp_ir(op, suffix, width, offset=offset, native=False)
    binary = suffix == 'bf16' or width >= 64
    reference = vp_ir(op, suffix, width, offset=offset, native=True)
    with native_vector(tmp_path, reference, optimize=True) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=binary
    ) as machine:
        name = f'llvm.experimental.vp.{op}.v3{suffix}'
        assert machine.manifest['vp_intrinsics'] == [name]
        assert machine.manifest['vector_structure_intrinsics'] == [name]
        values = encode(a[:1] if op == 'splat' else a, width)
        if op == 'splice':
            values += encode(b, width)
        lengths = range(abs(offset) if offset < 0 else offset + 1, 4) if op == 'splice' else (None,)
        for length, evl, mask in product(lengths, range(4), product(range(2), repeat=3)):
            if op == 'splice':
                start = length + offset if offset < 0 else offset
                lanes = a[start:length] + b
                args = [*values, *mask, length, evl]
            else:
                lanes = a[:1] * 3 if op == 'splat' else a[:evl][::-1]
                args = [*values, *mask, evl]
            expected = tuple(encode([lanes[i] if i < evl and mask[i] else 0 for i in range(3)], width))
            assert machine.invoke(*args) == native(*args) == expected


@pytest.mark.parametrize('op', OPERATIONS)
@pytest.mark.parametrize('pointer_model', ['opaque', 'virtual'])
def test_vp_structure_preserves_selected_pointer(op, pointer_model, tmp_path):
    name = f'@llvm.experimental.vp.{op}.v2p0'
    vector, mask = '<2 x ptr>', '<2 x i1>'
    data = {'splat': 'ptr', 'reverse': vector, 'splice': f'{vector}, {vector}, i32'}[op]
    call = {'splat': 'ptr %first', 'reverse': f'{vector} %input',
            'splice': f'{vector} %input, {vector} poison, i32 -1'}[op]
    length = 'i32, i32' if op == 'splice' else 'i32'
    lengths = 'i32 %evl, i32 1' if op == 'splice' else 'i32 %evl'
    source = f'''declare {vector} {name}({data}, {mask}, {length})
define i8 @compute(i32 %evl) {{
  %first = alloca i8
  %second = alloca i8
  store i8 17, ptr %first
  store i8 91, ptr %second
  %v0 = insertelement {vector} poison, ptr %first, i32 0
  %input = insertelement {vector} %v0, ptr %second, i32 1
  %result = call {vector} {name}({call}, {mask} <i1 true, i1 false>, {lengths})
  %selected = extractelement {vector} %result, i32 0
  %bits = load i8, ptr %selected
  ret i8 %bits
}}'''
    with font(tmp_path, source, pointer_model=pointer_model) as machine:
        assert machine.invoke(1) == 17
        assert machine.invoke(2) == (17 if op == 'splat' else 91)


@pytest.mark.parametrize('op', OPERATIONS)
@pytest.mark.parametrize('suffix,element,literal,payload', [
    ('i8', 'i8', '10', 10), ('f16', 'half', '0xH8001', 0x8001),
])
def test_vp_structure_poison_and_controls(op, suffix, element, literal, payload, tmp_path):
    name = f'@llvm.experimental.vp.{op}.v3{suffix}'
    vector, mask = f'<3 x {element}>', '<3 x i1>'
    data = {'splat': element, 'reverse': vector, 'splice': f'{vector}, {vector}, i32'}[op]
    call = {'splat': f'{element} %scalar', 'reverse': f'{vector} %v',
            'splice': f'{vector} %v, {vector} zeroinitializer, i32 -1'}[op]
    length = 'i32, i32' if op == 'splice' else 'i32'
    lengths = 'i32 %source_length, i32 %length' if op == 'splice' else 'i32 %length'
    source = f'''declare {vector} {name}({data}, {mask}, {length})
define {element} @compute(i32 %lane, i1 %bad_source, i1 %bad_mask, i1 %bad_length, i32 %first, i32 %evl) {{
  %scalar = select i1 %bad_source, {element} poison, {element} {literal}
  %pred = select i1 %bad_mask, i1 poison, i1 true
  %mask = insertelement {mask} <i1 poison, i1 false, i1 poison>, i1 %pred, i32 0
  %v = insertelement {vector} poison, {element} %scalar, i32 0
  %length = select i1 %bad_length, i32 poison, i32 %evl
  %source_length = select i1 %bad_length, i32 poison, i32 %first
  %result = call {vector} {name}({call}, {mask} %mask, {lengths})
  %bits = extractelement {vector} %result, i32 %lane
  ret {element} %bits
}}'''
    half = suffix == 'f16'
    with font(tmp_path, bitcode(source) if half else source, float_entry=half) as machine:
        assert machine.invoke(0, 0, 0, 0, 1, 1) == payload
        for args, flag in (
            ((0, 1, 0, 0, 1, 1), 'poison_result'),
            ((1, 0, 0, 0, 1, 2), 'poison_result'),
            ((0, 0, 1, 0, 1, 1), 'unsupported_poison_vp_control'),
            ((0, 0, 0, 1, 1, 1), 'unsupported_poison_vp_control'),
            ((0, 0, 0, 0, 1, 4), 'undefined_behavior'),
        ):
            with pytest.raises(WasmTrap, match=flag):
                machine.invoke(*args)
        if op == 'splice':
            assert machine.invoke(2, 0, 0, 0, 1, 1) == 0
            with pytest.raises(WasmTrap, match='undefined_behavior'):
                machine.invoke(0, 0, 0, 0, 0, 0)
            with pytest.raises(WasmTrap, match='undefined_behavior'):
                machine.invoke(0, 0, 0, 0, 4, 1)
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(0, 0, 0, 0, 2, 1)
        else:
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(2, 0, 0, 0, 1, 1)
            if op == 'reverse':
                with pytest.raises(WasmTrap, match='poison_result'):
                    machine.invoke(0, 0, 0, 0, 1, 2)


@pytest.mark.parametrize('offset', [-4, 3])
def test_vp_splice_rejects_statically_impossible_offset(offset):
    with pytest.raises(LLVMError, match='VP splice offset|splice index exceeds the range'):
        compile_ir(vp_ir('splice', 'i7', 7, offset=offset, native=False), optimize=True)


def test_vp_structure_limit():
    source = '''declare <17 x i8> @llvm.experimental.vp.splat.v17i8(i8, <17 x i1>, i32)
define i8 @compute(i8 %value) {
  %splat = call <17 x i8> @llvm.experimental.vp.splat.v17i8(i8 %value, <17 x i1> zeroinitializer, i32 0)
  ret i8 %value
}'''
    with pytest.raises(ResourceLimit, match='16 lanes'):
        compile_ir(source, optimize=True)


@pytest.mark.parametrize('declaration', ['', ' byval(i32)'])
def test_vp_structure_rejects_unsupported_abi_attributes(declaration):
    name = '@llvm.experimental.vp.splat.v2p0'
    source = f'''declare <2 x ptr> {name}(ptr{declaration}, <2 x i1>, i32)
define i32 @compute() {{
  %p = alloca i32
  store i32 37, ptr %p
  %v = call <2 x ptr> {name}(ptr byval(i32) %p, <2 x i1> <i1 true, i1 true>, i32 2)
  %lane = extractelement <2 x ptr> %v, i32 0
  %value = load i32, ptr %lane
  ret i32 %value
}}'''
    with pytest.raises(LLVMError, match='unsupported ABI attribute on VP vector structure'):
        compile_ir(source, optimize=True)
