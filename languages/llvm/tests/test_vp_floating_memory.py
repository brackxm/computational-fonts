# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Byte-preserving floating vector loads and stores with explicit controls."""

import pytest

from test_llvm import WasmTrap, compile_ir, evaluate, font
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_vectors import native_vector
from test_vp_strided import scalar_reference


FAMILIES = ('contiguous', 'indexed', 'strided')
FLOAT_TYPES = {16: 'half', 32: 'float', 64: 'double'}


def memory_intrinsics(family, width, *, integer=False, alignment='', stride='%other'):
    lane = f'i{width}' if integer else FLOAT_TYPES[width]
    shape = f'v2{"i" if integer else "f"}{width}'
    vector = f'<2 x {lane}>'
    if family == 'indexed':
        load = f'llvm.vp.gather.{shape}.v2p0'
        store = f'llvm.vp.scatter.{shape}.v2p0'
        pointer = '<2 x ptr>'
    elif family == 'strided':
        load = f'llvm.experimental.vp.strided.load.{shape}.p0.i64'
        store = f'llvm.experimental.vp.strided.store.{shape}.p0.i64'
        pointer = 'ptr'
    else:
        load = f'llvm.vp.load.{shape}.p0'
        store = f'llvm.vp.store.{shape}.p0'
        pointer = 'ptr'
    signature = pointer + (', i64' if family == 'strided' else '') + ', <2 x i1>, i32'
    declaration = f'declare {vector} @{load}({signature})\ndeclare void @{store}({vector}, {signature})'
    address = f'{pointer} {alignment} %p' + (f', i64 {stride}' if family == 'strided' else '')
    return vector, load, store, declaration, address


