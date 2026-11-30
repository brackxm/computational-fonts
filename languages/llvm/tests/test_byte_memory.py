# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""LLVM 23 byte loads and stores preserve raw memory through SSA."""

from struct import pack

import pytest

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, evaluate, font
from llvmfont.compiler import parse


def imported_example(form):
    example = HERE/'examples'/'byte-memory.ll'
    if form=='text': return example.read_text()
    data = example.with_suffix('.bc').read_bytes()
    if form=='wrapped': return pack('<IIIII',0x0b17c0de,0,24,len(data),0)+b'\0'*4+data
    if form=='roundtrip':
        with parse(data) as module:
            return module.as_bitcode()
    return data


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
