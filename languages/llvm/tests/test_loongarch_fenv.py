# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0

"""Raw LoongArch FCSR fields and their C environment ABI."""

import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_llvm import LLVMError, compile_ir, evaluate, font


FCSR = '''
declare i32 @llvm.loongarch.movfcsr2gr(i32 immarg)
declare void @llvm.loongarch.movgr2fcsr(i32 immarg, i32)
'''
GNU_LOONGARCH = 'target triple = "loongarch64-unknown-linux-gnu"\n'


@pytest.mark.parametrize('arch', ['loongarch32', 'loongarch64'])
def test_loongarch_fcsr_aliases(arch):
    source = f'target triple = "{arch}-unknown-elf"\n' + FCSR + '''
    define {i32,i32,i32,i32,i32} @compute(i32 %input, i32 %status, i32 %mode) {
      call void @llvm.loongarch.movgr2fcsr(i32 0, i32 %input)
      %before = call i32 @llvm.loongarch.movfcsr2gr(i32 0)
      call void @llvm.loongarch.movgr2fcsr(i32 2, i32 %status)
      call void @llvm.loongarch.movgr2fcsr(i32 3, i32 %mode)
      call void @llvm.loongarch.movgr2fcsr(i32 1, i32 256)
      %whole = call i32 @llvm.loongarch.movfcsr2gr(i32 0)
      %enables = call i32 @llvm.loongarch.movfcsr2gr(i32 1)
      %flags = call i32 @llvm.loongarch.movfcsr2gr(i32 2)
      %rounding = call i32 @llvm.loongarch.movfcsr2gr(i32 3)
      %r0 = insertvalue {i32,i32,i32,i32,i32} poison, i32 %before, 0
      %r1 = insertvalue {i32,i32,i32,i32,i32} %r0, i32 %whole, 1
      %r2 = insertvalue {i32,i32,i32,i32,i32} %r1, i32 %enables, 2
      %r3 = insertvalue {i32,i32,i32,i32,i32} %r2, i32 %flags, 3
      %r = insertvalue {i32,i32,i32,i32,i32} %r3, i32 %rounding, 4
      ret {i32,i32,i32,i32,i32} %r
    }'''
    program = compile_ir(bitcode(source),optimize=True)
    flags = 0x17120000
    for mode in range(4):
        rounding = mode<<8
        assert evaluate(program,(0xfff7ffe0,flags|0x31f,0xfffffcff|rounding)) == (
            (0x1f170300,flags|rounding,0,flags,rounding),set())


@pytest.mark.parametrize('target', ['x86_64-unknown-linux-gnu','loongarch64-unknown-linux-gnusf'])
def test_loongarch_fcsr_access_requires_hard_float_target(target):
    source = f'target triple = "{target}"\n' + FCSR + '''
    define i32 @compute() {
      %value = call i32 @llvm.loongarch.movfcsr2gr(i32 0)
      ret i32 %value
    }'''
    with pytest.raises(LLVMError,match='hard-float LoongArch target'):
        compile_ir(source)


@pytest.mark.parametrize('selector', [-1,4])
def test_loongarch_fcsr_checks_register_selector(selector):
    source = GNU_LOONGARCH + FCSR + f'''
    define i32 @compute() {{
      %value = call i32 @llvm.loongarch.movfcsr2gr(i32 {selector})
      ret i32 %value
    }}'''
    with pytest.raises(LLVMError,match='constant register from 0 to 3'):
        compile_ir(source)


