# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0

"""Packed x86 floating-point environments and the glibc ABI."""

import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_llvm import LLVMError, Limits, compile_ir, evaluate, font
from test_x86_mxcsr import GNU_X86, MXCSR

GNU_I386 = 'target triple = "i686-unknown-linux-gnu"\n'
GNU_X32 = 'target triple = "x86_64-unknown-linux-gnux32"\n'


RAW = '''
declare i256 @llvm.get.fpenv.i256()
declare void @llvm.set.fpenv.i256(i256)
'''

INITIAL = (0xffff037f,0xffff0000,0xffffffff,0,0,0,0xffff0000,0x1f80)
REQUEST = (0x11111a7f,0x2222ffff,0x3333a55b,0x12345678,0xfc329abc,0xabcdef12,0x22229988,0x3f85)
LOADED = (0xffff1a7f,0xffff7f7f,0xffff5557,0x12345678,0x04329abc,0xabcdef12,0xffff9988,0x3f85)


def register_chunks(words):
    return tuple(low|(high<<32) for low,high in zip(words[::2],words[1::2]))


@pytest.mark.parametrize('as_bitcode', [False,True])
def test_x86_llvm_environment_has_the_complete_i256_layout(as_bitcode,tmp_path):
    source = GNU_X86 + RAW + '''
    declare void @llvm.reset.fpenv()
    declare void @llvm.reset.fpmode()
    define i256 @compute(i256 %request, i2 %action) {
      %slot = alloca i256,align 16
      %initial = call i256 @llvm.get.fpenv.i256()
      store i256 %initial,ptr %slot,align 16
      switch i2 %action,label %initial_value [i2 1,label %raw i2 2,label %env i2 3,label %mode]
    initial_value:
      %loaded = load i256,ptr %slot,align 16
      ret i256 %loaded
    raw:
      call void @llvm.set.fpenv.i256(i256 %request)
      br label %result
    env:
      call void @llvm.set.fpenv.i256(i256 %request)
      call void @llvm.reset.fpenv()
      br label %result
    mode:
      call void @llvm.set.fpenv.i256(i256 %request)
      call void @llvm.reset.fpmode()
      br label %result
    result:
      %updated = call i256 @llvm.get.fpenv.i256()
      ret i256 %updated
    }'''
    program = compile_ir(bitcode(source) if as_bitcode else source,optimize=True)
    assert program.metadata['entry_abi']['wide_parameters'][0]['type']=='i256'
    requested = register_chunks(REQUEST)
    reset_environment = (*INITIAL[:2],0xffff5555,*INITIAL[3:])
    reset_mode = (INITIAL[0],*LOADED[1:7],0x1f85)
    for action,words in enumerate((INITIAL,LOADED,reset_environment,reset_mode)):
        assert evaluate(program,(*requested,action)) == (register_chunks(words),set())
    if as_bitcode:
        with font(tmp_path,bitcode(source),optimize=True) as machine:
            assert machine.invoke(*requested,1)==register_chunks(LOADED)


@pytest.mark.parametrize('attributes,has_sse', [
    ('',False),
    ('"target-cpu"="pentium4"',True),
    ('"target-cpu"="pentium4" "target-features"="-sse"',False),
    ('"target-features"="-sse,+sse2"',True),
    ('"target-features"="+aes"',True),
])
def test_i386_llvm_environment_tracks_the_functions_sse_subtarget(attributes,has_sse):
    source = GNU_I386 + RAW + MXCSR + '''
    declare void @llvm.reset.fpenv()
    define i256 @compute(i256 %request, i32 %action) ATTRIBUTES {
      %slot = alloca i32,align 4
      store i32 8066,ptr %slot,align 4
      call void @load_mxcsr(ptr %slot)
      call void @llvm.set.fpenv.i256(i256 %request)
      %reset = icmp eq i32 %action,1
      br i1 %reset,label %clear,label %read
    clear:
      call void @llvm.reset.fpenv()
      br label %read
    read:
      %snapshot = call i256 @llvm.get.fpenv.i256()
      %observe_sse = icmp ne i32 %action,0
      br i1 %observe_sse,label %sse,label %done
    sse:
      call void @save_mxcsr(ptr %slot)
      %mxcsr = load i32,ptr %slot,align 4
      %word = zext i32 %mxcsr to i256
      %high = shl i256 %word,224
      %merged = or i256 %snapshot,%high
      ret i256 %merged
    done:
      ret i256 %snapshot
    }
    define internal void @load_mxcsr(ptr %p) "target-features"="+sse" {
      call void @llvm.x86.sse.ldmxcsr(ptr %p)
      ret void
    }
    define internal void @save_mxcsr(ptr %p) "target-features"="+sse" {
      call void @llvm.x86.sse.stmxcsr(ptr %p)
      ret void
    }
    '''.replace('ATTRIBUTES',attributes)
    program = compile_ir(bitcode(source),function='compute',optimize=True)
    args = register_chunks(REQUEST)
    expected = (*LOADED[:7],LOADED[7] if has_sse else 0)
    reset = (*INITIAL[:2],0xffff5555,*INITIAL[3:7],INITIAL[7] if has_sse else 0x1f82)
    preserved = (*LOADED[:7],LOADED[7] if has_sse else 0x1f82)
    for action,words in enumerate((expected,reset,preserved)):
        assert evaluate(program,(*args,action)) == (register_chunks(words),set())
    bad_mxcsr = register_chunks((*REQUEST[:7],0x80001f80))
    after,flags = (INITIAL,{'trap.unsupported_fp_control'}) if has_sse else (expected,set())
    assert evaluate(program,(*bad_mxcsr,0)) == (register_chunks((*after[:7],0x1f82 if has_sse else 0)),flags)