def roundtrip_ir(family, width, initial, *, integer=False, alignment='align 1'):
    vector, load, store, declaration, address = memory_intrinsics(
        family, width, integer=integer, alignment=alignment
    )
    bits = f'<2 x i{width}>'
    storage = f'[3 x i{width}]'
    signature = f'{{ {bits}, {storage} }}'
    contents = '[' + ', '.join(f'i{width} {value}' for value in initial) + ']'
    if family == 'indexed':
        pointers = '''%p1 = getelementptr i8, ptr %bank, i64 %other
  %pair = insertelement <2 x ptr> poison, ptr %p0, i32 0
  %p = insertelement <2 x ptr> %pair, ptr %p1, i32 1'''
        base = '%p0'
    else:
        pointers, base = '', '%p'
    input_cast = '' if integer else f'%data = bitcast {bits} %values to {vector}'
    output_cast = '' if integer else f'%loaded_bits = bitcast {vector} %loaded to {bits}'
    source = f'''{declaration}
define {signature} @compute({bits} %values, <2 x i1> %write, <2 x i1> %read,
                             i32 %write_len, i32 %read_len, i64 %base, i64 %other) {{
  %bank = alloca {storage}, align 16
  store {storage} {contents}, ptr %bank, align 1
  {base} = getelementptr i8, ptr %bank, i64 %base
  {pointers}
  {input_cast}
  call void @{store}({vector} {'%values' if integer else '%data'}, {address}, <2 x i1> %write, i32 %write_len)
  %loaded = call {vector} @{load}({address}, <2 x i1> %read, i32 %read_len)
  {output_cast}
  %len0 = insertelement <2 x i32> poison, i32 %read_len, i32 0
  %lengths = shufflevector <2 x i32> %len0, <2 x i32> poison, <2 x i32> zeroinitializer
  %within = icmp ult <2 x i32> <i32 0, i32 1>, %lengths
  %enabled = and <2 x i1> %within, %read
  %selected = select <2 x i1> %enabled, {bits} {'%loaded' if integer else '%loaded_bits'}, {bits} zeroinitializer
  %after = load {storage}, ptr %bank, align 1
  %result0 = insertvalue {signature} poison, {bits} %selected, 0
  %result = insertvalue {signature} %result0, {storage} %after, 1
  ret {signature} %result
}}'''
    return source, load, store


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('width,binary', [(16, False), (16, True), (32, False), (64, True)])
def test_vp_floating_memory_matches_native_bytes(family, width, binary, tmp_path):
    size = width // 8
    samples = payloads(width)
    initial = samples[9], 1 << (width - 1), 1
    values = samples[7], samples[-3]
    source, load, store = roundtrip_ir(family, width, initial)
    native_source, _, _ = roundtrip_ir(family, width, initial, integer=True)
    if family == 'strided':
        native_source = scalar_reference(native_source)
    addresses = {
        'contiguous': [(0, 0), (1, 0), (-size, 0), (2 * size, 0)],
        'indexed': [(size, 0), (size, size), (0, -size), (-size, 2 * size)],
        'strided': [(0, size), (2 * size, -size), (size, 0), (0, 1), (-size, size)],
    }[family]
    controls = [
        ((1, 1), (1, 1), 2, 2), ((1, 0), (0, 1), 2, 2),
        ((0, 1), (1, 1), 1, 2), ((1, 1), (1, 1), 2, 1),
        ((1, 1), (1, 1), 0, 0), ((0, 0), (0, 0), 2, 2),
        ((0, 1), (0, 1), 2, 2),
    ]
    with native_vector(tmp_path, native_source, optimize=True) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=binary
    ) as machine:
        assert machine.manifest['vp_intrinsics'] == sorted((load, store))
        if binary:
            assert machine.manifest['optimization_skipped']['reason'] == 'floating-bit-operations'
        for base, other in addresses:
            offsets = base, {'contiguous': base + size, 'indexed': other, 'strided': base + other}[family]
            for write, read, write_len, read_len in controls:
                args = (*values, *write, *read, write_len, read_len, base % 2**64, other % 2**64)
                writes = [i < write_len and write[i] for i in range(2)]
                reads = [i < read_len and read[i] for i in range(2)]
                if any((writes[i] or reads[i]) and not 0 <= offset <= 2 * size
                       for i, offset in enumerate(offsets)):
                    with pytest.raises(WasmTrap, match='invalid_memory'):
                        machine.invoke(*args)
                    continue
                image = bytearray(b''.join(value.to_bytes(size, 'little') for value in initial))
                for offset, value, enabled in zip(offsets, values, writes):
                    if enabled:
                        image[offset:offset + size] = value.to_bytes(size, 'little')
                loaded = [int.from_bytes(image[offset:offset + size], 'little') if enabled else 0
                          for offset, enabled in zip(offsets, reads)]
                stored = [int.from_bytes(image[i:i + size], 'little') for i in range(0, len(image), size)]
                assert machine.invoke(*args) == native(*args) == (*loaded, *stored)


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('width', [16, 64])
def test_vp_floating_memory_uses_typed_abi_alignment(family, width):
    source, _, _ = roundtrip_ir(family, width, (1, 2, 3), alignment='')
    size = width // 8
    if family != 'contiguous':
        # Give the floating lane stricter ABI alignment than the integer of
        # the same width while retaining its scalar store span.
        source = f'target datalayout = "e-p:64:64-i{width}:{width}-f{width}:{2 * width}"\n' + source
    program = compile_ir(source)
    common = (11, 12, 0, 0, 1, 0, 0)
    for offset, read_len, valid in ((0, 1, True), (size, 1, False), (size, 0, True), (2 * size, 1, True)):
        result, flags = evaluate(program, (*common, read_len, offset, size))
        if valid:
            assert flags == set()
            assert result == ((1 + offset // size if read_len else 0), 0, 1, 2, 3)
        else:
            assert flags == {'trap.invalid_memory'}


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('width', [16, 32])
def test_vp_floating_memory_ignores_tail_pointer_and_mask_poison(family, width, tmp_path):
    vector, load, _, declaration, address = memory_intrinsics(family, width, alignment='align 1', stride='16')
    snan = payloads(width)[7]
    pointers = ('%p = insertelement <2 x ptr> poison, ptr %bank, i32 0' if family == 'indexed' else
                '%p = getelementptr i8, ptr %bank, i64 0')
    source = f'''{declaration}
define i{width} @compute(i1 %lane, i32 %evl) {{
  %bank = alloca i{width}
  store i{width} {snan}, ptr %bank
  {pointers}
  %data = call {vector} @{load}({address}, <2 x i1> <i1 true, i1 poison>, i32 %evl)
  %bits = bitcast {vector} %data to <2 x i{width}>
  %result = extractelement <2 x i{width}> %bits, i1 %lane
  ret i{width} %result
}}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0, 1) == snan
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1, 1)
        with pytest.raises(WasmTrap, match='unsupported_poison_vp_control'):
            machine.invoke(0, 2)


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('width', [16, 64])
def test_vp_floating_memory_preserves_virtual_origins(family, width, tmp_path):
    vector, load, store, declaration, address = memory_intrinsics(
        family, width, alignment='align 1', stride=str(width // 8)
    )
    lane = FLOAT_TYPES[width]
    # A half can carry only the allocation identifier, so extract it from
    # the original address and restore it before the final pointer cast.
    if width == 16:
        encode = '''%high = lshr i64 %address, 32
  %id = trunc i64 %high to i16
  %input = select i1 %forged, i16 1, i16 %id'''
        decode = '''%id_wide = zext i16 %bits to i64
  %restored = shl i64 %id_wide, 32'''
        restored = '%restored'
    else:
        encode = '%input = select i1 %forged, i64 4294967296, i64 %address'
        decode = ''
        restored = '%bits'
    pointers = ('%p = insertelement <2 x ptr> poison, ptr %bank, i32 0' if family == 'indexed' else
                '%p = getelementptr i8, ptr %bank, i64 0')
    source = f'''{declaration}
define i32 @compute(i32 %x, i1 %forged) {{
  %target = alloca i32
  %bank = alloca i{width}
  store i32 %x, ptr %target
  %address = ptrtoint ptr %target to i64
  {encode}
  %scalar = bitcast i{width} %input to {lane}
  %value = insertelement {vector} poison, {lane} %scalar, i32 0
  {pointers}
  call void @{store}({vector} %value, {address}, <2 x i1> <i1 true, i1 false>, i32 2)
  %data = call {vector} @{load}({address}, <2 x i1> <i1 true, i1 false>, i32 2)
  %f = extractelement {vector} %data, i32 0
  %bits = bitcast {lane} %f to i{width}
  {decode}
  %out = inttoptr i64 {restored} to ptr
  %result = load i32, ptr %out
  ret i32 %result
}}'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(109, 0) == 109
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(109, 1)


def test_bfloat_vp_load_keeps_exact_bits_with_optimization():
    source = '''declare <2 x bfloat> @llvm.vp.load.v2bf16.p0(ptr, <2 x i1>, i32)
@data = constant <2 x bfloat> <bfloat 0xR7F81, bfloat 0xR8000>
define <2 x i16> @compute() {
  %v = call <2 x bfloat> @llvm.vp.load.v2bf16.p0(ptr @data, <2 x i1> <i1 true, i1 true>, i32 2)
  %bits = bitcast <2 x bfloat> %v to <2 x i16>
  ret <2 x i16> %bits
}'''
    assert evaluate(compile_ir(source,optimize=True),())==((0x7f81,0x8000),set())