@pytest.mark.parametrize('as_bitcode,pointer_model', [(False,'opaque'), (True,'virtual')])
def test_clang_loongarch_fenv_and_raw_snapshot_interoperate(as_bitcode, pointer_model, tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    source = '''
    typedef struct { unsigned int fcsr; } fenv_t;
    typedef unsigned int femode_t;
    extern int fegetenv(fenv_t *);
    extern int fesetenv(const fenv_t *);
    extern int feholdexcept(fenv_t *);
    extern int feupdateenv(const fenv_t *);
    extern int fegetmode(femode_t *);
    extern int fesetmode(const femode_t *);
    extern int fesetexcept(int);
    unsigned int compute(unsigned int initial, _Bool default_mode) {
        fenv_t input = {initial}, saved, held, merged;
        femode_t mode;
        int failed = fesetenv(&input);
        failed |= fegetenv(&saved);
        failed |= fegetmode(&mode);
        failed |= feholdexcept(&held);
        unsigned int status = __builtin_loongarch_movfcsr2gr(2);
        failed |= (mode != initial) | (saved.fcsr != initial) | (held.fcsr != initial);
        failed |= status != (initial & 0x1f000000);
        __builtin_loongarch_movgr2fcsr(3, 0x100);
        mode ^= 0x1f1f0000;
        failed |= fesetmode(default_mode ? (const femode_t *) -1L : &mode);
        failed |= __builtin_loongarch_movfcsr2gr(2) != status;
        failed |= __builtin_loongarch_movfcsr2gr(3) != (default_mode ? 0 : (initial & 0x300));
        failed |= fesetexcept(0x20000);
        failed |= feupdateenv(default_mode ? (const fenv_t *) -1L : &saved);
        failed |= fegetenv(&merged);
        return failed ? -1U : merged.fcsr;
    }'''
    result = subprocess.run([
        clang,'--target=loongarch64-unknown-linux-gnu','-mabi=lp64d',
        '-O1' if as_bitcode else '-O0','-x','c','-','-emit-llvm','-c' if as_bitcode else '-S','-o','-',
    ],input=source.encode(),capture_output=True)
    assert result.returncode==0, result.stderr.decode()
    with font(tmp_path,result.stdout,optimize=True,pointer_model=pointer_model) as machine:
        for mode in range(4):
            initial = 0x10040000 | (mode<<8)
            assert machine.invoke(initial,0)==(0x03070000 | (mode<<8))
            assert machine.invoke(initial,1)==0x03030000


@pytest.mark.parametrize('pointer_model', ['opaque','virtual'])
def test_loongarch_rejects_unmasked_traps_without_changing_fcsr(pointer_model):
    source = GNU_LOONGARCH + FCSR + '''
    declare i32 @fesetenv(ptr)
    define i32 @compute(i2 %mode) {
      call void @llvm.loongarch.movgr2fcsr(i32 0, i32 33620480)
      switch i2 %mode, label %read [
        i2 0, label %libc
        i2 1, label %full
        i2 2, label %enables
      ]
    libc:
      call i32 @fesetenv(ptr inttoptr (i64 -257 to ptr))
      br label %read
    full:
      call void @llvm.loongarch.movgr2fcsr(i32 0, i32 513)
      br label %read
    enables:
      call void @llvm.loongarch.movgr2fcsr(i32 1, i32 1)
      br label %read
    read:
      %value = call i32 @llvm.loongarch.movfcsr2gr(i32 0)
      ret i32 %value
    }'''
    program = compile_ir(source,pointer_model=pointer_model)
    for mode in range(4):
        traps = {'trap.unsupported_fp_control'} if mode<3 else set()
        assert evaluate(program,(mode,)) == ((33620480,),traps)


@pytest.mark.parametrize('behavior', ['strict','maytrap','ignore'])
def test_loongarch_fcsr_causes_track_constrained_operations_by_lane(behavior):
    source = GNU_LOONGARCH + FCSR + '''
    declare <4 x half> @llvm.experimental.constrained.fdiv.v4f16(<4 x half>,<4 x half>,metadata,metadata)
    declare half @llvm.experimental.constrained.rint.f16(half,metadata,metadata)
    define {i32,i32} @compute(i1 %execute) strictfp {
      call void @llvm.loongarch.movgr2fcsr(i32 2, i32 16842752)
      br i1 %execute, label %divide, label %read
    divide:
      %result = call <4 x half> @llvm.experimental.constrained.fdiv.v4f16(
          <4 x half> <half 1.0, half 0.0, half 1.0, half poison>,
          <4 x half> <half 0.0, half 0.0, half 2.0, half 0.0>,
          metadata !"round.tonearest", metadata !"fpexcept.BEHAVIOR") strictfp
      br label %read
    read:
      %after_divide = call i32 @llvm.loongarch.movfcsr2gr(i32 2)
      %exact = call half @llvm.experimental.constrained.rint.f16(half 2.0,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %after_exact = call i32 @llvm.loongarch.movfcsr2gr(i32 2)
      %r0 = insertvalue {i32,i32} poison, i32 %after_divide, 0
      %r = insertvalue {i32,i32} %r0, i32 %after_exact, 1
      ret {i32,i32} %r
    }'''
    program = compile_ir(bitcode(source.replace('BEHAVIOR',behavior)),optimize=True)
    assert evaluate(program,(0,)) == ((0x01010000,0x10000),set())
    expected = (0x01010000,0x10000) if behavior=='ignore' else (0x18190000,0x190000)
    assert evaluate(program,(1,)) == (expected,set())


def test_loongarch_set_clear_and_raise_have_distinct_cause_effects():
    source = GNU_LOONGARCH + FCSR + '''
    declare i32 @fesetexcept(i32)
    declare i32 @feclearexcept(i32)
    declare i32 @feraiseexcept(i32)
    define i32 @compute(i32 %clear, i32 %raise) {
      call void @llvm.loongarch.movgr2fcsr(i32 2, i32 268435456)
      call i32 @fesetexcept(i32 524288)
      call i32 @feclearexcept(i32 %clear)
      call i32 @feraiseexcept(i32 %raise)
      %value = call i32 @llvm.loongarch.movfcsr2gr(i32 2)
      ret i32 %value
    }'''
    program = compile_ir(source,optimize=True)
    assert evaluate(program,(0,0)) == ((0x10080000,),set())
    assert evaluate(program,(0x100000,0)) == ((0x80000,),set())
    assert evaluate(program,(0x80000,0x160000)) == ((0x03170000,),set())
    assert evaluate(program,(0,0x170000)) == ((0x011f0000,),set())


def test_loongarch_fcsr_combines_precision_cast_exception_checks():
    source = GNU_LOONGARCH + FCSR + '''
    declare half @llvm.experimental.constrained.fptrunc.f16.f32(float,metadata,metadata)
    define i32 @compute(i32 %input) strictfp {
      %value = bitcast i32 %input to float
      %half = call half @llvm.experimental.constrained.fptrunc.f16.f32(float %value,
          metadata !"round.tonearest", metadata !"fpexcept.strict") strictfp
      %status = call i32 @llvm.loongarch.movfcsr2gr(i32 2)
      ret i32 %status
    }'''
    program = compile_ir(bitcode(source),optimize=True)
    for value,expected in ((0x32800000,0x03030000), (0x7f800001,0x10100000), (0x3f800000,0)):
        assert evaluate(program,(value,)) == ((expected,),set())


def test_loongarch_fcsr_rounding_controls_constrained_arithmetic_and_resets():
    source = GNU_LOONGARCH + FCSR + '''
    declare half @llvm.experimental.constrained.rint.f16(half,metadata,metadata)
    declare void @llvm.reset.fpmode()
    declare void @llvm.reset.fpenv()
    define {i16,i32,i32} @compute(i32 %mode) strictfp {
      call void @llvm.loongarch.movgr2fcsr(i32 3, i32 %mode)
      %half = call half @llvm.experimental.constrained.rint.f16(half 0xH3E00,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %bits = bitcast half %half to i16
      call void @llvm.reset.fpmode()
      %status = call i32 @llvm.loongarch.movfcsr2gr(i32 0)
      call void @llvm.reset.fpenv()
      %cleared = call i32 @llvm.loongarch.movfcsr2gr(i32 0)
      %r0 = insertvalue {i16,i32,i32} poison, i16 %bits, 0
      %r1 = insertvalue {i16,i32,i32} %r0, i32 %status, 1
      %r = insertvalue {i16,i32,i32} %r1, i32 %cleared, 2
      ret {i16,i32,i32} %r
    }'''
    program = compile_ir(bitcode(source),optimize=True)
    for mode,expected in enumerate((0x4000,0x3c00,0x4000,0x3c00)):
        assert evaluate(program,(mode<<8,)) == ((expected,0x01010000,0),set())


@pytest.mark.parametrize('operation', ['fptosi','lrint'])
def test_loongarch_dynamic_denormal_proof_checks_cause_visibility(operation):
    rounding_parameter = ',metadata' if operation=='lrint' else ''
    rounding_operand = ',metadata !"round.towardzero"' if operation=='lrint' else ''
    source = GNU_LOONGARCH + FCSR + f'''
    declare i32 @fesetexcept(i32)
    declare i8 @llvm.experimental.constrained.{operation}.i8.f16(half{rounding_parameter},metadata)
    define {{i8,i32}} @compute(i16 %bits) strictfp "denormal-fp-math"="ieee,dynamic" {{
      call i32 @fesetexcept(i32 65536)
      %value = bitcast i16 %bits to half
      %integer = call i8 @llvm.experimental.constrained.{operation}.i8.f16(half %value{rounding_operand},
          metadata !"fpexcept.strict") strictfp
      %status = call i32 @llvm.loongarch.movfcsr2gr(i32 ALIAS)
      %r0 = insertvalue {{i8,i32}} poison, i8 %integer, 0
      %r = insertvalue {{i8,i32}} %r0, i32 %status, 1
      ret {{i8,i32}} %r
    }}'''
    with pytest.raises(LLVMError,match='dynamic input denormal mode is unsupported'):
        compile_ir(source.replace('ALIAS','2'))
    program = compile_ir(source.replace('ALIAS','3'),optimize=True)
    assert evaluate(program,(1,)) == ((0,0),set())
