# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""LLVM 23 byte loads and stores preserve raw memory through SSA."""

import re
import shutil
from struct import pack
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, evaluate, font
from llvmfont.compiler import parse


def imported_example(form,name='byte-memory'):
    example = HERE/'examples'/f'{name}.ll'
    if form=='text': return example.read_text()
    data = example.with_suffix('.bc').read_bytes()
    if form=='wrapped': return pack('<IIIII',0x0b17c0de,0,24,len(data),0)+b'\0'*4+data
    if form=='roundtrip':
        with parse(data) as module:
            return module.as_bitcode()
    return data


@pytest.fixture
def native_byte_reader():
    if llvm.llvm_version_info>=(23,): return
    for name in ('llvm-dis-23','llvm-dis'):
        path = shutil.which(name)
        if path is None: continue
        result = subprocess.run([path,'--version'],capture_output=True,text=True,timeout=5)
        version = re.search(r'\bLLVM version (\d+)',result.stdout)
        if result.returncode==0 and version is not None and int(version[1])>=23: return
    pytest.skip('LLVM 23-compatible llvm-dis is unavailable')


@pytest.mark.parametrize('form',['text','bitcode','wrapped','roundtrip'])
@pytest.mark.parametrize('model',['opaque','virtual'])
def test_byte_copies_preserve_split_pointer_payloads(form,model,tmp_path):
    with font(tmp_path,imported_example(form),function='compute',pointer_model=model,optimize=True) as machine:
        assert machine.manifest['optimization_skipped']=={'reason':'byte-types'}
        assert machine.invoke(30)==42
        assert machine.invoke(255)==11


@pytest.mark.parametrize('form',['text','bitcode','wrapped'])
def test_signed_and_wide_scalar_byte_literals(form):
    program = compile_ir(imported_example(form),function='literals')
    assert evaluate(program,())==(((1<<32),65536-61),set())


@pytest.mark.parametrize('form',['text','bitcode','wrapped','roundtrip'])
def test_packed_byte_lanes_and_scalar_padding(form,tmp_path):
    source = imported_example(form,'byte-packed-memory')
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0xbd,1)==0xbd
        assert machine.invoke(0xbd,0)==0xbe
    with font(tmp_path,source,function='freeze_padding') as machine:
        assert machine.invoke(0x1ab)==0x1ab
        assert machine.invoke(0x3ab)==0xab
    words = ((1<<64)-61,(1<<64)-1,(1<<64)-1,(1<<63)-1)
    assert evaluate(compile_ir(source,function='odd_literals'),())==((1,*words),set())


def test_big_endian_packed_byte_lanes_and_scalar_padding(tmp_path):
    source = imported_example('text','byte-packed-memory').replace('"e-p:', '"E-p:')
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0x7d,1)==0x7d
        assert machine.invoke(0x7d,0)==0xbd
    with font(tmp_path,source,function='freeze_padding') as machine:
        assert machine.invoke(0x1ab)==0x1ab
        assert machine.invoke(0x3ab)==0xab


def test_partial_byte_store_marks_padding_poison_only_if_all_payload_bits_are_poison(tmp_path):
    source = '''
    define i1 @compute(i1 %value, i1 %clear) {
      %bits = insertelement <2 x b1> poison, b1 1, i32 0
      %raw = select i1 %value, <2 x b1> %bits, <2 x b1> poison
      %slot = alloca i8
      store <2 x b1> %raw, ptr %slot
      %read = load <8 x i1>, ptr %slot
      %defined = extractelement <8 x i1> %read, i32 0
      %padding = extractelement <8 x i1> %read, i32 7
      %result = select i1 %clear, i1 %defined, i1 %padding
      ret i1 %result
    }'''
    with font(tmp_path,source) as machine:
        assert machine.invoke(1,1)==1
        assert machine.invoke(1,0)==0
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(0,0)


@pytest.mark.parametrize('endian',['e','E'])
def test_odd_width_byte_bitcast_keeps_lane_order_and_payload(endian,tmp_path):
    source = f'''
    target datalayout = "{endian}-p:64:64"
    define <3 x i3> @compute(i9 %input, i3 %value) {{
      %raw = bitcast i9 %input to b9
      %lanes = bitcast b9 %raw to <3 x b3>
      %byte = bitcast i3 %value to b3
      %edited = insertelement <3 x b3> %lanes, b3 %byte, i32 0
      %result = bitcast <3 x b3> %edited to <3 x i3>
      ret <3 x i3> %result
    }}'''
    with font(tmp_path,source) as machine:
        assert machine.invoke(0b111010001,3)==((3,2,7) if endian=='e' else (3,2,1))


