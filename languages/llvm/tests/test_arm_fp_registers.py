# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0

"""Arm hardware floating-point register and environment intrinsics."""

import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_llvm import LLVMError, compile_ir, evaluate, font


AARCH64_REGISTERS = '''
declare i64 @llvm.aarch64.get.fpcr()
declare void @llvm.aarch64.set.fpcr(i64)
declare i64 @llvm.aarch64.get.fpsr()
declare void @llvm.aarch64.set.fpsr(i64)
'''
ARM_REGISTERS = '''
declare i32 @llvm.arm.get.fpscr()
declare void @llvm.arm.set.fpscr(i32)
'''


@pytest.mark.parametrize('arch', ['aarch64','aarch64_be'])
def test_aarch64_environment_intrinsics_share_registers_and_dynamic_rounding(arch):
    source = f'target triple = "{arch}-unknown-linux-gnu"\n' + AARCH64_REGISTERS + '''
    declare i64 @llvm.get.fpenv.i64()
    declare void @llvm.set.fpenv.i64(i64)
    declare i32 @llvm.get.fpmode.i32()
    declare void @llvm.set.fpmode.i32(i32)
    declare half @llvm.experimental.constrained.rint.f16(half, metadata, metadata)
    define {i64,i64,i64,i32,i16,i64} @compute(i64 %snapshot, i32 %mode) strictfp {
      call void @llvm.set.fpenv.i64(i64 %snapshot)
      %before = call i64 @llvm.get.fpenv.i64()
      %fpcr = call i64 @llvm.aarch64.get.fpcr()
      %fpsr = call i64 @llvm.aarch64.get.fpsr()
      %fpmode = call i32 @llvm.get.fpmode.i32()
      call void @llvm.set.fpmode.i32(i32 %mode)
      %half = call half @llvm.experimental.constrained.rint.f16(half 0xH3E00,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %bits = bitcast half %half to i16
      %after = call i64 @llvm.get.fpenv.i64()
      %r0 = insertvalue {i64,i64,i64,i32,i16,i64} poison,i64 %before,0
      %r1 = insertvalue {i64,i64,i64,i32,i16,i64} %r0,i64 %fpcr,1
      %r2 = insertvalue {i64,i64,i64,i32,i16,i64} %r1,i64 %fpsr,2
      %r3 = insertvalue {i64,i64,i64,i32,i16,i64} %r2,i32 %fpmode,3
      %r4 = insertvalue {i64,i64,i64,i32,i16,i64} %r3,i16 %bits,4
      %r = insertvalue {i64,i64,i64,i32,i16,i64} %r4,i64 %after,5
      ret {i64,i64,i64,i32,i16,i64} %r
    }'''

    def pack(control, status):
        if arch=='aarch64_be': return (control<<32)|status
        return control|(status<<32)

    program = compile_ir(bitcode(source),optimize=True)
    control,status = 0x00630000,0xa8000089
    for mode,rounded in enumerate((0x4000,0x4000,0x3c00,0x3c00)):
        snapshot = pack(control|0x1f00,status|0x400)
        mode_bits = mode<<22
        expected = (pack(control,status),control,status,control,rounded,pack(mode_bits,status|16))
        assert evaluate(program,(snapshot,mode_bits)) == (expected,set())


