# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0

"""LLVM 23 vector integer RMWs and elementwise exchanges."""

from struct import pack

import pytest

from test_atomics import OPS, replacement
from test_llvm import HERE, LLVMError, compile_ir, evaluate, font
from llvmfont.compiler import parse


def numeric_rmw(operation, *, elementwise=False):
    modifier = 'elementwise ' if elementwise else ''
    alignment = 1 if elementwise else 4
    return f'''
    @cell = global <4 x i8> zeroinitializer, align 4
    define {{<4 x i8>,<4 x i8>}} @compute(<4 x i8> %old, <4 x i8> %operand) {{
      store <4 x i8> %old, ptr @cell, align 4
      %prior = atomicrmw volatile {modifier}{operation} ptr @cell,
          <4 x i8> %operand syncscope("singlethread") acq_rel, align {alignment}
      %now = load <4 x i8>, ptr @cell, align 4
      %pair = insertvalue {{<4 x i8>,<4 x i8>}} poison, <4 x i8> %prior, 0
      %out = insertvalue {{<4 x i8>,<4 x i8>}} %pair, <4 x i8> %now, 1
      ret {{<4 x i8>,<4 x i8>}} %out
    }}
    '''


@pytest.mark.parametrize('operation',OPS[1:])
@pytest.mark.parametrize('elementwise',[False,True])
def test_vector_integer_updates_apply_the_scalar_rule_per_lane(operation,elementwise):
    program = compile_ir(numeric_rmw(operation,elementwise=elementwise),optimize=True)
    for left,right in (((0,0x7f,0x80,0xff),(1,0xff,0x7f,2)),
                       ((0xff,0,7,5),(0xff,0,5,7))):
        result = tuple(replacement(operation,a,b,8) for a,b in zip(left,right))
        assert evaluate(program,left+right) == (left+result,set())
    assert program.metadata['atomic_memory_model']=='single-thread-per-shape'


@pytest.mark.parametrize('extension',['ll','bc','wrapped'])
def test_actual_llvm23_integer_vector_bitcode_and_text(extension):
    path = HERE/'examples'/f'vector-atomic-rmw.{"bc" if extension=="wrapped" else extension}'
    source = path.read_bytes()
    if extension=='wrapped':
        source = pack('<5I',0x0b17c0de,0,20,len(source),0)+source
    program = compile_ir(source,function='integer_update')
    assert evaluate(program,(6,2)) == ((0xffffffff,7,5,9),set())
    assert evaluate(program,(1,0xffffffff)) == ((0xffffffff,7,0,6),set())


@pytest.mark.parametrize('extension',['ll','bc'])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_elementwise_exchange_preserves_data_and_function_pointers(tmp_path,extension,pointer_model):
    source = HERE/'examples'/f'vector-atomic-rmw.{extension}'
    with font(tmp_path,source,function='pointer_exchange',pointer_model=pointer_model,optimize=True) as machine:
        assert machine.invoke(0)==(3,9,4,10)
        assert machine.invoke(1)==(3,9,4,8)


def test_elementwise_exchange_is_bitwise_for_float_lanes():
    source = '''
    @cell = global <2 x half> <half 0xH7c01,half 0xH8000>, align 4
    define {<2 x i16>,<2 x i16>} @compute(<2 x i16> %input) strictfp {
      %value = bitcast <2 x i16> %input to <2 x half>
      %prior = atomicrmw elementwise xchg ptr @cell, <2 x half> %value monotonic, align 2
      %now = load <2 x half>, ptr @cell, align 2
      %old_bits = bitcast <2 x half> %prior to <2 x i16>
      %new_bits = bitcast <2 x half> %now to <2 x i16>
      %pair = insertvalue {<2 x i16>,<2 x i16>} poison, <2 x i16> %old_bits, 0
      %out = insertvalue {<2 x i16>,<2 x i16>} %pair, <2 x i16> %new_bits, 1
      ret {<2 x i16>,<2 x i16>} %out
    }
    '''
    with parse(source) as module:
        persisted = module.as_bitcode()
    program = compile_ir(persisted,optimize=True)
    assert evaluate(program,(0xfc42,0)) == ((0x7c01,0x8000,0xfc42,0),set())