def test_constrained_half_operations_use_and_restore_x86_environment():
    source = GNU_X86 + RAW + '''
    declare i32 @fegetround()
    declare i32 @fetestexcept(i32)
    declare i1 @llvm.experimental.constrained.fcmps.f16(half, half, metadata, metadata)
    declare half @llvm.experimental.constrained.uitofp.f16.i16(i16, metadata, metadata)
    declare half @llvm.experimental.constrained.rint.f16(half, metadata, metadata)
    declare i16 @llvm.experimental.constrained.fptosi.i16.f16(half, metadata)
    define {i16, i16, i16, i1, i32, i32} @compute(i16 %integer, i16 %round_bits,
        i16 %cast_bits, i16 %compare_bits, i1 %upward) strictfp {
      %saved = call i256 @llvm.get.fpenv.i256() strictfp
      ; Change MXCSR.RC to upward while leaving the x87 mode unchanged.
      %direction = zext i1 %upward to i256
      %round_control = shl i256 %direction, 238
      %working = or i256 %saved, %round_control
      call void @llvm.set.fpenv.i256(i256 %working) strictfp
      %converted = call half @llvm.experimental.constrained.uitofp.f16.i16(i16 %integer,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %round_input = bitcast i16 %round_bits to half
      %rounded = call half @llvm.experimental.constrained.rint.f16(half %round_input,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %cast_input = bitcast i16 %cast_bits to half
      %truncated = call i16 @llvm.experimental.constrained.fptosi.i16.f16(half %cast_input,
          metadata !"fpexcept.strict") strictfp
      %compare_input = bitcast i16 %compare_bits to half
      %less = call i1 @llvm.experimental.constrained.fcmps.f16(half %compare_input, half %converted,
          metadata !"olt", metadata !"fpexcept.strict") strictfp
      %changed = call i256 @llvm.get.fpenv.i256() strictfp
      %high = lshr i256 %changed, 224
      %mxcsr = trunc i256 %high to i32
      %x87_mode = call i32 @fegetround() strictfp
      call void @llvm.set.fpenv.i256(i256 %saved) strictfp
      %flags = call i32 @fetestexcept(i32 61) strictfp
      %restored = or i32 %x87_mode, %flags
      %converted_bits = bitcast half %converted to i16
      %rounded_bits = bitcast half %rounded to i16
      %r0 = insertvalue {i16, i16, i16, i1, i32, i32} poison, i16 %converted_bits, 0
      %r1 = insertvalue {i16, i16, i16, i1, i32, i32} %r0, i16 %rounded_bits, 1
      %r2 = insertvalue {i16, i16, i16, i1, i32, i32} %r1, i16 %truncated, 2
      %r3 = insertvalue {i16, i16, i16, i1, i32, i32} %r2, i1 %less, 3
      %r4 = insertvalue {i16, i16, i16, i1, i32, i32} %r3, i32 %mxcsr, 4
      %result = insertvalue {i16, i16, i16, i1, i32, i32} %r4, i32 %restored, 5
      ret {i16, i16, i16, i1, i32, i32} %result
    }'''
    program = compile_ir(bitcode(source),optimize=True)
    assert evaluate(program,(2049,0x3800,0x3c00,0x0000,0)) == ((0x6800,0,1,1,0x1fa0,0),set())
    assert evaluate(program,(2049,0x3800,0x3c00,0x7e00,1)) == ((0x6801,0x3c00,1,0,0x5fa1,0),set())
    assert evaluate(program,(0,0x4000,0xbe00,0x8000,0)) == ((0,0x4000,0xffff,0,0x1fa0,0),set())


