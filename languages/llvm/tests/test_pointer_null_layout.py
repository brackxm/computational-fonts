# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Null encodings in LLVM 23 default-address-space data layouts."""

import struct

import pytest

from test_bits_hints import bitcode
from test_llvm import LLVMError, WasmTrap, compile_ir, evaluate, font
from llvmfont.bitcode import Record, bitcode_stream, module_records, replace_record_field
from llvmfont.compiler import parse


@pytest.mark.parametrize('width,index', [(32,32), (64,32), (64,64)])
@pytest.mark.parametrize('form', ['text', 'roundtrip'])
def test_all_ones_null_casts_and_gep(width, index, form):
    source = f'''
    target datalayout = "e-po:{width}:{width}:{width}:{index}"
    define {{i64, i{index}, i64, i1}} @compute(i{width} %raw) {{
      %bits = ptrtoint ptr null to i64
      %address = ptrtoaddr ptr null to i{index}
      %advanced = getelementptr i8, ptr null, i{index} 2
      %offset = ptrtoint ptr %advanced to i64
      %fromint = inttoptr i{width} %raw to ptr
      %isnull = icmp eq ptr %fromint, null
      %a = insertvalue {{i64, i{index}, i64, i1}} poison, i64 %bits, 0
      %b = insertvalue {{i64, i{index}, i64, i1}} %a, i{index} %address, 1
      %c = insertvalue {{i64, i{index}, i64, i1}} %b, i64 %offset, 2
      %d = insertvalue {{i64, i{index}, i64, i1}} %c, i1 %isnull, 3
      ret {{i64, i{index}, i64, i1}} %d
    }}'''
    if form=='roundtrip':
        with parse(source) as module:
            source = module.as_bitcode()
    program = compile_ir(source, pointer_model='virtual', optimize=True)
    assert program.metadata['optimization_skipped'] == {'reason':'nonzero-null-pointer'}
    representation = (1<<width)-1
    address = (1<<index)-1
    expected = representation, address, (representation & ~address) | 1
    assert evaluate(program,[0]) == ((*expected, 0), set())
    assert evaluate(program,[representation]) == ((*expected, 1), set())


@pytest.mark.parametrize('wrapped', [False, True])
@pytest.mark.parametrize('flag', ['o', 'z'])
def test_bitcode_layout_record_preserves_offsets(wrapped, flag):
    source = '''
    target datalayout = "e-p0:64:64"
    define i64 @compute() {
      %bits = ptrtoint ptr null to i64
      ret i64 %bits
    }'''
    # Write a same-length layout record so LLVM 20 can generate the rest of
    # the fixture. Old readers reject the resulting LLVM 23 layout spelling.
    data = bytearray(bitcode(source))
    base,stream = bitcode_stream(data)
    for records,_ in module_records(stream,tracked=(3,)):
        for record in records:
            if isinstance(record,Record) and record.code==3:
                assert bytes(record.values)==b'e-p0:64:64'
                replace_record_field(data,base,record.fields[3],ord(flag))
    data = bytes(data)
    if wrapped:
        data = struct.pack('<IIIII', 0x0b17c0de, 0, 24, len(data), 0)+b'\0'*4+data
    program = compile_ir(data, pointer_model='virtual')
    expected = (1<<64)-1 if flag=='o' else 0
    assert evaluate(program,[]) == ((expected,), set())


@pytest.mark.parametrize('model', ['opaque', 'virtual'])
def test_null_pointer_in_typed_and_untyped_memory(model, tmp_path):
    source = '''
    target datalayout = "E-po:32:32"
    @typed = global [2 x ptr] zeroinitializer
    @raw = global i32 0
    define i1 @compute(i1 %use_raw, i32 %bits) {
      store i32 %bits, ptr @raw
      %element = getelementptr [2 x ptr], ptr @typed, i32 0, i32 1
      %slot = select i1 %use_raw, ptr @raw, ptr %element
      %loaded = load ptr, ptr %slot
      %isnull = icmp eq ptr %loaded, null
      ret i1 %isnull
    }'''
    with font(tmp_path,source,pointer_model=model,optimize=True) as machine:
        assert machine.invoke(0,0) == 1
        assert machine.invoke(1,0xffffffff) == 1
        if model=='virtual':
            assert machine.invoke(1,0) == 0
        else:
            with pytest.raises(WasmTrap,match='pointer_representation'):
                machine.invoke(1,0)