@pytest.mark.parametrize('extension',['ll','bc'])
def test_bfloat_elementwise_exchange_preserves_raw_bits_at_lane_alignment(tmp_path,extension):
    fixture = HERE/'examples'/f'vector-atomic-rmw.{extension}'
    with font(tmp_path,fixture,function='bfloat_exchange',optimize=True) as machine:
        assert machine.invoke(0x7f81,1)==(0xff81,0x8000,0x7f81,1)
        assert machine.invoke(0,0xffc5)==(0xff81,0x8000,0,0xffc5)


def test_whole_vector_rmw_keeps_packed_integer_lanes():
    source = '''
    @cell = global i8 119, align 1
    define {i8,i8} @compute(i8 %operand) {
      %lanes = bitcast i8 %operand to <8 x i1>
      %prior = atomicrmw add ptr @cell, <8 x i1> %lanes monotonic
      %old = bitcast <8 x i1> %prior to i8
      %now = load i8, ptr @cell, align 1
      %pair = insertvalue {i8,i8} poison, i8 %old, 0
      %out = insertvalue {i8,i8} %pair, i8 %now, 1
      ret {i8,i8} %out
    }
    '''
    program = compile_ir(source)
    assert evaluate(program,(0xd5,)) == ((0x77,0xa2),set())


def test_text_import_handles_nested_constant_operands_and_leading_zeros():
    source = '''
    @cells = global [2 x <2 x i32>] zeroinitializer, align 8
    define <2 x i32> @compute() {
      %old = atomicrmw add ptr getelementptr ([2 x <2 x i32>], ptr @cells, i32 0, i32 1),
          <02 x i032> <i32 5, i32 9> ; commas in both operands
          acq_rel, align 08
      %now = load <2 x i32>, ptr getelementptr ([2 x <2 x i32>], ptr @cells, i32 0, i32 1), align 8
      ret <2 x i32> %now
    }
    '''
    assert evaluate(compile_ir(source),()) == ((5,9),set())


def test_elementwise_rmw_checks_bounds_poison_and_alignment_when_executed():
    source = '''
    @cell = global [5 x i16] zeroinitializer, align 8
    define i16 @compute(i64 %offset, i1 %run, i1 %bad_value) {
      br i1 %run, label %update, label %skip
    update:
      %p = getelementptr i8, ptr @cell, i64 %offset
      %lane = select i1 %bad_value, i16 poison, i16 9
      %operand = insertelement <2 x i16> <i16 4,i16 poison>, i16 %lane, i32 1
      %prior = atomicrmw elementwise xor ptr %p, <2 x i16> %operand acquire, align 2
      %after = load i16, ptr %p, align 2
      ret i16 %after
    skip:
      ret i16 23
    }
    '''
    program = compile_ir(source)
    assert evaluate(program,(2,1,0)) == ((4,),set())
    assert evaluate(program,(1,0,1)) == ((23,),set())
    assert evaluate(program,(1,1,0))[1] == {'trap.invalid_memory'}
    assert evaluate(program,(8,1,0))[1] == {'trap.invalid_memory'}
    assert evaluate(program,(2,1,1))[1] == {'trap.unsupported_poison_atomic'}


@pytest.mark.parametrize('source,reason', [
    (numeric_rmw('xchg'),'requires elementwise atomicrmw|must be an integer'),
    (numeric_rmw('add',elementwise=True).replace('acq_rel','seq_cst'),
     'cannot use seq_cst|cannot be sequentially consistent'),
    (numeric_rmw('add').replace('acq_rel, align 4','acq_rel, align 2'),'natural alignment'),
    (numeric_rmw('add').replace('acq_rel, align 4','acq_rel, align 3'),'alignment'),
    (numeric_rmw('add').replace('singlethread','workgroup'),'only default and singlethread'),
])
def test_vector_rmw_rejects_invalid_modifiers(source,reason):
    with pytest.raises(LLVMError,match=reason):
        compile_ir(source)