@pytest.mark.parametrize('pointer_model', ['opaque','virtual'])
@pytest.mark.parametrize('triple', [GNU_X86,GNU_I386,GNU_X32])
def test_x86_glibc_environment_restore_preserves_selected_x87_context(pointer_model,triple):
    source = triple + RAW + '''
    declare i32 @fesetenv(ptr)
    declare i32 @feclearexcept(i32)
    declare i32 @feholdexcept(ptr)
    define i256 @compute(i256 %initial, i256 %request, i3 %action) "target-features"="+sse" {
      %slot = alloca i256,align 16
      store i256 %request,ptr %slot,align 16
      ; fesetenv does not consume the reserved bytes or the tag word.
      %reserved = getelementptr i8,ptr %slot,i64 2
      store i16 poison,ptr %reserved,align 2
      %tags = getelementptr i8,ptr %slot,i64 8
      store i16 poison,ptr %tags,align 2
      call void @llvm.set.fpenv.i256(i256 %initial)
      switch i3 %action,label %clear [i3 0,label %restore i3 1,label %default i3 2,label %nomask i3 4,label %hold]
    restore:
      call i32 @fesetenv(ptr %slot)
      br label %read
    default:
      call i32 @fesetenv(ptr inttoptr (i64 -1 to ptr))
      br label %read
    nomask:
      call i32 @fesetenv(ptr inttoptr (i64 -2 to ptr))
      br label %read
    clear:
      call i32 @feclearexcept(i32 0)
      br label %read
    hold:
      call i32 @feholdexcept(ptr %slot)
      br label %read
    read:
      %updated = call i256 @llvm.get.fpenv.i256()
      ret i256 %updated
    }'''
    program = compile_ir(source,optimize=True,pointer_model=pointer_model)
    replacement = (0x047f,0x008c,0,0x11111111,0x00112222,0x33333333,0x4444,0x1f8a)
    restored = (0xffff167f,0xffff7f4c,LOADED[2],0x11111111,0x00112222,0x33333333,0xffff4444,0x1f8a)
    if triple==GNU_I386:
        replacement = (*replacement[:3],replacement[-1],*replacement[4:])
        restored = (0xffff147f,0xffff7f4c,LOADED[2],0,0,0,0xffff0000,0x1f8a)
    args = (*register_chunks(REQUEST),*register_chunks(replacement))
    default = (0xffff137f,0xffff7f40,LOADED[2],0,0,0,0xffff0000,0x1f80)
    cleared = (LOADED[0],0xffff003d,*LOADED[2:])
    held = (LOADED[0],0xffff7f00,*LOADED[2:7],0x3f80)
    assert evaluate(program,(*args,0)) == (register_chunks(restored),set())
    assert evaluate(program,(*args,1)) == (register_chunks(default),set())
    assert evaluate(program,(*args,2)) == (register_chunks(LOADED),{'trap.unsupported_fp_control'})
    assert evaluate(program,(*args,3)) == (register_chunks(cleared),set())
    assert evaluate(program,(*args,4)) == (register_chunks(held),set())


