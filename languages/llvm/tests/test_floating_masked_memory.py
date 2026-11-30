# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Floating masked memory preserves exact bits and predicated accesses."""
from itertools import product

import pytest

from test_llvm import LLVMError, WasmTrap, compile_ir, font
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_masked_memory import encode
from test_vectors import native_vector


FAMILIES = ('contiguous', 'indexed', 'packed')


@pytest.mark.parametrize('family', ['contiguous', 'indexed'])
@pytest.mark.parametrize('alignment_source', ['default', 'call'])
@pytest.mark.parametrize('binary', [False, True])
def test_masked_pointer_alignment_attributes(family, alignment_source, binary, tmp_path):
    vector, load, store, _, pointer, _ = memory_intrinsics(family, 16, 1)
    call_align = ' align 8' if alignment_source == 'call' else ''
    address = '%base'
    indexed_address = ''
    if family == 'indexed':
        address = '%pointers'
        indexed_address = '%pointers = insertelement <2 x ptr> poison, ptr %base, i32 0'
    source = f'''
    declare {vector} {load}({pointer}, <2 x i1>, {vector})
    declare void {store}({vector}, {pointer}, <2 x i1>)
    define i16 @compute(i1 %enabled) {{
        %bytes = alloca [8 x i8], align 8
        %base = getelementptr i8, ptr %bytes, i64 1
        {indexed_address}
        %mask = insertelement <2 x i1> zeroinitializer, i1 %enabled, i32 0
        call void {store}({vector} <half 0xH3555, half poison>, {pointer}{call_align} {address}, <2 x i1> %mask)
        %out = call {vector} {load}({pointer}{call_align} {address}, <2 x i1> %mask,
                                  {vector} <half 0xH8000, half poison>)
        %lane = extractelement {vector} %out, i32 0
        %bits = bitcast half %lane to i16
        ret i16 %bits
    }}'''
    with font(tmp_path, bitcode(source) if binary else source, optimize=True) as machine:
        assert machine.invoke(0) == 0x8000
        if alignment_source == 'default':
            assert machine.invoke(1) == 0x3555
        else:
            with pytest.raises(WasmTrap, match='invalid_memory'):
                machine.invoke(1)


def memory_intrinsics(family, width, alignment, *, bfloat=False, legacy=True):
    lane = 'bfloat' if bfloat else {16: 'half', 32: 'float', 64: 'double', 128: 'fp128'}[width]
    vector = f'<2 x {lane}>'
    mask = '<2 x i1>'
    indexed = family == 'indexed'
    packed = family == 'packed'
    load, store = ('gather', 'scatter') if indexed else ('expandload', 'compressstore') if packed else ('load', 'store')
    suffix = '.v2p0' if indexed else '' if packed else '.p0'
    overload = 'bf16' if bfloat else f'f{width}'
    load, store = (f'@llvm.masked.{op}.v2{overload}{suffix}' for op in (load, store))
    pointer = '<2 x ptr>' if indexed else 'ptr'
    immediate_alignment = legacy and not packed
    align_type = ', i32' if immediate_alignment else ''
    declarations = (
        f'declare {vector} {load}({pointer}{align_type}, {mask}, {vector})\n'
        f'declare void {store}({vector}, {pointer}{align_type}, {mask})'
    )
    align_arg = f', i32 {alignment}' if immediate_alignment else ''
    return vector, load, store, declarations, pointer, align_arg


def roundtrip_ir(family, width, *, bfloat=False, legacy=True):
    vector, load, store, declaration, pointer, alignment = memory_intrinsics(
        family, width, 1, bfloat=bfloat, legacy=legacy)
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


@pytest.mark.parametrize('family,legacy,binary', [
    ('contiguous', True, True), ('contiguous', False, False),
    ('indexed', True, True), ('indexed', False, True), ('packed', True, True),
])
def test_bfloat_masked_memory_preserves_payloads(family, legacy, binary, tmp_path):
    source = roundtrip_ir(family, 16, bfloat=True, legacy=legacy)
    expected = (0x8000, 0x8001, 0, 0x8001) if family == 'contiguous' else (0x8000, 0x7f81, 0x7f81, 0)
    with font(tmp_path, bitcode(source) if binary else source, optimize=True) as machine:
        assert machine.invoke(0x7f81, 0x8001, 0x8000, 0xffc5, 0, 1) == expected
        assert machine.invoke(0x7f81, 0x8001, 0x8000, 0xffc5, 0, 0) == (0x8000, 0xffc5, 0, 0)