@pytest.mark.parametrize('target', ['armv7-unknown-linux-gnueabihf','thumbebv7-unknown-linux-gnueabihf'])
def test_arm_fpscr_intrinsics_write_nzcv_and_reset_environment(target):
    source = f'target triple = "{target}"\n' + ARM_REGISTERS + '''
    declare i32 @llvm.get.fpenv.i32()
    declare void @llvm.set.fpenv.i32(i32)
    declare i32 @llvm.get.fpmode.i32()
    declare void @llvm.set.fpmode.i32(i32)
    declare void @llvm.reset.fpenv()
    declare void @llvm.reset.fpmode()
    define {i32,i32,i32,i32,i32} @compute(i32 %initial, i32 %nzcv, i32 %mode) {
      call void @llvm.arm.set.fpscr(i32 %initial)
      %raw = call i32 @llvm.get.fpenv.i32()
      call void @llvm.set.fpenv.i32(i32 %nzcv)
      %env = call i32 @llvm.arm.get.fpscr()
      call void @llvm.set.fpmode.i32(i32 %mode)
      %current = call i32 @llvm.get.fpmode.i32()
      call void @llvm.reset.fpmode()
      %status = call i32 @llvm.arm.get.fpscr()
      call void @llvm.reset.fpenv()
      %cleared = call i32 @llvm.arm.get.fpscr()
      %r0 = insertvalue {i32,i32,i32,i32,i32} poison,i32 %raw,0
      %r1 = insertvalue {i32,i32,i32,i32,i32} %r0,i32 %env,1
      %r2 = insertvalue {i32,i32,i32,i32,i32} %r1,i32 %current,2
      %r3 = insertvalue {i32,i32,i32,i32,i32} %r2,i32 %status,3
      %r = insertvalue {i32,i32,i32,i32,i32} %r3,i32 %cleared,4
      ret {i32,i32,i32,i32,i32} %r
    }'''
    program = compile_ir(bitcode(source),optimize=True)
    assert evaluate(program,(0xa0000000,0x50000000,0xf8401f9f)) == (
        (0xa0000000,0x50000000,0x50400000,0x50000000,0),set())
    assert evaluate(program,(0xa8800089,0x50000089,0xf8c0009f)) == (
        (0xa8800089,0x50000089,0x50c00089,0x50000089,0),set())


