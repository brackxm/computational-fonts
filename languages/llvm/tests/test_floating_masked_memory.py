# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Floating masked memory preserves exact bits and predicated accesses."""
from itertools import product

import pytest

from test_llvm import LLVMError, WasmTrap, compile_ir, font
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_vectors import native_vector


FAMILIES = ('contiguous', 'indexed', 'packed')


def memory_intrinsics(family, width, alignment):
    vector = '<2 x float>' if width == 32 else '<2 x double>'
    mask = '<2 x i1>'
    indexed = family == 'indexed'
    packed = family == 'packed'
    load, store = ('gather', 'scatter') if indexed else ('expandload', 'compressstore') if packed else ('load', 'store')
    suffix = '.v2p0' if indexed else '' if packed else '.p0'
    load, store = (f'@llvm.masked.{op}.v2f{width}{suffix}' for op in (load, store))
    pointer = '<2 x ptr>' if indexed else 'ptr'
    align_type = '' if packed else ', i32'
    declarations = (
        f'declare {vector} {load}({pointer}{align_type}, {mask}, {vector})\n'
        f'declare void {store}({vector}, {pointer}{align_type}, {mask})'
    )
    align_arg = '' if packed else f', i32 {alignment}'
    return vector, load, store, declarations, pointer, align_arg


def roundtrip_ir(family, width):
    vector, load, store, declaration, pointer, alignment = memory_intrinsics(family, width, 1)
    bits = f'<2 x i{width}>'
    result = f'{{{bits}, {bits}}}'
    pointers = ''
    source, destination = '%source', '%destination'
    if family == 'indexed':
        pointers = f'''%next = getelementptr i{width}, ptr %source, i64 1
  %read_first = insertelement <2 x ptr> poison, ptr %next, i32 0
  %read = insertelement <2 x ptr> %read_first, ptr %source, i32 1
  %write_first = insertelement <2 x ptr> poison, ptr %destination, i32 0
  %write = insertelement <2 x ptr> %write_first, ptr %destination, i32 1'''
        source, destination = '%read', '%write'
    return f'''{declaration}
define {result} @compute({bits} %input, {bits} %fallback, <2 x i1> %mask) {{
  %source = alloca {bits}, align 16
  %destination = alloca {bits}, align 16
  store {bits} %input, ptr %source, align 16
  store {bits} zeroinitializer, ptr %destination, align 16
  {pointers}
  %pass = bitcast {bits} %fallback to {vector}
  %loaded = call {vector} {load}({pointer} {source}{alignment}, <2 x i1> %mask, {vector} %pass)
  call void {store}({vector} %loaded, {pointer} {destination}{alignment}, <2 x i1> %mask)
  %loaded_bits = bitcast {vector} %loaded to {bits}
  %stored_bits = load {bits}, ptr %destination, align 16
  %first = insertvalue {result} poison, {bits} %loaded_bits, 0
  %output = insertvalue {result} %first, {bits} %stored_bits, 1
  ret {result} %output
}}'''


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('width', [32, 64])
def test_floating_masked_memory_roundtrip_matches_native(family, width, tmp_path):
    source = roundtrip_ir(family, width)
    binary = width == 64
    values = payloads(width)
    with native_vector(tmp_path, source) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=binary
    ) as machine:
        for mask in product(range(2), repeat=2):
            for index, item in enumerate(values):
                data = (item, values[(index + 3) % len(values)])
                fallback = (values[-1 - index], values[(index + 1) % len(values)])
                loaded, stored = list(fallback), [0, 0]
                next_packed = 0
                for lane, enabled in enumerate(mask):
                    if not enabled:
                        continue
                    if family == 'indexed':
                        read, write = 1 - lane, 0
                    elif family == 'packed':
                        read = write = next_packed
                        next_packed += 1
                    else:
                        read = write = lane
                    loaded[lane] = stored[write] = data[read]
                args = (*data, *fallback, *mask)
                assert machine.invoke(*args) == (*loaded, *stored) == native(*args)