@pytest.mark.parametrize('model',['opaque','virtual'])
@pytest.mark.parametrize('endian',['e','E'])
@pytest.mark.parametrize('memory',[False,True])
def test_subbyte_pointer_parts_require_their_original_bit_positions(model,endian,memory,tmp_path):
    # Swap the nibbles in a zero byte. The numerical address still matches.
    low = 0 if endian=='e' else 14
    indices = list(range(16))
    indices[low],indices[low+1] = indices[low+1],indices[low]
    mask = ', '.join(f'i32 {index}' for index in indices)
    split = ('store ptr %storage, ptr %source\n      %parts = load <16 x b4>, ptr %source' if memory else
             '%parts = bitcast ptr %storage to <16 x b4>')
    join = ('store <16 x b4> %selected, ptr %dest\n      %pointer = load ptr, ptr %dest' if memory else
            '%raw = bitcast <16 x b4> %selected to b64\n      %pointer = bitcast b64 %raw to ptr')
    source = f'''
    target datalayout = "{endian}-p:64:64"
    define i8 @compute(i1 %swap, i8 %input) {{
      %storage = alloca i8, align 16
      %source = alloca ptr
      %dest = alloca ptr
      store i8 %input, ptr %storage
      {split}
      %swapped = shufflevector <16 x b4> %parts, <16 x b4> poison, <16 x i32> <{mask}>
      %selected = select i1 %swap, <16 x b4> %swapped, <16 x b4> %parts
      {join}
      %result = load i8, ptr %pointer
      ret i8 %result
    }}'''
    with font(tmp_path,source,pointer_model=model) as machine:
        assert machine.invoke(0,161)==161
        with pytest.raises(WasmTrap,match='invalid_memory'):
            machine.invoke(1,161)


def test_typed_pointer_load_keeps_integer_origins_in_byte_modules(tmp_path):
    source = '''
    define i8 @compute(i8 %input) {
      %storage = alloca i8
      %dest = alloca ptr
      %byte_slot = alloca b9
      store i8 %input, ptr %storage
      %address = ptrtoint ptr %storage to i64
      %bits = bitcast i64 %address to <16 x i4>
      store <16 x i4> %bits, ptr %dest
      %pointer = load ptr, ptr %dest
      %result = load i8, ptr %pointer
      ret i8 %result
    }'''
    with font(tmp_path,source,pointer_model='virtual') as machine:
        assert machine.invoke(161)==161


@pytest.mark.parametrize('endian',['e','E'])
def test_aggregate_storage_uses_original_stride_and_only_stored_bytes(endian,tmp_path):
    source = f'''
    target datalayout = "{endian}-p:64:64-i24:32"
    %values = type {{i32, [2 x b24]}}
    define i32 @compute(i24 %input, i1 %keep) {{
      %slot = alloca %values
      %first = getelementptr %values, ptr %slot, i32 0, i32 1, i32 0
      %last = getelementptr %values, ptr %slot, i32 0, i32 1, i32 1
      store i32 4294967295, ptr %last
      store i24 %input, ptr %first
      %raw = load b24, ptr %first
      %selection = select i1 %keep, b24 %raw, b24 18
      store b24 %selection, ptr %last
      %result = load i32, ptr %last
      ret i32 %result
    }}'''
    with font(tmp_path,source) as machine:
        if endian=='e':
            assert machine.invoke(0x123456,1)==0xff123456
            assert machine.invoke(0x123456,0)==0xff000012
        else:
            assert machine.invoke(0x123456,1)==0x123456ff
            assert machine.invoke(0x123456,0)==0x000012ff


@pytest.mark.parametrize('vectors',[False,True])
def test_raw_copy_keeps_poison_local_to_packed_bits(vectors,tmp_path):
    typ = '<2 x b8>' if vectors else 'b16'
    source = f'''
    define i1 @compute(i1 %input, i1 %clean, i32 %lane) {{
      %source = alloca i16
      %dest = alloca {typ}
      %first = insertelement <16 x i1> poison, i1 %input, i32 2
      store <16 x i1> %first, ptr %source
      %raw = load {typ}, ptr %source
      %selected = select i1 %clean, {typ} zeroinitializer, {typ} %raw
      store {typ} %selected, ptr %dest
      %decoded = load <16 x i1>, ptr %dest
      %result = extractelement <16 x i1> %decoded, i32 %lane
      ret i1 %result
    }}'''
    with font(tmp_path,source) as machine:
        assert machine.invoke(1,0,2)==1
        assert machine.invoke(0,0,2)==0
        assert machine.invoke(1,1,3)==0
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(1,0,3)
    frozen = source.replace('store '+typ+' %selected',
                            f'%frozen = freeze {typ} %selected\n      store {typ} %frozen')
    with font(tmp_path,frozen) as machine:
        assert machine.invoke(1,0,2)==1
        assert machine.invoke(1,0,3)==0


