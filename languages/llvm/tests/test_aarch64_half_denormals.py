# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0

"""AArch64 FPCR.FZ16 in constrained binary16 operations."""

import pytest

from test_arm_fp_registers import AARCH64_REGISTERS
from test_bits_hints import bitcode
from test_llvm import LLVMError, compile_ir, evaluate


FZ16 = 1 << 19
UPWARD = 1 << 22
DOWNWARD = 2 << 22
TARGET = 'target triple = "aarch64-unknown-linux-gnu"\n'
ATTRIBUTES = 'strictfp "target-features"="+fullfp16" "denormal-fp-math"="ieee,dynamic"'


def constrained_ir(signature, call, result='i32'):
    return TARGET + AARCH64_REGISTERS + signature + f'''
    declare void @llvm.set.fpmode.i32(i32)
    declare i32 @llvm.get.fpmode.i32()
    define {{{result},i32,i64}} @compute(i16 %bits,i32 %mode,i1 %write) {ATTRIBUTES} {{
      br i1 %write,label %set,label %execute
    set:
      call void @llvm.set.fpmode.i32(i32 %mode)
      br label %execute
    execute:
      %input = bitcast i16 %bits to half
      {call}
      %control = call i32 @llvm.get.fpmode.i32()
      %status = call i64 @llvm.aarch64.get.fpsr()
      %r0 = insertvalue {{{result},i32,i64}} poison,{result} %value,0
      %r1 = insertvalue {{{result},i32,i64}} %r0,i32 %control,1
      %r = insertvalue {{{result},i32,i64}} %r1,i64 %status,2
      ret {{{result},i32,i64}} %r
    }}
    '''


@pytest.mark.parametrize('op', ['fcmp','fcmps'])
def test_cmp_uses_current_fz16_and_preserves_invalid(op):
    name = f'llvm.experimental.constrained.{op}.f16'
    source = constrained_ir(f'declare i1 @{name}(half,half,metadata,metadata)', f'''
      %value = call i1 @{name}(half %input,half 0.0,metadata !"oeq",metadata !"fpexcept.strict") strictfp
    ''', 'i1')
    program = compile_ir(bitcode(source),optimize=True)
    for bits in (1,0x8001,0x3ff,0x83ff):
        assert evaluate(program,(bits,FZ16,0)) == ((0,0,0),set())
        assert evaluate(program,(bits,FZ16,1)) == ((1,FZ16,0),set())
    for mode in (0,FZ16):
        assert evaluate(program,(0x400,mode,1)) == ((0,mode,0),set())
        assert evaluate(program,(0x7c01,mode,1)) == ((0,mode,1),set())
        assert evaluate(program,(0x7e00,mode,1)) == ((0,mode,int(op=='fcmps')),set())

    # The binary32-specific attribute does not select half behavior.
    ieee = source.replace('"ieee,dynamic"', '"ieee" "denormal-fp-math-f32"="dynamic"')
    assert evaluate(compile_ir(ieee),(1,FZ16,1)) == ((0,FZ16,0),set())
    with pytest.raises(LLVMError,match='provably mode-independent'):
        compile_ir(source.replace('+fullfp16','+fullfp16,-fullfp16'))


@pytest.mark.parametrize('op', ['fptosi','fptoui'])
def test_integer_cast_fz16_suppresses_inexact_without_raising_input_denormal(op):
    name = f'llvm.experimental.constrained.{op}.i32.f16'
    source = constrained_ir(f'declare i32 @{name}(half,metadata)', f'''
      %value = call i32 @{name}(half %input,metadata !"fpexcept.strict") strictfp
    ''')
    program = compile_ir(source,optimize=True)
    for bits in (1,0x8001,0x3ff,0x83ff):
        assert evaluate(program,(bits,FZ16,0)) == ((0,0,16),set())
        assert evaluate(program,(bits,FZ16,1)) == ((0,FZ16,0),set())
    for mode in (0,FZ16):
        assert evaluate(program,(0x3e00,mode,1)) == ((1,mode,16),set())
        assert evaluate(program,(0x4000,mode,1)) == ((2,mode,0),set())


def test_fz16_drops_pointer_origin_only_when_the_input_flushes():
    source = TARGET + AARCH64_REGISTERS + '''
    declare i64 @llvm.experimental.constrained.fptoui.i64.f16(half,metadata)
    define i32 @compute(i32 %stored,i64 %mode,i1 %normal) ATTRIBUTES {
      %base = alloca i32
      store i32 %stored,ptr %base
      call void @llvm.aarch64.set.fpcr(i64 %mode)
      %low = ptrtoint ptr %base to i16
      %subnormal = or i16 %low,1
      %normal_bits = or i16 %subnormal,1024
      %bits = select i1 %normal,i16 %normal_bits,i16 %subnormal
      %input = bitcast i16 %bits to half
      %integer = call i64 @llvm.experimental.constrained.fptoui.i64.f16(
          half %input,metadata !"fpexcept.ignore") strictfp
      %address = add i64 %integer,4294967296
      %pointer = inttoptr i64 %address to ptr
      %value = load i32,ptr %pointer
      ret i32 %value
    }
    '''.replace('ATTRIBUTES',ATTRIBUTES)
    program = compile_ir(source,optimize=True,pointer_model='virtual')
    assert evaluate(program,(42,0,0)) == ((42,),set())
    assert evaluate(program,(42,FZ16,0))[1] == {'trap.invalid_memory'}
    assert evaluate(program,(42,FZ16,1)) == ((42,),set())