@pytest.mark.parametrize('as_bitcode,pointer_model', [(False,'opaque'),(True,'virtual')])
@pytest.mark.parametrize('target', ['x86_64-unknown-linux-gnu','i686-unknown-linux-gnu','x86_64-unknown-linux-gnux32'])
def test_clang_glibc_x86_environment_hold_and_update(as_bitcode,pointer_model,target,tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    source = '''
    #ifdef __x86_64__
    # define WORDS 8
    # define MXCSR_WORD 7
    # define CONTROL 0xffff0b7f
    #else
    # define WORDS 7
    # define MXCSR_WORD 3
    # define CONTROL 0xffff0a7f
    #endif
    typedef struct { unsigned int word[WORDS]; } fenv_t;
    extern int fegetenv(fenv_t *);
    extern int fesetenv(const fenv_t *);
    extern int feholdexcept(fenv_t *);
    extern int feupdateenv(const fenv_t *);
    extern int feraiseexcept(int);
    extern int fesetexcept(int);
    extern int fetestexcept(int);
    unsigned long long compute(unsigned status, _Bool use_default) {
        fenv_t input = {{0x1a7f,status,0,0x12345678,0x04329876,0xabcdef12,0x9988}};
        input.word[MXCSR_WORD] = 0x3f8a;
        struct { fenv_t env; unsigned guard; } held;
        fenv_t current;
        held.guard = 0x12345678;
        unsigned int failed = fesetenv(&input);
        failed |= feholdexcept(&held.env);
        failed |= (held.guard != 0x12345678) | (held.env.word[0] != CONTROL) |
            (held.env.word[1] != (0xffff0000 | (status & 63))) | (held.env.word[2] != 0xffffffff) |
            (held.env.word[MXCSR_WORD] != input.word[MXCSR_WORD]) | fetestexcept(61);
        #ifdef __x86_64__
        failed |= (held.env.word[3] != input.word[3]) | (held.env.word[4] != input.word[4]) |
            (held.env.word[5] != input.word[5]) | (held.env.word[6] != 0xffff9988);
        #else
        failed |= held.env.word[4] | held.env.word[5] | (held.env.word[6] != 0xffff0000);
        #endif
        failed |= fegetenv(&current);
        failed |= (current.word[1] != 0xffff0000) | (current.word[MXCSR_WORD] != 0x3f80);
        failed |= feraiseexcept(0x15);
        #ifndef __x86_64__
        failed |= fesetexcept(8);
        #endif
        failed |= feupdateenv(use_default ? (const fenv_t *) -1L : &held.env);
        failed |= fegetenv(&current);
        return failed ? 0 : ((unsigned long long) current.word[MXCSR_WORD] << 32) | current.word[1];
    }'''
    emitted = subprocess.run([
        clang,f'--target={target}','-O1' if as_bitcode else '-O0',
        '-x','c','-','-emit-llvm','-c' if as_bitcode else '-S','-o','-',
    ],input=source.encode(),capture_output=True)
    assert emitted.returncode==0, emitted.stderr.decode()
    limits = Limits(max_memory_bytes=192)
    with font(tmp_path,emitted.stdout,optimize=True,pointer_model=pointer_model,limits=limits) as machine:
        if target.startswith('i686'):
            assert machine.invoke(0x7f62,0)==0x00003f8affff003f
            assert machine.invoke(0x7f62,1)==0x00001f80ffff001d
        else:
            assert machine.invoke(0x7f62,0)==0x00003f8fffff0032
            assert machine.invoke(0x7f62,1)==0x00001f85ffff0010


def test_x86_raw_environment_poison_and_invalid_mxcsr_leave_both_units_unchanged():
    source = GNU_X86 + RAW + '''
    define i256 @compute(i256 %request, i1 %poison) {
      %snapshot = select i1 %poison,i256 poison,i256 %request
      call void @llvm.set.fpenv.i256(i256 %snapshot)
      %after = call i256 @llvm.get.fpenv.i256()
      ret i256 %after
    }'''
    program = compile_ir(bitcode(source),optimize=True)
    bad_mxcsr = (*REQUEST[:7],0x80001f80)
    assert evaluate(program,(*register_chunks(bad_mxcsr),0)) == (
        register_chunks(INITIAL),{'trap.unsupported_fp_control'})
    flush_modes = (*REQUEST[:7],REQUEST[-1]|0x8040)
    assert evaluate(program,(*register_chunks(flush_modes),0)) == (
        register_chunks((*LOADED[:7],LOADED[-1]|0x8040)),set())
    assert evaluate(program,(*register_chunks(REQUEST),1)) == (
        register_chunks(INITIAL),{'trap.undefined_behavior'})


def test_i256_environment_values_cannot_use_narrower_variadic_carriers():
    source = GNU_X86 + RAW + '''
    define i32 @callee(i32 %n, ...) {
      ret i32 %n
    }
    define i32 @compute() {
      %env = call i256 @llvm.get.fpenv.i256()
      %r = call i32 (i32, ...) @callee(i32 1, i256 %env)
      ret i32 %r
    }'''
    with pytest.raises(LLVMError,match='unsupported in variadic ABI carriers'):
        compile_ir(source,function='compute')