@pytest.mark.parametrize('family,legacy,binary', [
    ('contiguous',True,True),('contiguous',False,False),
    ('indexed',True,True),('indexed',False,True),('packed',True,True),
])
def test_fp128_masked_memory_preserves_payloads(family,legacy,binary,tmp_path):
    source = roundtrip_ir(family,128,legacy=legacy)
    nan,subnormal,minus_zero,other = 0x7fff<<112|1,1<<127|1,1<<127,0x7fff<<112|5
    expected = (minus_zero,subnormal,0,subnormal) if family=='contiguous' else (minus_zero,nan,nan,0)
    data = encode((nan,subnormal,minus_zero,other),128)
    with font(tmp_path,bitcode(source) if binary else source,optimize=True) as machine:
        assert machine.invoke(*data,0,1)==tuple(encode(expected,128))
        assert machine.invoke(*data,0,0)==tuple(encode((minus_zero,other,0,0),128))


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('width,binary', [(16, False), (16, True), (32, False), (64, True)])
def test_floating_masked_memory_roundtrip_matches_native(family, width, binary, tmp_path):
    source = roundtrip_ir(family, width)
    values = payloads(width)
    with native_vector(tmp_path, source) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=binary
    ) as machine:
        if binary:
            assert machine.manifest['optimization_skipped']['reason'] == 'floating-bit-operations'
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


@pytest.mark.parametrize('width,signaling_nan', [(16, 0xfc01), (32, 0x7f800001)])
def test_floating_masked_load_guards_misalignment_and_poison_mask(width, signaling_nan, tmp_path):
    lane = {16: 'half', 32: 'float'}[width]
    vector, load, _, declaration, _, alignment = memory_intrinsics('contiguous', width, 8)
    source = f'''{declaration}
define i{width} @compute(i1 %enabled, i1 %misalign, i1 %poison_mask) {{
  %bank = alloca [3 x i{width}], align 8
  store i{width} {signaling_nan}, ptr %bank, align 8
  %offset = select i1 %misalign, i64 {width // 8}, i64 0
  %p = getelementptr i8, ptr %bank, i64 %offset
  %control = select i1 %poison_mask, i1 poison, i1 %enabled
  %mask = insertelement <2 x i1> zeroinitializer, i1 %control, i32 0
  %loaded = call {vector} {load}(ptr %p{alignment}, <2 x i1> %mask,
                                  {vector} <{lane} -0.0, {lane} poison>)
  %bits = bitcast {vector} %loaded to <2 x i{width}>
  %result = extractelement <2 x i{width}> %bits, i32 0
  ret i{width} %result
}}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(1, 0, 0) == signaling_nan
        assert machine.invoke(0, 1, 0) == 1 << (width - 1)
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(1, 1, 0)
        with pytest.raises(WasmTrap, match='unsupported_poison_mask'):
            machine.invoke(0, 0, 1)


@pytest.mark.parametrize('family', FAMILIES)
def test_half_masked_memory_ignores_inactive_invalid_addresses(family, tmp_path):
    vector, load, store, declaration, pointer, alignment = memory_intrinsics(family, 16, 1)
    pointers = '%p = insertelement <2 x ptr> poison, ptr %base, i32 0' if family == 'indexed' else ''
    address = '%p' if family == 'indexed' else '%base'
    source = f'''{declaration}
