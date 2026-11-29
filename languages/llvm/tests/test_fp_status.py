# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Observable IEEE exception flags in LLVM and the C floating-point environment."""

import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_floating_integer import float_bits
from test_llvm import LLVMError, compile_ir, evaluate, font
from test_vectors import native_vector


GNU_X86 = 'target triple = "x86_64-unknown-linux-gnu"\n'
TEST_FLAGS = 'declare i32 @fetestexcept(i32)\n'


@pytest.mark.parametrize('arch,flags,width,extra_inexact', [
    ('i686', (1, 4, 8, 16, 32), 16, False),
    ('x86_64', (1, 4, 8, 16, 32), 16, False),
    ('aarch64', (1, 2, 4, 8, 16), 32, True),
    ('armv7', (1, 2, 4, 8, 16), 32, True),
    ('riscv32', (16, 8, 4, 2, 1), 32, False),
    ('riscv64', (16, 8, 4, 2, 1), 32, False),
    ('loongarch64', (0x100000, 0x80000, 0x40000, 0x20000, 0x10000), 32, True),
])
def test_glibc_status_masks_save_restore_and_reset(arch, flags, width, extra_inexact):
    extend = 'zext' if width == 16 else 'bitcast'
    all_flags = sum(flags)
    abi = 'gnueabihf' if arch == 'armv7' else 'gnu'
    attributes = '"target-features"="+sse"' if arch == 'i686' else ''
    source = f'''
    target triple = "{arch}-unknown-linux-{abi}"
    declare i32 @fetestexcept(i32)
    declare i32 @feclearexcept(i32)
    declare i32 @feraiseexcept(i32)
    declare i32 @fesetexcept(i32)
    declare i32 @fegetexceptflag(ptr,i32)
    declare i32 @fesetexceptflag(ptr,i32)
    declare i32 @fetestexceptflag(ptr,i32)
    declare void @llvm.reset.fpmode()
    declare void @llvm.reset.fpenv()
    define {{i32,i32,i32,i32,i32,i32}} @compute(i32 %request,i32 %mask,i1 %reset_all) {attributes} {{
      %snapshot = alloca i{width},align {width // 8}
      call i32 @feraiseexcept(i32 %request)
      %raised = call i32 @fetestexcept(i32 -1)
      call i32 @fegetexceptflag(ptr %snapshot,i32 %mask)
      %saved = call i32 @fetestexceptflag(ptr %snapshot,i32 -1)
      %raw = load i{width},ptr %snapshot
      %encoded = {extend} i{width} %raw to i32
      call i32 @fesetexcept(i32 -1)
      call i32 @fesetexceptflag(ptr %snapshot,i32 %mask)
      %restored = call i32 @fetestexcept(i32 -1)
      call i32 @feclearexcept(i32 -1)
      call i32 @fesetexcept(i32 %request)
      %set = call i32 @fetestexcept(i32 -1)
      br i1 %reset_all,label %reset_status,label %reset_control
    reset_status:
      call void @llvm.reset.fpenv()
      br label %read
    reset_control:
      call void @llvm.reset.fpmode()
      br label %read
    read:
      %after = call i32 @fetestexcept(i32 -1)
      %r0 = insertvalue {{i32,i32,i32,i32,i32,i32}} poison,i32 %raised,0
      %r1 = insertvalue {{i32,i32,i32,i32,i32,i32}} %r0,i32 %saved,1
      %r2 = insertvalue {{i32,i32,i32,i32,i32,i32}} %r1,i32 %encoded,2
      %r3 = insertvalue {{i32,i32,i32,i32,i32,i32}} %r2,i32 %restored,3
      %r4 = insertvalue {{i32,i32,i32,i32,i32,i32}} %r3,i32 %set,4
      %r = insertvalue {{i32,i32,i32,i32,i32,i32}} %r4,i32 %after,5
      ret {{i32,i32,i32,i32,i32,i32}} %r
    }}
    '''
    program = compile_ir(bitcode(source), optimize=True)
    assert program.metadata['floating_exception_status'] == 'ieee-sticky-masked-v1'
    overflow, underflow, inexact = flags[2:]
    for combination in range(32):
        mask = flags[0] | overflow | inexact
        requested = sum(flag for bit, flag in enumerate(flags) if combination >> bit & 1)
        raised = requested | (inexact if extra_inexact and requested & (overflow | underflow) else 0)
        saved = raised & mask
        for reset in (0, 1):
            expected = (raised, saved, saved, (all_flags & ~mask) | saved, requested, 0 if reset else requested)
            assert evaluate(program, (requested | (1 << 30), mask, reset)) == (expected, set())