def test_carrier_does_not_conflate_integer_and_byte_operand_types():
    source = '''
    define i8 @compute() {
      %source = alloca b8
      %raw = load b8, ptr %source
      ret i8 %raw
    }'''
    with pytest.raises(LLVMError,match='type'):
        compile_ir(source)


@pytest.mark.parametrize('endian,expected',[('e',(0x34,0x12)),('E',(0x12,0x34))])
@pytest.mark.parametrize('roundtrip',[False,True])
def test_numeric_byte_reshaping_preserves_bits_and_lane_order(endian,expected,roundtrip,tmp_path):
    source = f'''
    target datalayout = "{endian}-p:64:64"
    define <2 x i8> @compute(i16 %x) {{
      %raw = bitcast i16 %x to b16
      %parts = bitcast b16 %raw to <2 x b8>
      %result = bitcast <2 x b8> %parts to <2 x i8>
      ret <2 x i8> %result
    }}'''
    if roundtrip:
        with parse(source) as module:
            source = module.as_bitcode()
    with font(tmp_path,source,optimize=True) as machine:
        assert machine.invoke(0x1234)==expected


@pytest.mark.parametrize('model',['opaque','virtual'])
def test_byte_bitcast_reconstructs_a_pointer_from_ordered_parts(model,tmp_path):
    source = '''
    target datalayout = "E-p:64:64"
    define i8 @compute(i8 %x) {
      %storage = alloca i8
      store i8 %x, ptr %storage
      %parts = bitcast ptr %storage to <2 x b32>
      %raw = bitcast <2 x b32> %parts to b64
      %roundtrip = bitcast b64 %raw to ptr
      %result = load i8, ptr %roundtrip
      ret i8 %result
    }'''
    with font(tmp_path,source,pointer_model=model) as machine:
        assert machine.invoke(159)==159


def test_numeric_and_incomplete_casts_do_not_confer_allocation_authority(tmp_path):
    source = '''
    target datalayout = "e-p:64:64"
    define i8 @compute(i2 %mode, i8 %x) {
      %storage = alloca i8
      store i8 %x, ptr %storage
      %raw = bitcast ptr %storage to b64
      %parts = bitcast b64 %raw to <8 x b8>
      %edited = insertelement <8 x b8> %parts, b8 0, i32 0
      %incomplete = bitcast <8 x b8> %edited to ptr
      %number = bitcast b64 %raw to i64
      %numeric = inttoptr i64 %number to ptr
      %complete = bitcast b64 %raw to ptr
      %first = icmp eq i2 %mode, 0
      %second = icmp eq i2 %mode, 1
      %alternate = select i1 %second, ptr %incomplete, ptr %numeric
      %result = select i1 %first, ptr %complete, ptr %alternate
      %data = load i8, ptr %result
      ret i8 %data
    }'''
    with font(tmp_path,source,pointer_model='virtual') as machine:
        assert machine.invoke(0,76)==76
        for mode in (1,2):
            with pytest.raises(WasmTrap,match='invalid_memory'):
                machine.invoke(mode,76)


def test_cast_poison_is_checked_per_destination_lane(tmp_path):
    source = '''
    define i1 @compute(i1 %input, i32 %lane) {
      %bits = insertelement <8 x i1> poison, i1 %input, i32 5
      %raw = bitcast <8 x i1> %bits to b8
      %parts = bitcast b8 %raw to <8 x i1>
      %result = extractelement <8 x i1> %parts, i32 %lane
      ret i1 %result
    }'''
    with font(tmp_path,source) as machine:
        assert machine.invoke(1,5)==1
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(1,6)


def test_mismatched_byte_cast_widths_are_rejected():
    source = 'define i8 @f(i16 %x) { %raw = bitcast i16 %x to b16\n %r = bitcast b16 %raw to i8\n ret i8 %r }'
    with pytest.raises(LLVMError,match='matching bit sizes'):
        compile_ir(source)