@pytest.mark.parametrize('arch,as_bitcode', [('aarch64',False),('aarch64_be',True)])
def test_clang_aarch64_named_fp_registers_interoperate_with_glibc(arch, as_bitcode, tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    source = '''
    typedef struct { unsigned int fpcr, fpsr; } fenv_t;
    extern int fegetenv(fenv_t *);
    extern int fesetenv(const fenv_t *);
    unsigned long long compute(unsigned long long control, unsigned long long status) {
        __builtin_arm_wsr64("3:3:4:4:0", control);
        __builtin_arm_wsr64("FPSR", status);
        fenv_t saved;
        if (fegetenv(&saved)) return 0;
        unsigned long long fpcr = __builtin_arm_rsr64("FPCR");
        unsigned long long fpsr = __builtin_arm_rsr64("S3_3_C4_C4_1");
        if ((saved.fpcr != fpcr) | (saved.fpsr != fpsr)) return 0;
        saved.fpcr ^= 0x400000;
        saved.fpsr ^= 0x10;
        if (fesetenv(&saved)) return 0;
        return (__builtin_arm_rsr64("fpsr") << 32) | __builtin_arm_rsr64("fpcr");
    }'''
    result = subprocess.run([
        clang,f'--target={arch}-unknown-linux-gnu','-O1' if as_bitcode else '-O0',
        '-x','c','-','-emit-llvm','-c' if as_bitcode else '-S','-o','-',
    ],input=source.encode(),capture_output=True)
    assert result.returncode==0, result.stderr.decode()
    with font(tmp_path,result.stdout,optimize=True,pointer_model='virtual' if as_bitcode else 'opaque') as machine:
        control,status = 0x230000,0xa8000089
        expected = ((status|16)<<32)|(control|0x400000)
        assert machine.invoke(control|0x1f00|(1<<60),status|0x400|(1<<55)) == expected


def test_clang_thumb_fpscr_builtins_interoperate_with_glibc(tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    source = '''
    typedef struct { unsigned int fpscr; } fenv_t;
    extern int fegetenv(fenv_t *);
    extern int fesetenv(const fenv_t *);
    unsigned int compute(unsigned int control, unsigned int changed) {
        __builtin_arm_set_fpscr(control);
        fenv_t saved;
        int failed = fegetenv(&saved);
        fenv_t request = {changed};
        failed |= fesetenv(&request);
        unsigned int after = __builtin_arm_get_fpscr();
        return failed ? 0 : saved.fpscr ^ after;
    }'''
    result = subprocess.run([
        clang,'--target=thumbv7-unknown-linux-gnueabihf','-mfpu=vfpv3','-O1',
        '-x','c','-','-emit-llvm','-c','-o','-',
    ],input=source.encode(),capture_output=True)
    assert result.returncode==0, result.stderr.decode()
    with font(tmp_path,result.stdout,optimize=True) as machine:
        assert machine.invoke(0xa0000000,0x50000000)==0
        assert machine.invoke(0xa0000000,0x50000001)==0xf0000001


@pytest.mark.parametrize('selector,allowed', [('fpcr',True),('3:3:4:4:1',True),('tpidr_el0',False)])
def test_aarch64_nonvolatile_register_intrinsic_checks_selector(selector, allowed):
    source = '''target triple = "aarch64-unknown-elf"
    declare i64 @llvm.read_register.i64(metadata)
    define i64 @compute() {
      %value = call i64 @llvm.read_register.i64(metadata !0)
      ret i64 %value
    }
    !0 = !{!"REGISTER"}
    '''.replace('REGISTER',selector)
    if not allowed:
        with pytest.raises(LLVMError,match='requires FPCR or FPSR metadata'):
            compile_ir(source)
    else:
        assert evaluate(compile_ir(source),()) == ((0,),set())


def test_aarch64_direct_register_writes_check_control_and_poison_on_executed_paths():
    source = 'target triple = "aarch64-unknown-elf"\n' + AARCH64_REGISTERS + '''
    define {i64,i64} @compute(i64 %next, i1 %write_control, i1 %bad_status) {
      call void @llvm.aarch64.set.fpcr(i64 4194304)
      call void @llvm.aarch64.set.fpsr(i64 134217736)
      br i1 %write_control, label %write, label %read
    write:
      call void @llvm.aarch64.set.fpcr(i64 %next)
      %status = select i1 %bad_status, i64 poison, i64 1
      call void @llvm.aarch64.set.fpsr(i64 %status)
      br label %read
    read:
      %fpcr = call i64 @llvm.aarch64.get.fpcr()
      %fpsr = call i64 @llvm.aarch64.get.fpsr()
      %r0 = insertvalue {i64,i64} poison,i64 %fpcr,0
      %r = insertvalue {i64,i64} %r0,i64 %fpsr,1
      ret {i64,i64} %r
    }'''
    program = compile_ir(bitcode(source),optimize=True)
    assert evaluate(program,(1<<24,0,1)) == ((0x400000,0x08000008),set())
    assert evaluate(program,(1<<24,1,0)) == ((0x400000,1),{'trap.unsupported_fp_control'})
    assert evaluate(program,(0x800000,1,1)) == ((0x800000,0x08000008),{'trap.undefined_behavior'})
    assert evaluate(program,(0x800000|0x1f00|(1<<40),1,0)) == ((0x800000,1),set())


@pytest.mark.parametrize('target,intrinsic,width,error', [
    ('armv7-unknown-linux-gnueabihf','get.fpenv.i64',64,'requires i32 for fpenv'),
    ('aarch64-unknown-linux-gnu','get.fpenv.i32',32,'requires i64 for fpenv'),
    ('aarch64-unknown-linux-gnu','get.fpmode.i64',64,'requires i32 for fpmode'),
    ('x86_64-unknown-linux-gnu','aarch64.get.fpsr',64,'matching Arm or AArch64 target'),
])
def test_arm_register_intrinsics_validate_target_and_snapshot_width(target, intrinsic, width, error):
    source = f'''target triple = "{target}"
    declare i{width} @llvm.{intrinsic}()
    define i{width} @compute() {{
      %value = call i{width} @llvm.{intrinsic}()
      ret i{width} %value
    }}'''
    with pytest.raises(LLVMError,match=error):
        compile_ir(source)