@pytest.mark.parametrize('width,abi', [(32,'ilp32d'), (64,'lp64d')])
@pytest.mark.parametrize('as_bitcode', [False,True])
@pytest.mark.parametrize('pointer_model', ['opaque','virtual'])
def test_clang_riscv_environment_save_hold_update_and_restore(width, abi, as_bitcode, pointer_model, tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    # These declarations match the RISC-V glibc ABI without a cross sysroot.
    source = '''
    #pragma STDC FENV_ACCESS ON
    typedef unsigned int fenv_t;
    typedef unsigned int femode_t;
    extern int fegetenv(fenv_t *);
    extern int fesetenv(const fenv_t *);
    extern int feholdexcept(fenv_t *);
    extern int feupdateenv(const fenv_t *);
    extern int fegetmode(femode_t *);
    extern int fesetmode(const femode_t *);
    extern int fetestexcept(int);
    extern int feraiseexcept(int);
    unsigned int compute(fenv_t raw, _Bool use_default) {
        fenv_t saved, held, after_mode, merged, restored;
        femode_t mode;
        const fenv_t *default_env = (const fenv_t *) -1L;
        const femode_t *default_mode = (const femode_t *) -1L;
        if (fesetenv(&raw) || fegetenv(&saved) || fegetmode(&mode) ||
                feholdexcept(&held) || fetestexcept(31) || mode != saved || held != saved)
            return 0xffffffffu;
        feraiseexcept(4);
        fesetmode(use_default ? default_mode : &mode);
        fegetenv(&after_mode);
        feupdateenv(use_default ? default_env : &saved);
        fegetenv(&merged);
        fesetenv(use_default ? default_env : &held);
        fegetenv(&restored);
        return saved | (after_mode << 8) | (merged << 16) | (restored << 24);
    }'''
    format_option = '-c' if as_bitcode else '-S'
    result = subprocess.run([
        clang,f'--target=riscv{width}-unknown-linux-gnu',f'-march=rv{width}gc',f'-mabi={abi}',
        '-O1' if as_bitcode else '-O0','-ffp-model=strict','-x','c','-','-emit-llvm',format_option,'-o','-',
    ],input=source.encode(),capture_output=True)
    assert result.returncode==0, result.stderr.decode()
    with font(tmp_path,result.stdout,optimize=True,pointer_model=pointer_model) as machine:
        assert machine.manifest['floating_exception_status']=='ieee-sticky-masked-v1'
        for mode in range(8):
            raw = (mode<<5) | (31 if mode%2 else 9)
            for default in (0,1):
                after_mode = ((0 if default else raw)&0xe0) | 4
                restored = 0 if default else raw
                expected = raw | (after_mode<<8) | ((restored|4)<<16) | (restored<<24)
                assert machine.invoke(raw|0xffff0000,default)==expected


@pytest.mark.parametrize('name,argument,trap', [
    ('feholdexcept','null','invalid_memory'),
    ('feholdexcept','@readonly','readonly_memory'),
    ('feholdexcept','@short','invalid_memory'),
    ('feholdexcept','getelementptr (i8, ptr @buffer, i32 1)','invalid_memory'),
    ('feholdexcept','poison','undefined_behavior'),
    ('fesetenv','null','invalid_memory'),
    ('feupdateenv','@poisoned','undefined_behavior'),
    ('fesetmode','@short','invalid_memory'),
])
def test_riscv_fenv_failed_access_does_not_change_state(name, argument, trap):
    source = f'''target triple = "riscv32-unknown-linux-gnu"
    @readonly = constant i32 0, align 4
    @short = global i8 0, align 4
    @buffer = global [8 x i8] zeroinitializer, align 4
    @poisoned = global i32 poison, align 4
    declare void @llvm.set.fpenv.i32(i32)
    declare i32 @llvm.get.fpenv.i32()
    declare i32 @{name}(ptr)
    define i32 @compute(i1 %run) {{
      call void @llvm.set.fpenv.i32(i32 149)
      br i1 %run, label %attempt, label %exit
    attempt:
      call i32 @{name}(ptr {argument})
      br label %exit
    exit:
      %out = call i32 @llvm.get.fpenv.i32()
      ret i32 %out
    }}'''
    program = compile_ir(bitcode(source),optimize=True)
    assert evaluate(program,(0,)) == ((149,),set())
    assert evaluate(program,(1,)) == ((149,),{f'trap.{trap}'})


@pytest.mark.parametrize('target,attributes', [
    ('x86_64-unknown-linux-musl',''),
    ('riscv64-unknown-linux-musl',''),
    ('riscv32-unknown-linux-gnu','!llvm.module.flags = !{!0}\n!0 = !{i32 1, !"target-abi", !"ilp32"}'),
    ('armv7-unknown-linux-gnueabi',''),
    ('armv7-unknown-linux-musleabihf',''),
])
def test_c_floating_environment_calls_check_the_libc_abi(target, attributes):
    source = f'''target triple = "{target}"
    declare i32 @fegetenv(ptr)
    define i32 @compute() {{
      %env = alloca i32, align 4
      %status = call i32 @fegetenv(ptr %env)
      ret i32 %status
    }}
    {attributes}'''
    with pytest.raises(LLVMError,match='supported target glibc ABI'):
        compile_ir(source)


def test_indirect_riscv_fenv_restore_dispatch_and_default_pointer():
    source = '''target triple = "riscv64-unknown-linux-gnu"
    declare void @llvm.set.fpenv.i64(i64)
    declare i64 @llvm.get.fpenv.i64()
    declare i32 @fesetenv(ptr)
    declare i32 @fesetmode(ptr)
    define i64 @compute(i1 %only_mode) {
      call void @llvm.set.fpenv.i64(i64 149)
      %restore = select i1 %only_mode, ptr @fesetmode, ptr @fesetenv
      %result = call i32 %restore(ptr inttoptr (i64 -1 to ptr))
      %out = call i64 @llvm.get.fpenv.i64()
      ret i64 %out
    }'''
    program = compile_ir(source,optimize=True)
    assert evaluate(program,(0,)) == ((0,),set())
    assert evaluate(program,(1,)) == ((21,),set())


def test_riscv_c_environment_restore_controls_dynamic_rounding():
    source = '''
    target triple = "riscv32-unknown-linux-gnu"
    declare i32 @fesetenv(ptr)
    declare i32 @fegetround()
    declare i32 @llvm.get.rounding()
    declare half @llvm.experimental.constrained.rint.f16(half, metadata, metadata)
    define {i16,i32,i32} @compute(i32 %raw, i1 %round) strictfp {
    entry:
      %env = alloca i32, align 4
      store i32 %raw, ptr %env, align 4
      call i32 @fesetenv(ptr %env)
      %c_mode = call i32 @fegetround()
      %llvm_mode = call i32 @llvm.get.rounding()
      br i1 %round, label %apply, label %read
    apply:
      %rounded = call half @llvm.experimental.constrained.rint.f16(half 0xH3800,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      br label %read
    read:
      %value = phi half [%rounded, %apply], [0xH4000, %entry]
      %bits = bitcast half %value to i16
      %r0 = insertvalue {i16,i32,i32} poison, i16 %bits, 0
      %r1 = insertvalue {i16,i32,i32} %r0, i32 %c_mode, 1
      %r = insertvalue {i16,i32,i32} %r1, i32 %llvm_mode, 2
      ret {i16,i32,i32} %r
    }'''
    program = compile_ir(source,optimize=True)
    for frm,llvm_mode in enumerate((1,0,3,2,4,0,0,0)):
        assert evaluate(program,(frm<<5,0)) == ((0x4000,frm,llvm_mode),set())
        values,flags = evaluate(program,(frm<<5,1))
        if frm<5:
            assert values == (0x3c00 if frm in (3,4) else 0,frm,llvm_mode)
            assert not flags
        else:
            assert flags == {'trap.unsupported_rounding_mode'}


@pytest.mark.parametrize('arch', ['aarch64','aarch64_be'])
@pytest.mark.parametrize('as_bitcode', [False,True])
@pytest.mark.parametrize('pointer_model', ['opaque','virtual'])
def test_clang_aarch64_environment_layout_and_restore(arch, as_bitcode, pointer_model, tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    # Use the glibc AArch64 layout without requiring a cross sysroot.
    source = '''
    #pragma STDC FENV_ACCESS ON
    typedef struct { unsigned int control, status; } fenv_t;
    typedef unsigned int femode_t;
    extern int fegetenv(fenv_t *);
    extern int fesetenv(const fenv_t *);
    extern int feholdexcept(fenv_t *);
    extern int feupdateenv(const fenv_t *);
    extern int fegetmode(femode_t *);
    extern int fesetmode(const femode_t *);
    extern int fetestexcept(int);
    extern int fesetexcept(int);
    unsigned long compute(unsigned int control, unsigned int status, _Bool use_default) {
        fenv_t input, saved, held, merged;
        input.control = control;
        input.status = status;
        femode_t mode;
        int failed = fesetenv(&input);
        failed |= fegetenv(&saved);
        failed |= fegetmode(&mode);
        failed |= feholdexcept(&held);
        failed |= (saved.control != mode) | (saved.control != held.control) |
            (saved.status != held.status) | fetestexcept(31);
        failed |= fesetexcept(4);
        failed |= fesetmode(use_default ? (const femode_t *) -1L : &mode);
        failed |= fetestexcept(31) != 4;
        failed |= feupdateenv(use_default ? (const fenv_t *) -1L : &saved);
        failed |= fegetenv(&merged);
        return failed ? -1 : ((unsigned long) merged.status << 32) | merged.control;
    }'''
    result = subprocess.run([
        clang,f'--target={arch}-unknown-linux-gnu','-O1' if as_bitcode else '-O0',
        '-ffp-model=strict','-x','c','-','-emit-llvm','-c' if as_bitcode else '-S','-o','-',
    ],input=source.encode(),capture_output=True)
    assert result.returncode==0, result.stderr.decode()
    with font(tmp_path,result.stdout,optimize=True,pointer_model=pointer_model) as machine:
        for mode in range(4):
            control = 0x230000 | (mode<<22)
            status = 0xa8000089 | mode
            expected = ((status|4)<<32) | control
            assert machine.invoke(control|0x80000000,status|0x100,0)==expected
            default = (((status&0x08000080)|4)<<32) | (control&0x70000)
            assert machine.invoke(control,status,1)==default


@pytest.mark.parametrize('pointer_model', ['opaque','virtual'])
def test_aarch64_default_and_nomask_environment_results(pointer_model):
    source = '''target triple = "aarch64-unknown-linux-gnu"
    @original = constant {i32,i32} {i32 2490368, i32 -1476394855}, align 4
    declare i32 @fegetenv(ptr)
    declare i32 @fesetenv(ptr)
    declare i32 @feupdateenv(ptr)
    declare void @llvm.reset.fpenv()
    declare void @llvm.reset.fpmode()
    define {i32,i32,i32} @compute(i3 %action) {
      %snapshot = alloca {i32,i32}, align 4
      call i32 @fesetenv(ptr @original)
      switch i3 %action, label %reset_mode [
        i3 0, label %default
        i3 1, label %nomask
        i3 2, label %update
        i3 3, label %reset_env
      ]
    default:
      %a = call i32 @fesetenv(ptr inttoptr (i64 -1 to ptr))
      br label %read
    nomask:
      %b = call i32 @fesetenv(ptr inttoptr (i64 -2 to ptr))
      br label %read
    update:
      %c = call i32 @feupdateenv(ptr inttoptr (i64 -2 to ptr))
      br label %read
    reset_env:
      call void @llvm.reset.fpenv()
      br label %read
    reset_mode:
      call void @llvm.reset.fpmode()
      br label %read
    read:
      %rc = phi i32 [%a,%default], [%b,%nomask], [%c,%update], [0,%reset_env], [0,%reset_mode]
      call i32 @fegetenv(ptr %snapshot)
      %env = load {i32,i32}, ptr %snapshot, align 4
      %control = extractvalue {i32,i32} %env, 0
      %status = extractvalue {i32,i32} %env, 1
      %r0 = insertvalue {i32,i32,i32} poison,i32 %rc,0
      %r1 = insertvalue {i32,i32,i32} %r0,i32 %control,1
      %r = insertvalue {i32,i32,i32} %r1,i32 %status,2
      ret {i32,i32,i32} %r
    }'''
    program = compile_ir(bitcode(source),optimize=True,pointer_model=pointer_model)
    control, status = 0x60000,0x08000080
    assert evaluate(program,(0,)) == ((0,control,status),set())
    assert evaluate(program,(1,)) == ((0x1f00,control,status),set())
    assert evaluate(program,(2,)) == ((1,control,status|25),set())
    assert evaluate(program,(3,)) == ((0,control,status),set())
    assert evaluate(program,(4,)) == ((0,control,0xa8000099),set())


def test_aarch64_restore_checks_control_bits_and_update_can_reraise_old_flags():
    source = '''target triple = "aarch64-unknown-linux-gnu"
    @initial = constant {i32,i32} {i32 4194304,i32 8}, align 4
    declare i32 @fegetenv(ptr)
    declare i32 @fesetenv(ptr)
    declare i32 @feupdateenv(ptr)
    define {i32,i32} @compute(i32 %control) {
      %new = alloca {i32,i32}, align 4
      %snapshot = alloca {i32,i32}, align 4
      %value = insertvalue {i32,i32} zeroinitializer,i32 %control,0
      store {i32,i32} %value,ptr %new,align 4
      call i32 @fesetenv(ptr @initial)
      call i32 @feupdateenv(ptr %new)
      call i32 @fegetenv(ptr %snapshot)
      %result = load {i32,i32},ptr %snapshot,align 4
      ret {i32,i32} %result
    }'''
    program = compile_ir(source,optimize=True)
    assert evaluate(program,(0x800,)) == ((0,0x18),set())
    assert evaluate(program,(0x100,)) == ((0,8),set())
    for bit in (0,1,2,13,19,24,25,26):
        assert evaluate(program,(1<<bit,)) == ((0x400000,8),{'trap.unsupported_fp_control'})


@pytest.mark.parametrize('target', ['aarch64-unknown-linux-gnu', 'armv7-unknown-linux-gnueabihf'])
def test_arm_mode_reads_cannot_serialize_ties_away(target):
    source = '''target triple = "TARGET"
    declare void @llvm.set.rounding(i32)
    declare i32 @fegetmode(ptr)
    define i32 @compute(i1 %read) {
      %mode = alloca i32, align 4
      store i32 42,ptr %mode,align 4
      call void @llvm.set.rounding(i32 4)
      br i1 %read, label %attempt, label %exit
    attempt:
      call i32 @fegetmode(ptr %mode)
      br label %exit
    exit:
      %saved = load i32,ptr %mode,align 4
      ret i32 %saved
    }'''
    program = compile_ir(source.replace('TARGET',target))
    assert evaluate(program,(0,)) == ((42,),set())
    assert evaluate(program,(1,)) == ((42,),{'trap.unsupported_rounding_mode'})


@pytest.mark.parametrize('target', ['aarch64-unknown-linux-gnu', 'armv7-unknown-linux-gnueabihf'])
def test_arm_mode_restore_drives_dynamic_rounding_and_status(target):
    source = '''target triple = "TARGET"
    declare i32 @fesetmode(ptr)
    declare i32 @fetestexcept(i32)
    declare half @llvm.experimental.constrained.rint.f16(half,metadata,metadata)
    define {i16,i32} @compute(i32 %fpcr, i1 %negative) strictfp {
      %mode = alloca i32,align 4
      store i32 %fpcr,ptr %mode,align 4
      call i32 @fesetmode(ptr %mode)
      %halfway = select i1 %negative, half 0xHB800, half 0xH3800
      %rounded = call half @llvm.experimental.constrained.rint.f16(half %halfway,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %bits = bitcast half %rounded to i16
      %flags = call i32 @fetestexcept(i32 31)
      %r0 = insertvalue {i16,i32} poison,i16 %bits,0
      %r = insertvalue {i16,i32} %r0,i32 %flags,1
      ret {i16,i32} %r
    }'''
    program = compile_ir(bitcode(source.replace('TARGET',target)),optimize=True)
    for mode in range(4):
        assert evaluate(program,(mode<<22,0)) == ((0x3c00 if mode==1 else 0,16),set())
        assert evaluate(program,(mode<<22,1)) == ((0xbc00 if mode==2 else 0x8000,16),set())


@pytest.mark.parametrize('arch,as_bitcode,pointer_model', [
    ('armv7',False,'opaque'), ('armv7',True,'virtual'),
    ('armebv7',False,'virtual'), ('armebv7',True,'opaque'),
    ('thumbv7',True,'opaque'), ('thumbebv7',False,'virtual'),
])
def test_clang_arm_fpscr_environment_layout_and_restore(arch, as_bitcode, pointer_model, tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    # Only the declarations are needed from the glibc Arm headers.
    source = '''
    typedef struct { unsigned int cw; } fenv_t;
    typedef unsigned int femode_t;
    extern int fegetenv(fenv_t *);
    extern int fesetenv(const fenv_t *);
    extern int feholdexcept(fenv_t *);
    extern int feupdateenv(const fenv_t *);
    extern int fegetmode(femode_t *);
    extern int fesetmode(const femode_t *);
    extern int fegetround(void);
    extern int fesetround(int);
    extern int fetestexcept(int);
    extern int fesetexcept(int);
    unsigned int compute(unsigned int fpscr, _Bool use_default) {
        fenv_t input = {fpscr}, saved, held, merged;
        femode_t mode, current;
        unsigned int rounding = fpscr & 0xc00000;
        int failed = fesetenv(&input);
        failed |= fegetround() != rounding;
        failed |= fesetround(1) != 1;
        failed |= fegetround() != rounding;
        failed |= fegetenv(&saved);
        failed |= fegetmode(&mode);
        failed |= feholdexcept(&held);
        failed |= (saved.cw != (fpscr & 0xf8c0009f)) | (saved.cw != mode) |
            (saved.cw != held.cw) | fetestexcept(31);
        failed |= fesetexcept(4);
        failed |= fesetround(0xc00000);
        failed |= fesetmode(use_default ? (const femode_t *) -1L : &mode);
        failed |= fegetmode(&current);
        failed |= current != ((fpscr & 0xf8000080) | 4 | (use_default ? 0 : rounding));
        failed |= feupdateenv(use_default ? (const fenv_t *) -1L : &saved);
        failed |= fegetenv(&merged);
        return failed ? -1U : merged.cw;
    }'''
    result = subprocess.run([
        clang,f'--target={arch}-unknown-linux-gnueabihf','-mfpu=vfpv3',
        '-O1' if as_bitcode else '-O0','-x','c','-','-emit-llvm','-c' if as_bitcode else '-S','-o','-',
    ],input=source.encode(),capture_output=True)
    assert result.returncode==0, result.stderr.decode()
    with font(tmp_path,result.stdout,optimize=True,pointer_model=pointer_model) as machine:
        for mode in range(4):
            snapshot = 0xa8000089 | (mode<<22)
            assert machine.invoke(snapshot|0x1f00,0)==(snapshot|4)
            assert machine.invoke(snapshot,1)==4


@pytest.mark.parametrize('target,layout,pointer_model', [
    ('thumbv7-unknown-linux-gnueabihf','e','opaque'),
    ('thumbebv7-unknown-linux-gnueabihf','E','virtual'),
    ('armv7-unknown-linux-gnueabihft64','e','virtual'),
])
def test_arm_environment_defaults_and_masked_traps(target, layout, pointer_model):
    source = '''target triple = "TARGET"
    target datalayout = "LAYOUT-p:32:32"
    declare i32 @fegetenv(ptr)
    declare i32 @fesetenv(ptr)
    declare i32 @feupdateenv(ptr)
    declare void @llvm.reset.fpenv()
    declare void @llvm.reset.fpmode()
    define {i32,i32} @compute(i3 %action, i32 %initial) {
      %snapshot = alloca i32, align 4
      store i32 %initial, ptr %snapshot, align 4
      call i32 @fesetenv(ptr %snapshot)
      switch i3 %action, label %reset_mode [
        i3 0, label %default
        i3 1, label %nomask
        i3 2, label %update
        i3 3, label %reset_env
      ]
    default:
      %a = call i32 @fesetenv(ptr inttoptr (i32 -1 to ptr))
      br label %read
    nomask:
      %b = call i32 @fesetenv(ptr inttoptr (i32 -2 to ptr))
      br label %read
    update:
      %c = call i32 @feupdateenv(ptr inttoptr (i32 -2 to ptr))
      br label %read
    reset_env:
      call void @llvm.reset.fpenv()
      br label %read
    reset_mode:
      call void @llvm.reset.fpmode()
      br label %read
    read:
      %rc = phi i32 [%a,%default], [%b,%nomask], [%c,%update], [0,%reset_env], [0,%reset_mode]
      call i32 @fegetenv(ptr %snapshot)
      %state = load i32, ptr %snapshot, align 4
      %r0 = insertvalue {i32,i32} poison, i32 %rc, 0
      %r = insertvalue {i32,i32} %r0, i32 %state, 1
      ret {i32,i32} %r
    }'''
    source = source.replace('TARGET',target).replace('LAYOUT',layout)
    program = compile_ir(bitcode(source),optimize=True,pointer_model=pointer_model)
    initial = 0xa8800089
    for action,expected in enumerate([(0,0),(0x1f00,0),(1,9),(0,0),(0,0xa8000089)]):
        assert evaluate(program,(action,initial)) == (expected,set())


def test_arm_environment_write_checks_non_nzcv_changes_and_reraises_old_flags():
    source = '''target triple = "armv7-unknown-linux-gnueabihf"
    declare i32 @fegetenv(ptr)
    declare i32 @fesetenv(ptr)
    declare i32 @feupdateenv(ptr)
    define i32 @compute(i32 %initial, i32 %requested, i1 %update) {
      %snapshot = alloca i32, align 4
      store i32 %initial, ptr %snapshot, align 4
      call i32 @fesetenv(ptr %snapshot)
      store i32 %requested, ptr %snapshot, align 4
      br i1 %update, label %merge, label %replace
    merge:
      call i32 @feupdateenv(ptr %snapshot)
      br label %read
    replace:
      call i32 @fesetenv(ptr %snapshot)
      br label %read
    read:
      call i32 @fegetenv(ptr %snapshot)
      %state = load i32, ptr %snapshot, align 4
      ret i32 %state
    }'''
    program = compile_ir(source,optimize=True)
    initial = 0xa0000008
    assert evaluate(program,(initial,0x50000008,0)) == ((initial,),set())
    assert evaluate(program,(initial,0x50000000,0)) == ((0x50000000,),set())
    # Merging the old flags can leave NZCV as the only changed field.
    assert evaluate(program,(initial,0x50000000,1)) == ((initial,),set())
    assert evaluate(program,(initial,0x50000004,1)) == ((0x5000000c,),set())
    assert evaluate(program,(initial,0x50000800,1)) == ((0x50000018,),set())
    assert evaluate(program,(initial,0x50000100,1)) == ((0x50000008,),set())
    for bit in (16,19,21,24,25,26):
        assert evaluate(program,(initial,1<<bit,1)) == ((initial,),{'trap.unsupported_fp_control'})


@pytest.mark.parametrize('operation', ['fcmp', 'fcmps'])
@pytest.mark.parametrize('behavior', ['ignore', 'maytrap', 'strict'])
def test_half_comparison_status_is_predicated_and_includes_every_defined_vector_lane(operation, behavior):
    source = GNU_X86 + TEST_FLAGS + f'''
    declare <3 x i1> @llvm.experimental.constrained.{operation}.v3f16(
        <3 x half>,<3 x half>,metadata,metadata)
    define i32 @compute(<3 x i16> %bits,i1 %run) strictfp {{
      br i1 %run,label %compare,label %read
    compare:
      %values = bitcast <3 x i16> %bits to <3 x half>
      %call = call <3 x i1> @llvm.experimental.constrained.{operation}.v3f16(
          <3 x half> nofpclass(inf) %values,<3 x half> <half 0.0,half 0.0,half poison>,
          metadata !"oeq",metadata !"fpexcept.{behavior}") strictfp
      br label %read
    read:
      %status = call i32 @fetestexcept(i32 -1)
      ret i32 %status
    }}
    '''
    program = compile_ir(bitcode(source), optimize=True)
    cases = (
        ((0, 1, 0x7c01), 0),             # The last lane has a poison operand.
        ((0, 0x7e01, 0), operation == 'fcmps'),
        ((0x7c00, 0x7c01, 0), 1),        # The middle lane still raises invalid.
        ((0xfc01, 0x7c00, 0), 1),
        ((0x7c00, 0xfc00, 0), 0),        # Both inputs violate the class contract.
    )
    for lanes, invalid in cases:
        assert evaluate(program, (*lanes, 0)) == ((0,), set())
        assert evaluate(program, (*lanes, 1)) == ((int(invalid and behavior != 'ignore'),), set())


@pytest.mark.parametrize('source_type,source_width,target_type,target_width', [
    ('half', 16, 'float', 32), ('half', 16, 'double', 64), ('float', 32, 'double', 64),
])
def test_strict_widening_sets_invalid_for_signaling_nan(source_type, source_width, target_type, target_width):
    name = f'llvm.experimental.constrained.fpext.v2f{target_width}.v2f{source_width}'
    source = GNU_X86 + TEST_FLAGS + f'''
    declare <2 x {target_type}> @{name}(<2 x {source_type}>,metadata)
    define i32 @compute(<2 x i{source_width}> %bits) strictfp {{
      %fp = bitcast <2 x i{source_width}> %bits to <2 x {source_type}>
      %wide = call <2 x {target_type}> @{name}(<2 x {source_type}> %fp,metadata !"fpexcept.strict") strictfp
      %status = call i32 @fetestexcept(i32 -1)
      ret i32 %status
    }}
    '''
    program = compile_ir(source, optimize=True)
    infinity = float_bits(float('inf'), source_width)
    quiet = float_bits(float('nan'), source_width)
    assert evaluate(program, (1, quiet)) == ((0,), set())
    assert evaluate(program, (infinity, infinity | 1)) == ((1,), set())


@pytest.mark.parametrize('behavior', ['strict', 'maytrap'])
def test_dynamic_integer_to_half_sets_inexact_and_overflow(behavior):
    source = GNU_X86 + TEST_FLAGS + f'''
    declare void @llvm.set.rounding(i32)
    declare half @llvm.experimental.constrained.sitofp.f16.i32(i32, metadata, metadata)
    define {{i16,i32}} @compute(i32 %integer,i32 %mode) strictfp {{
      call void @llvm.set.rounding(i32 %mode)
      %half = call half @llvm.experimental.constrained.sitofp.f16.i32(i32 %integer,
          metadata !"round.dynamic",metadata !"fpexcept.{behavior}") strictfp
      %bits = bitcast half %half to i16
      %flags = call i32 @fetestexcept(i32 -1)
      %r0 = insertvalue {{i16,i32}} poison,i16 %bits,0
      %r = insertvalue {{i16,i32}} %r0,i32 %flags,1
      ret {{i16,i32}} %r
    }}
    '''
    program = compile_ir(bitcode(source), optimize=True)
    cases = (
        (2048, 1, 0x6800, 0), (2049, 2, 0x6801, 32), (-2049, 4, 0xe801, 32),
        (65504, 1, 0x7bff, 0), (65519, 1, 0x7bff, 32), (65520, 1, 0x7c00, 40),
        (65520, 0, 0x7bff, 32), (65536, 0, 0x7bff, 40), (-65536, 3, 0xfc00, 40),
    )
    for integer, mode, bits, status in cases:
        assert evaluate(program, (integer & 0xffffffff, mode)) == ((bits, status), set())


def test_unsigned_i128_conversion_overflows_only_for_rounding_past_binary32_range():
    source = GNU_X86 + TEST_FLAGS + '''
    declare void @llvm.set.rounding(i32)
    declare float @llvm.experimental.constrained.uitofp.f32.i128(i128,metadata,metadata)
    define i32 @compute(i128 %integer,i32 %mode) strictfp {
        call void @llvm.set.rounding(i32 %mode)
        %fp = call float @llvm.experimental.constrained.uitofp.f32.i128(i128 %integer,
            metadata !"round.dynamic",metadata !"fpexcept.strict") strictfp
        %flags = call i32 @fetestexcept(i32 -1)
        ret i32 %flags
    }
    '''
    program = compile_ir(source, optimize=True)
    maximum = (1 << 64) - 1
    for mode, status in enumerate((32, 40, 40, 32, 40)):
        assert evaluate(program, (maximum, maximum, mode)) == ((status,), set())


def test_half_square_root_reports_invalid_and_inexact():
    source = GNU_X86 + TEST_FLAGS + '''
    declare half @llvm.experimental.constrained.sqrt.f16(half,metadata,metadata)
    define i32 @compute(i16 %input) strictfp {
      %fp = bitcast i16 %input to half
      %r = call half @llvm.experimental.constrained.sqrt.f16(half %fp,
          metadata !"round.dynamic",metadata !"fpexcept.strict") strictfp
      %flags = call i32 @fetestexcept(i32 -1)
      ret i32 %flags
    }
    '''
    program = compile_ir(bitcode(source), optimize=True)
    for bits, status in ((0, 0), (0x8000, 0), (1, 0), (0x4400, 0), (0x4000, 32),
                         (0x7c00, 0), (0xfc00, 1), (0xbc00, 1), (0x7c01, 1), (0xfe01, 0)):
        assert evaluate(program, (bits,)) == ((status,), set())


@pytest.mark.parametrize('operation', ['rint', 'nearbyint'])
def test_half_rounders_distinguish_inexact_from_invalid(operation):
    source = GNU_X86 + TEST_FLAGS + f'''
    declare void @llvm.set.rounding(i32)
    declare half @llvm.experimental.constrained.{operation}.f16(half,metadata,metadata)
    define i32 @compute(i16 %input,i32 %mode) strictfp {{
      call void @llvm.set.rounding(i32 %mode)
      %fp = bitcast i16 %input to half
      %r = call half @llvm.experimental.constrained.{operation}.f16(half %fp,
          metadata !"round.dynamic",metadata !"fpexcept.strict") strictfp
      %flags = call i32 @fetestexcept(i32 -1)
      ret i32 %flags
    }}
    '''
    program = compile_ir(bitcode(source), optimize=True)
    inexact = 32 if operation == 'rint' else 0
    cases = ((0, 0), (0x8000, 0), (0x8001, inexact), (0x3800, inexact), (0x3e00, inexact),
             (0x3c00, 0), (0x4400, 0), (0x7c00, 0), (0x7c01, 1), (0xfe01, 0))
    for mode in range(5):
        for bits, status in cases:
            assert evaluate(program, (bits, mode)) == ((status,), set())


@pytest.mark.parametrize('level', [0, 1])
def test_clang_strict_fp_status_matches_native_glibc(level, tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    source = '''
    #include <fenv.h>
    #include <math.h>
    #pragma STDC FENV_ACCESS ON

    unsigned long long compute(unsigned left, unsigned right, unsigned operation) {
        fexcept_t saved;
        fegetexceptflag(&saved, FE_ALL_EXCEPT);
        feclearexcept(FE_ALL_EXCEPT);
        float a = __builtin_bit_cast(float, left), b = __builtin_bit_cast(float, right);
        unsigned result;
        switch (operation) {
        case 0: result = a == b; break;
        case 1: result = a < b; break;
        case 2: {
            double wide = (double)a;
            result = (unsigned)(__builtin_bit_cast(unsigned long long, wide) >> 32) & 0x7ff00000u;
            break;
        }
        case 3: result = __builtin_bit_cast(unsigned, (float)(int)left); break;
        case 4: result = __builtin_bit_cast(unsigned, __builtin_sqrtf(a)) & 0x7f800000u; break;
        case 5: result = __builtin_bit_cast(unsigned, __builtin_rintf(a)) & 0x7f800000u; break;
        default: result = __builtin_bit_cast(unsigned, __builtin_nearbyintf(a)) & 0x7f800000u; break;
        }
        unsigned status = fetestexcept(FE_ALL_EXCEPT);
        fesetexceptflag(&saved, FE_ALL_EXCEPT);
        return ((unsigned long long)status << 32) | result;
    }
    '''
    emitted = subprocess.run([clang, f'-O{level}', '-fno-math-errno', '-S', '-emit-llvm',
                              '-x', 'c', '-', '-o', '-'], input=source, text=True, capture_output=True)
    if emitted.returncode and ('file not found' in emitted.stderr or 'FENV_ACCESS' in emitted.stderr):
        pytest.skip('Clang strict floating-point environment unavailable')
    assert emitted.returncode == 0, emitted.stderr
    ir = emitted.stdout
    with llvm.parse_assembly(ir) as module:
        target = llvm.get_triple_parts(module.triple)
    if (target.Arch, target.OS, target.Env) != ('x86_64', 'linux', 'gnu'):
        pytest.skip('native GNU x86-64 status ABI required')
    with native_vector(tmp_path, ir, link_flags=('-lm',)) as native, font(
        tmp_path, bitcode(ir) if level else ir, optimize=True,
    ) as machine:
        names = set(machine.manifest['floating_bit_intrinsics'])
        for operation in ('fcmp.f32', 'fcmps.f32', 'fpext.f64.f32', 'sitofp.f32.i32', 'sqrt.f32',
                          'rint.f32', 'nearbyint.f32'):
            assert 'llvm.experimental.constrained.' + operation in names
        inputs = ((0, 0), (0x7fc00042, 0x3f800000), (0x7f800001, 0), (0x40000000, 0x40400000),
                  (0xbf800000, 0), (0x3fc00000, 0), (0x01000001, 0), (0xffffffff, 0))
        for operation in range(7):
            for a, b in inputs:
                assert machine.invoke(a, b, operation) == native(a, b, operation)