def test_floating_masked_load_guards_misalignment_and_poison_mask(tmp_path):
    source = '''declare <2 x float> @llvm.masked.load.v2f32.p0(ptr, i32, <2 x i1>, <2 x float>)
define i32 @compute(i1 %enabled, i1 %misalign, i1 %poison_mask) {
  %bank = alloca [3 x i32], align 8
  store i32 2139095041, ptr %bank, align 8
  %offset = select i1 %misalign, i64 4, i64 0
  %p = getelementptr i8, ptr %bank, i64 %offset
  %control = select i1 %poison_mask, i1 poison, i1 %enabled
  %mask = insertelement <2 x i1> zeroinitializer, i1 %control, i32 0
  %loaded = call <2 x float> @llvm.masked.load.v2f32.p0(ptr %p, i32 8, <2 x i1> %mask,
                                                     <2 x float> <float -0.0, float poison>)
  %bits = bitcast <2 x float> %loaded to <2 x i32>
  %result = extractelement <2 x i32> %bits, i32 0
  ret i32 %result
}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(1, 0, 0) == 0x7f800001
        assert machine.invoke(0, 1, 0) == 0x80000000
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(1, 1, 0)
        with pytest.raises(WasmTrap, match='unsupported_poison_mask'):
            machine.invoke(0, 0, 1)


@pytest.mark.parametrize('family', FAMILIES)
def test_floating_masked_memory_preserves_virtual_origins(family, tmp_path):
    vector, load, store, declaration, pointer, alignment = memory_intrinsics(family, 64, 1)
    pointers = ('%p = insertelement <2 x ptr> poison, ptr %bank, i32 0' if family == 'indexed' else
                '%p = getelementptr i8, ptr %bank, i64 0')
    mask = '<2 x i1> <i1 true, i1 false>'
    source = f'''{declaration}
define i32 @compute(i32 %value, i1 %forged) {{
  %object = alloca i32
  %bank = alloca i64
  store i32 %value, ptr %object
  %address = ptrtoint ptr %object to i64
  %input = select i1 %forged, i64 4294967296, i64 %address
  %scalar = bitcast i64 %input to double
  %payload = insertelement {vector} poison, double %scalar, i32 0
  {pointers}
  call void {store}({vector} %payload, {pointer} %p{alignment}, {mask})
  %loaded = call {vector} {load}({pointer} %p{alignment}, {mask}, {vector} poison)
  %read = extractelement {vector} %loaded, i32 0
  %bits = bitcast double %read to i64
  %out = inttoptr i64 %bits to ptr
  %result = load i32, ptr %out
  ret i32 %result
}}'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(109, 0) == 109
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(109, 1)


@pytest.mark.parametrize('family', ['contiguous', 'packed'])
def test_floating_masked_memory_rejects_padded_scalar_layout(family):
    source = 'target datalayout = "e-p:64:64-i32:32-f32:64"\n' + roundtrip_ir(family, 32)
    with pytest.raises(LLVMError, match='without scalar allocation padding'):
        compile_ir(source, optimize=True)


@pytest.mark.parametrize('attribute', ['byval(i64)', 'sret(i64)'])
def test_floating_compressstore_rejects_unsupported_pointer_abi_attributes(attribute):
    source = f'''declare void @llvm.masked.compressstore.v2f32(<2 x float>, ptr, <2 x i1>)
define i32 @compute() {{
  %bank = alloca i64, align 8
  store i64 0, ptr %bank, align 8
  call void @llvm.masked.compressstore.v2f32(<2 x float> <float 1.0, float 0.0>,
                                            ptr {attribute} %bank, <2 x i1> <i1 true, i1 false>)
  %bits = load i32, ptr %bank, align 8
  ret i32 %bits
}}'''
    with pytest.raises(LLVMError, match='unsupported ABI attribute on masked memory intrinsic'):
        compile_ir(source, optimize=True)


def test_floating_indexed_memory_uses_scalar_store_span_on_padded_layout(tmp_path):
    vector, load, store, declaration, _, alignment = memory_intrinsics('indexed', 64, 16)
    mask = '<2 x i1> <i1 true, i1 false>'
    source = f'''target datalayout = "e-p:64:64-i64:64-f64:128"
{declaration}
define {{i64, i64}} @compute(i64 %initial, i64 %replacement) {{
  %bank = alloca [3 x i64], align 16
  %last = getelementptr [3 x i64], ptr %bank, i64 0, i64 2
  store i64 %initial, ptr %last, align 16
  %address = getelementptr double, ptr %bank, i64 1
  %pointers = insertelement <2 x ptr> poison, ptr %address, i32 0
  %loaded = call {vector} {load}(<2 x ptr> %pointers{alignment}, {mask}, {vector} poison)
  %lane = extractelement {vector} %loaded, i32 0
  %read = bitcast double %lane to i64
  %f = bitcast i64 %replacement to double
  %payload = insertelement {vector} poison, double %f, i32 0
  call void {store}({vector} %payload, <2 x ptr> %pointers{alignment}, {mask})
  %written = load i64, ptr %last, align 16
  %first = insertvalue {{i64, i64}} poison, i64 %read, 0
  %result = insertvalue {{i64, i64}} %first, i64 %written, 1
  ret {{i64, i64}} %result
}}'''
    with font(tmp_path, source) as machine:
        args = (0x7ff0000000000001, 0x8000000000000000)
        assert machine.invoke(*args) == args
