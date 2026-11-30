# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0

"""LLVM 23 fast-math flags on integer-to-floating-point instructions."""

from pathlib import Path
from struct import pack

import pytest

from test_llvm import LLVMError, WasmTrap, compile_ir, evaluate, font


EXAMPLES = Path(__file__).resolve().parents[1]/'examples'


@pytest.fixture(params=('ll','bc','wrapped'))
def cast_source(request):
    extension = 'bc' if request.param=='wrapped' else request.param
    source = (EXAMPLES/f'integer-fp-fast-math.{extension}').read_bytes()
    if request.param=='wrapped':
        source = pack('<5I',0x0b17c0de,0,20,len(source),0)+source
    return source


def test_ninf_checks_both_signs_at_the_rounding_boundary(cast_source,tmp_path):
    with font(tmp_path,cast_source,function='signed_half',optimize=True) as machine:
        assert machine.invoke(65519)==0x7bff
        assert machine.invoke(-65519)==0xfbff
        for value in (65520,-65520,2**31-1,-2**31):
            with pytest.raises(WasmTrap,match='poison_result'):
                machine.invoke(value)


def test_unsigned_flags_compose_with_nneg_and_apply_to_the_result(cast_source):
    program = compile_ir(cast_source,function='unsigned_half',optimize=True)
    # The integer resembles a NaN payload but converts to a finite half.
    assert evaluate(program,(0x7e00,)) == ((0x77e0,),set())
    assert evaluate(program,(0x8000,))[1] == {'trap.poison_result'}


def test_fast_checks_the_rounded_result_independently_per_lane(cast_source):
    program = compile_ir(cast_source,function='vector_half',optimize=True)
    assert evaluate(program,(65519,65520)) == ((0x7bff,0),set())
    assert evaluate(program,(65536,65504)) == ((0,0x7bff),set())


def test_cast_flags_stay_on_the_matching_instruction():
    source = '''
    define {i16,i16} @compute(i32 %input, i32 %second) {
      br label %sitofp
    sitofp:
      %unflagged = sitofp i32 %input to half
      %flagged = sitofp ninf ; uitofp nneg i32 %unrelated
          nsz i32 %second to half
      %a = bitcast half %unflagged to i16
      %b = bitcast half %flagged to i16
      %defined = freeze i16 %b
      %r0 = insertvalue {i16,i16} poison,i16 %a,0
      %r = insertvalue {i16,i16} %r0,i16 %defined,1
      ret {i16,i16} %r
    }
    '''
    program = compile_ir(source)
    assert evaluate(program,(65520,65520)) == ((0x7c00,0),set())
    assert evaluate(program,(65520,65519)) == ((0x7c00,0x7bff),set())


def test_unsigned_i128_to_binary32_poison_includes_rounding_overflow():
    source = '''
    define i32 @compute(i128 %input) {
      %value = uitofp ninf i128 %input to float
      %bits = bitcast float %value to i32
      ret i32 %bits
    }
    '''
    program = compile_ir(source)
    # The i128 entry accepts its low and high 64-bit words separately.
    high = (1<<64)-(1<<39)
    low_mask = (1<<64)-1
    assert evaluate(program,(low_mask,high-1)) == ((0x7f7fffff,),set())
    assert evaluate(program,(0,high))[1] == {'trap.poison_result'}
    assert evaluate(program,(low_mask,low_mask))[1] == {'trap.poison_result'}


def test_rewrite_only_flags_keep_the_binary64_conversion():
    source = '''
    define i64 @compute(i128 %input) {
      %value = sitofp reassoc arcp contract afn i128 %input to double
      %bits = bitcast double %value to i64
      ret i64 %bits
    }
    '''
    program = compile_ir(source)
    assert evaluate(program,(0,0)) == ((0,),set())
    assert evaluate(program,(0,1<<63)) == ((0xc7e0000000000000,),set())


def test_scalable_cast_uses_the_same_lane_poison_rules():
    source = '''
    define i16 @compute(<vscale x 1 x i32> %input, i1 %lane) vscale_range(2) {
      %value = sitofp ninf <vscale x 1 x i32> %input to <vscale x 1 x half>
      %bits = bitcast <vscale x 1 x half> %value to <vscale x 1 x i16>
      %selected = extractelement <vscale x 1 x i16> %bits,i1 %lane
      ret i16 %selected
    }
    '''
    program = compile_ir(source)
    assert evaluate(program,(65504,65520,0)) == ((0x7bff,),set())
    assert evaluate(program,(65504,65520,1))[1] == {'trap.poison_result'}


@pytest.mark.parametrize('operation,reason', [
    ('uitofp nneg ninf i32 %x to float','parsing/verification'),
    ('uitofp unknown i32 %x to float','parsing/verification'),
    ('uitofp i32 %x to float, !fontcircuit.fp.cast.flags !{!"unknown"}','compatibility flags'),
    ('uitofp ninf i32 %x to float, !fontcircuit.fp.cast.flags !{!"nsz"}','compatibility metadata|conflicting'),
])
def test_invalid_flag_syntax_and_compatibility_metadata_are_rejected(operation,reason):
    source = f'define float @compute(i32 %x) {{ %f = {operation}\n ret float %f }}'
    with pytest.raises(LLVMError,match=reason):
        compile_ir(source,float_entry=True)