@pytest.mark.parametrize('form',['text','bitcode','wrapped'])
def test_entry_byte_words_use_the_original_bit_width(form,tmp_path):
    words = (0x123456789abcdef0,0xfedcba9876543210,225)
    with font(tmp_path,imported_example(form),function='wide_bytes') as machine:
        assert machine.invoke(*words)==words


def test_opaque_pointer_fragments_cannot_escape_through_a_byte_result(tmp_path):
    source = '''
    target datalayout = "e-p:64:64"
    define b64 @compute() {
      %slot = alloca i8
      %raw = bitcast ptr %slot to b64
      ret b64 %raw
    }'''
    with font(tmp_path,source) as machine:
        with pytest.raises(WasmTrap,match='pointer_as_integer'):
            machine.invoke()


@pytest.mark.parametrize('form',['text','bitcode'])
def test_atomic_byte_vectors_use_total_storage_width(form,tmp_path):
    with font(tmp_path,imported_example(form),function='copy_atomic_vector',optimize=True) as machine:
        assert machine.invoke(0x12345678)==0x12345678


def test_identical_addresses_with_different_origins_cannot_be_joined_into_an_owned_pointer(tmp_path):
    source = '''
    target datalayout = "e-p:64:64"
    define i8 @compute(i1 %mixed, i8 %input) {
      %a = alloca i8
      %b = alloca i8
      store i8 %input, ptr %a
      %a_address = ptrtoint ptr %a to i64
      %b_address = ptrtoint ptr %b to i64
      %zero = sub i64 %b_address, %b_address
      %bits = add i64 %a_address, %zero
      %derived = inttoptr i64 %bits to ptr
      %original = bitcast ptr %a to <8 x b8>
      %both = bitcast ptr %derived to <8 x b8>
      %part = extractelement <8 x b8> %original, i32 0
      %joined = insertelement <8 x b8> %both, b8 %part, i32 0
      %selected = select i1 %mixed, <8 x b8> %joined, <8 x b8> %both
      %pointer = bitcast <8 x b8> %selected to ptr
      %result = load i8, ptr %pointer
      ret i8 %result
    }'''
    with font(tmp_path,source,pointer_model='virtual') as machine:
        assert machine.invoke(0,57)==57
        with pytest.raises(WasmTrap,match='invalid_memory'):
            machine.invoke(1,57)


def test_byte_strings_also_work_in_text_ir(tmp_path):
    with font(tmp_path,imported_example('text','byte-packed-literals')) as machine:
        assert machine.invoke(0)==(208,7,511)
        assert machine.invoke(1)==(208,99,511)
    source = '''
    target datalayout = "e-p:64:64"
    @value = constant [2 x b8] c"é"
    define i16 @compute() { %word = load i16, ptr @value, align 1
      ret i16 %word }
    '''
    assert evaluate(compile_ir(source),())==((0xa9c3,),set())


@pytest.mark.parametrize('form',['bitcode','wrapped'])
def test_native_compact_byte_literals(form,native_byte_reader,tmp_path):
    with font(tmp_path,imported_example(form,'byte-packed-literals'),optimize=True) as machine:
        assert machine.invoke(0)==(208,7,511)
        assert machine.invoke(1)==(208,99,511)


@pytest.mark.parametrize('form',['bitcode','wrapped'])
@pytest.mark.parametrize('model',['opaque','virtual'])
def test_native_byte_cast_instructions(form,model,native_byte_reader,tmp_path):
    with font(tmp_path,imported_example(form,'byte-bitcasts'),pointer_model=model,optimize=True) as machine:
        assert machine.invoke(208,0xd710)==(208,0xd710)


def test_symbolic_pointer_byte_literal_uses_direct_import(monkeypatch,tmp_path):
    monkeypatch.setenv('PATH',str(tmp_path))
    with font(tmp_path,imported_example('bitcode'),function='compute') as machine:
        assert machine.invoke(30)==42


@pytest.mark.skipif(llvm.llvm_version_info>=(23,),reason='newer bindings can read the native module')
@pytest.mark.parametrize('name',['byte-packed-literals','byte-bitcasts'])
def test_native_byte_bitcode_reports_missing_reader(name,monkeypatch,tmp_path):
    monkeypatch.setenv('PATH',str(tmp_path))
    with pytest.raises(LLVMError,match='requires LLVM 23-compatible llvm-dis on PATH'):
        compile_ir(imported_example('bitcode',name))