@pytest.mark.parametrize('layouts,expected', [
    (('po:64:64-pz0:64:64',), 0),
    (('po:64:64-p0:64:64',), 0),
    ((r'pz:64:64-p\6F00:64:64',), (1<<64)-1),
    (('po:64:64', 'p:64:64'), 0),
    (('p:64:64', 'po:64:64'), (1<<64)-1),
])
def test_last_default_space_spec_controls_null_encoding(layouts, expected):
    source = ''.join(f'target datalayout = "e-{layout}"\n' for layout in layouts) + '''
    define i64 @compute() {
      %bits = ptrtoint ptr null to i64
      ret i64 %bits
    }'''
    program = compile_ir(source,pointer_model='virtual')
    assert evaluate(program,[]) == ((expected,), set())


@pytest.mark.parametrize('flags', ['oz', 'zo', 'oo', 'zz'])
def test_rejects_multiple_null_encoding_flags(flags):
    with pytest.raises(LLVMError,match='only one null pointer representation flag'):
        parse(f'target datalayout = "e-p{flags}:64:64"')


def test_virtual_null_and_raw_zero_have_distinct_objectsize_and_alignment():
    source = '''
    target datalayout = "e-po:64:64"
    declare i32 @llvm.objectsize.i32.p0(ptr, i1, i1, i1)
    declare void @llvm.assume(i1)
    define {i32, i32} @compute(i1 %check_null) {
      %zero = getelementptr i8, ptr null, i64 1
      %pointer = select i1 %check_null, ptr null, ptr %zero
      call void @llvm.assume(i1 true) ["align"(ptr %pointer, i64 2)]
      %nullsize = call i32 @llvm.objectsize.i32.p0(ptr null, i1 false, i1 false, i1 false)
      %zerosize = call i32 @llvm.objectsize.i32.p0(ptr %zero, i1 false, i1 false, i1 false)
      %a = insertvalue {i32,i32} poison, i32 %nullsize, 0
      %b = insertvalue {i32,i32} %a, i32 %zerosize, 1
      ret {i32,i32} %b
    }'''
    program = compile_ir(source,pointer_model='virtual',optimize=True)
    assert evaluate(program,[0]) == ((0,0xffffffff), set())
    assert 'trap.undefined_behavior' in evaluate(program,[1])[1]


def test_conditional_pointer_store_distinguishes_raw_zero_from_null():
    source = '''
    target datalayout = "e-po:64:64"
    @_ZTV1A = constant { [1 x i32] } zeroinitializer
    @slot = global i64 0
    @message = constant [2 x i8] c"x\\00"
    declare void @_ZSt20__throw_length_errorPKc(ptr)
    define i1 @compute(i1 %use_null, i1 %error) {
      br i1 %error, label %fail, label %choose
    fail:
      call void @_ZSt20__throw_length_errorPKc(ptr @message)
      unreachable
    choose:
      br i1 %use_null, label %write, label %read
    write:
      store ptr null, ptr @slot
      br label %read
    read:
      %loaded = load ptr, ptr @slot
      %isnull = icmp eq ptr %loaded, null
      ret i1 %isnull
    }'''
    # Relative vtables and exception messages keep tags on virtual pointer bytes.
    program = compile_ir(source,pointer_model='virtual')
    assert evaluate(program,[0,0]) == ((0,), set())
    assert evaluate(program,[1,0]) == ((1,), set())