@pytest.mark.parametrize('op', ['rint','nearbyint','lrint'])
def test_integral_rounding_fz16_preserves_zero_sign_and_honors_rounding_state(op):
    integer = op=='lrint'
    name = f'llvm.experimental.constrained.{op}.{"i32." if integer else ""}f16'
    typ = 'i32' if integer else 'half'
    result = 'i32' if integer else 'i16'
    source = constrained_ir(f'declare {typ} @{name}(half,metadata,metadata)', f'''
      %rounded = call {typ} @{name}(
          half %input,metadata !"round.dynamic",metadata !"fpexcept.strict") strictfp
      %value = bitcast {typ} %rounded to {result}
    ''',result)
    program = compile_ir(bitcode(source),optimize=True)
    flags = 0 if op=='nearbyint' else 16
    for bits,direction,rounded,zero in (
            (1,UPWARD,1 if integer else 0x3c00,0),
            (0x8001,DOWNWARD,0xffffffff if integer else 0xbc00,0 if integer else 0x8000)):
        assert evaluate(program,(bits,direction,1)) == ((rounded,direction,flags),set())
        assert evaluate(program,(bits,direction|FZ16,1)) == ((zero,direction|FZ16,0),set())
    for mode in (UPWARD,UPWARD|FZ16):
        assert evaluate(program,(0x400,mode,1)) == ((1 if integer else 0x3c00,mode,flags),set())


def test_vector_fz16_keeps_exceptions_from_defined_lanes():
    source = TARGET + AARCH64_REGISTERS + '''
    declare <2 x i1> @llvm.experimental.constrained.fcmp.v2f16(<2 x half>,<2 x half>,metadata,metadata)
    define {i1,i64} @compute(i64 %mode,i1 %defined) ATTRIBUTES {
      call void @llvm.aarch64.set.fpcr(i64 %mode)
      %other = select i1 %defined,half 0xH7C01,half poison
      %input = insertelement <2 x half> <half 0xH0001,half poison>,half %other,i32 1
      %cmp = call <2 x i1> @llvm.experimental.constrained.fcmp.v2f16(
          <2 x half> %input,<2 x half> zeroinitializer,metadata !"oeq",metadata !"fpexcept.strict") strictfp
      %first = extractelement <2 x i1> %cmp,i32 0
      %status = call i64 @llvm.aarch64.get.fpsr()
      %r0 = insertvalue {i1,i64} poison,i1 %first,0
      %r = insertvalue {i1,i64} %r0,i64 %status,1
      ret {i1,i64} %r
    }
    '''.replace('ATTRIBUTES',ATTRIBUTES)
    program = compile_ir(bitcode(source),optimize=True)
    for mode in (0,FZ16):
        for defined in (0,1):
            assert evaluate(program,(mode,defined)) == ((int(bool(mode)),defined),set())


def test_fz16_round_trips_through_register_and_environment_resets():
    source = TARGET + AARCH64_REGISTERS + '''
    declare void @llvm.reset.fpmode()
    declare void @llvm.reset.fpenv()
    define {i64,i64,i64,i64} @compute(i64 %control) ATTRIBUTES {
      call void @llvm.aarch64.set.fpcr(i64 %control)
      call void @llvm.aarch64.set.fpsr(i64 16)
      %written = call i64 @llvm.aarch64.get.fpcr()
      call void @llvm.reset.fpenv()
      %default = call i64 @llvm.aarch64.get.fpcr()
      %status = call i64 @llvm.aarch64.get.fpsr()
      call void @llvm.reset.fpmode()
      %cleared = call i64 @llvm.aarch64.get.fpcr()
      %r0 = insertvalue {i64,i64,i64,i64} poison,i64 %written,0
      %r1 = insertvalue {i64,i64,i64,i64} %r0,i64 %default,1
      %r2 = insertvalue {i64,i64,i64,i64} %r1,i64 %status,2
      %r = insertvalue {i64,i64,i64,i64} %r2,i64 %cleared,3
      ret {i64,i64,i64,i64} %r
    }
    '''.replace('ATTRIBUTES',ATTRIBUTES)
    program = compile_ir(source,optimize=True)
    assert evaluate(program,(FZ16|DOWNWARD,)) == ((FZ16|DOWNWARD,FZ16,0,0),set())
    baseline = compile_ir(source.replace('+fullfp16','+fullfp16,-fp-armv8'))
    assert evaluate(baseline,(FZ16,)) == ((0,0,0,0),{'trap.unsupported_fp_control'})