define i16 @compute(i1 %first, i1 %second, i1 %invalid_base) {{
  %bank = alloca i16, align 2
  store i16 64513, ptr %bank, align 2
  %base = select i1 %invalid_base, ptr poison, ptr %bank
  {pointers}
  %partial = insertelement <2 x i1> poison, i1 %first, i32 0
  %mask = insertelement <2 x i1> %partial, i1 %second, i32 1
  %loaded = call {vector} {load}({pointer} {address}{alignment}, <2 x i1> %mask,
                                 {vector} <half -0.0, half poison>)
  call void {store}({vector} %loaded, {pointer} {address}{alignment}, <2 x i1> %mask)
  %first_value = extractelement {vector} %loaded, i32 0
  %result = bitcast half %first_value to i16
  ret i16 %result
}}'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(1, 0, 0) == 0xfc01
        assert machine.invoke(0, 0, 1) == 0x8000
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(1, 1, 0)


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('width', [16, 64])
def test_floating_masked_memory_preserves_virtual_origins(family, width, tmp_path):
    lane = {16: 'half', 64: 'double'}[width]
    vector, load, store, declaration, pointer, alignment = memory_intrinsics(family, width, 1)
    pointers = ('%p = insertelement <2 x ptr> poison, ptr %bank, i32 0' if family == 'indexed' else
                '%p = getelementptr i8, ptr %bank, i64 0')
    mask = '<2 x i1> <i1 true, i1 false>'
    forged = 4 if width == 16 else 4294967300
    restored = ('''%relative = zext i16 %bits to i64
  %address_with_base = add i64 %relative, 4294967296''' if width == 16 else '')
    out = '%address_with_base' if width == 16 else '%bits'
    source = f'''{declaration}
define i32 @compute(i32 %value, i1 %forged) {{
  %object = alloca [2 x i32]
  %target = getelementptr i32, ptr %object, i64 1
  %bank = alloca i{width}
  store i32 %value, ptr %target
  %address = ptrtoint ptr %target to i{width}
  %input = select i1 %forged, i{width} {forged}, i{width} %address
  %scalar = bitcast i{width} %input to {lane}
  %payload = insertelement {vector} poison, {lane} %scalar, i32 0
  {pointers}
  call void {store}({vector} %payload, {pointer} %p{alignment}, {mask})
  %loaded = call {vector} {load}({pointer} %p{alignment}, {mask}, {vector} poison)
  %read = extractelement {vector} %loaded, i32 0
  %bits = bitcast {lane} %read to i{width}
  {restored}
  %out = inttoptr i64 {out} to ptr
  %result = load i32, ptr %out
  ret i32 %result
}}'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(109, 0) == 109
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(109, 1)


@pytest.mark.parametrize('family', ['contiguous', 'packed'])
@pytest.mark.parametrize('width', [16, 32])
def test_floating_masked_memory_rejects_padded_scalar_layout(family, width):
    source = f'target datalayout = "e-p:64:64-i32:32-f{width}:64"\n' + roundtrip_ir(family, width)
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


@pytest.mark.parametrize('width,signaling_nan', [(16, 0xfc01), (64, 0x7ff0000000000001)])
def test_floating_indexed_memory_uses_scalar_store_span_on_padded_layout(width, signaling_nan, tmp_path):
    lane = {16: 'half', 64: 'double'}[width]
    padded_alignment = width // 4
    vector, load, store, declaration, _, alignment = memory_intrinsics('indexed', width, padded_alignment)
    mask = '<2 x i1> <i1 true, i1 false>'
    integer = f'i{width}'
    array = f'[3 x {integer}]'
    result = f'{{{integer}, {integer}}}'
    source = f'''target datalayout = "e-p:64:64-i{width}:{width}-f{width}:{2 * width}"
{declaration}
define {result} @compute({integer} %initial, {integer} %replacement) {{
  %bank = alloca {array}, align {padded_alignment}
  %last = getelementptr {array}, ptr %bank, i64 0, i64 2
  store {integer} %initial, ptr %last, align {padded_alignment}
  %address = getelementptr {lane}, ptr %bank, i64 1
  %pointers = insertelement <2 x ptr> poison, ptr %address, i32 0
  %loaded = call {vector} {load}(<2 x ptr> %pointers{alignment}, {mask}, {vector} poison)
  %lane = extractelement {vector} %loaded, i32 0
  %read = bitcast {lane} %lane to {integer}
  %f = bitcast {integer} %replacement to {lane}
  %payload = insertelement {vector} poison, {lane} %f, i32 0
  call void {store}({vector} %payload, <2 x ptr> %pointers{alignment}, {mask})
  %written = load {integer}, ptr %last, align {padded_alignment}
  %first = insertvalue {result} poison, {integer} %read, 0
  %result = insertvalue {result} %first, {integer} %written, 1
  ret {result} %result
}}'''
    with font(tmp_path, source) as machine:
        args = (signaling_nan, 1 << (width - 1))
        assert machine.invoke(*args) == args
