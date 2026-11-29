# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0

"""x86 SSE floating-point control and its interaction with glibc and x87."""

import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_floating_integer import float_bits
from test_llvm import LLVMError, compile_ir, evaluate, font


GNU_X86 = 'target triple = "x86_64-unknown-linux-gnu"\n'
MXCSR = '''
declare void @llvm.x86.sse.ldmxcsr(ptr)
declare void @llvm.x86.sse.stmxcsr(ptr)
'''


@pytest.mark.parametrize('arch', ['i686','x86_64'])
def test_x86_mxcsr_unaligned_memory_and_sse_rounding(arch):
    source = f'target triple = "{arch}-unknown-linux-gnu"\n' + MXCSR + '''
    declare i32 @llvm.get.rounding()
    declare void @llvm.set.rounding(i32)
    declare float @llvm.experimental.constrained.rint.f32(float, metadata, metadata)
    define {i32,i32,i32,i32} @compute(i32 %word) strictfp {
      %buffer = alloca i64, align 8
      %slot = getelementptr i8, ptr %buffer, i32 1
      store i32 %word,ptr %slot,align 1
      call void @llvm.x86.sse.ldmxcsr(ptr %slot)
      %x87 = call i32 @llvm.get.rounding()
      %rounded = call float @llvm.experimental.constrained.rint.f32(float 1.5,
          metadata !"round.dynamic",metadata !"fpexcept.strict") strictfp
      %bits = bitcast float %rounded to i32
      call void @llvm.x86.sse.stmxcsr(ptr %slot)
      %new = load i32,ptr %slot,align 1
      call void @llvm.set.rounding(i32 3)
      call void @llvm.x86.sse.stmxcsr(ptr %slot)
      %sync = load i32,ptr %slot,align 1
      %r0 = insertvalue {i32,i32,i32,i32} poison,i32 %x87,0
      %r1 = insertvalue {i32,i32,i32,i32} %r0,i32 %bits,1
      %r2 = insertvalue {i32,i32,i32,i32} %r1,i32 %new,2
      %r = insertvalue {i32,i32,i32,i32} %r2,i32 %sync,3
      ret {i32,i32,i32,i32} %r
    }'''
    program = compile_ir(bitcode(source),optimize=True)
    for mode,rounded in enumerate((0x40000000,0x3f800000,0x40000000,0x3f800000)):
        word = 0x1f82 | (mode<<13)
        assert evaluate(program,(word,)) == ((1,rounded,word|32,0x3fa2),set())


@pytest.mark.parametrize('as_bitcode,pointer_model', [(False,'opaque'),(True,'virtual')])
@pytest.mark.parametrize('target', ['x86_64-unknown-linux-gnu','i686-unknown-linux-gnu','x86_64-unknown-linux-gnux32'])
def test_clang_mxcsr_and_glibc_mode_snapshot_interoperate(as_bitcode, pointer_model, target, tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    source = '''
    typedef struct { unsigned short control, reserved; unsigned int mxcsr; } femode_t;
    extern int fegetround(void);
    extern int fesetround(int);
    extern int fegetmode(femode_t *);
    extern int fesetmode(const femode_t *);
    unsigned long long compute(unsigned int initial, _Bool reset) {
        __builtin_ia32_ldmxcsr(initial);
        int failed = fegetround() != 0;
        femode_t mode = {0, 0x5a5a, 0};
        failed |= fegetmode(&mode);
        failed |= (mode.control != 0x037f) | (mode.reserved != 0x5a5a) | (mode.mxcsr != initial);
        failed |= fesetround(0x400);
        failed |= __builtin_ia32_stmxcsr() != (0x3f80 | (initial & 0x807f));
        mode.control = 0x1a7f;
        mode.mxcsr = 0xdfff;
        failed |= fesetmode(reset ? (const femode_t *) -1L : &mode);
        failed |= fegetround() != (reset ? 0 : 0x800);
        failed |= fegetmode(&mode);
        return failed ? 0 : ((unsigned long long)mode.mxcsr << 32) |
            ((unsigned int)mode.reserved << 16) | mode.control;
    }'''
    emitted = subprocess.run([
        clang,f'--target={target}','-msse2','-O1' if as_bitcode else '-O0',
        '-x','c','-','-emit-llvm','-c' if as_bitcode else '-S','-o','-',
    ],input=source.encode(),capture_output=True)
    assert emitted.returncode==0, emitted.stderr.decode()
    with font(tmp_path,emitted.stdout,optimize=True,pointer_model=pointer_model) as machine:
        for mode in range(4):
            for denormals in (0,0x8040):
                initial = 0x1f8a | (mode<<13) | denormals
                assert machine.invoke(initial,0)==0x0000dfca5a5a1a7f
                assert machine.invoke(initial,1)==0x00001f8a5a5a037f


@pytest.mark.parametrize('arch', ['x86_64','i686'])
def test_x86_llvm_mode_snapshot_has_two_control_fields_and_preserves_status(arch):
    source = f'target triple = "{arch}-unknown-linux-gnu"\n' + MXCSR + '''
    declare i64 @llvm.get.fpmode.i64()
    declare void @llvm.set.fpmode.i64(i64)
    declare void @llvm.reset.fpmode()
    declare void @llvm.reset.fpenv()
    define {i64,i64,i64} @compute(i64 %mode) "target-features"="+sse" {
      %slot = alloca i32,align 4
      store i32 8070,ptr %slot,align 4
      call void @llvm.x86.sse.ldmxcsr(ptr %slot)
      call void @llvm.set.fpmode.i64(i64 %mode)
      %updated = call i64 @llvm.get.fpmode.i64()
      call void @llvm.reset.fpmode()
      %defaults = call i64 @llvm.get.fpmode.i64()
      call void @llvm.reset.fpenv()
      %cleared = call i64 @llvm.get.fpmode.i64()
      %r0 = insertvalue {i64,i64,i64} poison,i64 %updated,0
      %r1 = insertvalue {i64,i64,i64} %r0,i64 %defaults,1
      %r = insertvalue {i64,i64,i64} %r1,i64 %cleared,2
      ret {i64,i64,i64} %r
    }'''
    program = compile_ir(bitcode(source),optimize=True)
    expected = (0x00007f860000167f,0x00001f860000037f,0x00001f800000037f)
    assert evaluate(program,(0x00007fbfa5a5167f,)) == (expected,set())
    assert evaluate(program,(0x0000ffffa5a5167f,)) == ((0x0000ffc60000167f,*expected[1:]),set())
    initial = (expected[1],)*2+(expected[2],)
    for bad in (0x00007fbf0000167e,0x00007f3f0000167f,0x00017fbf0000167f):
        assert evaluate(program,(bad,)) == (initial,{'trap.unsupported_fp_control'})


@pytest.mark.parametrize('arch', ['x86_64','i686'])
def test_glibc_x86_raises_and_reads_status_in_the_correct_register(arch):
    source = f'target triple = "{arch}-unknown-linux-gnu"\n' + MXCSR + '''
    declare i32 @feraiseexcept(i32)
    declare i32 @fetestexcept(i32)
    declare i32 @feclearexcept(i32)
    define {i32,i32,i32,i32} @compute(i32 %mask) {
      %slot = alloca i32,align 4
      call i32 @feraiseexcept(i32 %mask)
      call void @llvm.x86.sse.stmxcsr(ptr %slot)
      %sse = load i32,ptr %slot,align 4
      %both = call i32 @fetestexcept(i32 -1)
      store i32 8064,ptr %slot,align 4
      call void @llvm.x86.sse.ldmxcsr(ptr %slot)
      %x87 = call i32 @fetestexcept(i32 -1)
      call i32 @feclearexcept(i32 40)
      %remaining = call i32 @fetestexcept(i32 -1)
      %r0 = insertvalue {i32,i32,i32,i32} poison,i32 %sse,0
      %r1 = insertvalue {i32,i32,i32,i32} %r0,i32 %both,1
      %r2 = insertvalue {i32,i32,i32,i32} %r1,i32 %x87,2
      %r = insertvalue {i32,i32,i32,i32} %r2,i32 %remaining,3
      ret {i32,i32,i32,i32} %r
    }'''
    program = compile_ir(source,optimize=True)
    sse,x87 = (0,61) if arch=='i686' else (5,56)
    for mask in range(64):
        assert evaluate(program,(mask,)) == ((0x1f80|(mask&sse),mask&61,mask&x87,mask&x87&~40),set())


@pytest.mark.parametrize('op,values', [
    ('fadd', [(1,1,2), (1,0x7fc00001,0), (1,0x7f800001,1), (1,0x3f800000,34)]),
    ('fdiv', [(1,0,4), (0,1,2), (1,0x7f800000,2)]),
])
def test_x86_mxcsr_accumulates_denormal_status_with_hardware_priority(op, values):
    source = GNU_X86 + MXCSR + f'''
    declare float @llvm.experimental.constrained.{op}.f32(float,float,metadata,metadata)
    define i32 @compute(i32 %first,i32 %second) strictfp {{
      %a = bitcast i32 %first to float
      %b = bitcast i32 %second to float
      %result = call float @llvm.experimental.constrained.{op}.f32(float %a,float %b,
          metadata !"round.tonearest",metadata !"fpexcept.strict") strictfp
      %slot = alloca i32,align 4
      call void @llvm.x86.sse.stmxcsr(ptr %slot)
      %word = load i32,ptr %slot,align 4
      ret i32 %word
    }}'''
    program = compile_ir(bitcode(source),optimize=True)
    for left,right,flags in values:
        assert evaluate(program,(left,right)) == ((0x1f80|flags,),set())


@pytest.mark.parametrize('width', [32,64])
@pytest.mark.parametrize('op', ['fadd','fsub','fmul','fdiv','fma','sqrt'])
def test_dynamic_x86_sse_arithmetic_uses_daz_and_ftz(op,width):
    fp = 'float' if width==32 else 'double'
    arity = {'sqrt':1,'fma':3}.get(op,2)
    arguments = ', '.join(f'{fp} %v{i}' for i in range(arity))
    bits = ', '.join(f'i{width} %b{i}' for i in range(arity))
    signature = ', '.join([fp]*arity)
    decode = '\n'.join(f'  %v{i} = bitcast i{width} %b{i} to {fp}' for i in range(arity))
    intrinsic = f'llvm.experimental.constrained.{op}.f{width}'
    source = GNU_X86 + MXCSR + f'''
    declare {fp} @{intrinsic}({signature}, metadata, metadata)
    define {{i{width},i32}} @compute(i32 %mode, {bits}) strictfp "denormal-fp-math"="dynamic" {{
      %slot = alloca i32,align 4
      store i32 %mode,ptr %slot,align 4
      call void @llvm.x86.sse.ldmxcsr(ptr %slot)
{decode}
      %v = call {fp} @{intrinsic}({arguments},metadata !"round.tonearest",metadata !"fpexcept.strict") strictfp
      %value = bitcast {fp} %v to i{width}
      call void @llvm.x86.sse.stmxcsr(ptr %slot)
      %status = load i32,ptr %slot,align 4
      %r0 = insertvalue {{i{width},i32}} poison,i{width} %value,0
      %r = insertvalue {{i{width},i32}} %r0,i32 %status,1
      ret {{i{width},i32}} %r
    }}'''
    program = compile_ir(bitcode(source),optimize=True)
    sign = 1<<(width-1)
    normal = 1<<(23 if width==32 else 52)
    one,half,two,inf,nan = (float_bits(v,width) for v in (1.,.5,2.,float('inf'),float('nan')))
    negative_ratio = sign | float_bits(normal,width)
    # Each expected pair is the result and newly raised flags, for IEEE, DAZ,
    # FTZ and both controls. The multiplier boundary rounds up to min-normal
    # without FTZ, even though the unbounded-exponent result is tiny.
    cases = {
        'fadd': [
            ((1,0),((1,2),(0,0),(0,50),(0,0))),
            ((normal,sign|(normal+1)),((sign|1,0),(sign|1,0),(sign,48),(sign,48))),
        ],
        'fsub': [
            ((normal+1,normal),((1,0),(1,0),(0,48),(0,48))),
        ],
        'fmul': [
            ((normal,half),((normal>>1,0),(normal>>1,0),(0,48),(0,48))),
            ((normal,one-1),((normal,48),(normal,48),(0,48),(0,48))),
        ],
        'fdiv': [
            ((normal,two),((normal>>1,0),(normal>>1,0),(0,48),(0,48))),
            ((normal,sign|1),((negative_ratio,2),(sign|inf,4),(negative_ratio,2),(sign|inf,4))),
        ],
        'fma': [
            ((normal+1,one,sign|normal),((1,0),(1,0),(0,48),(0,48))),
            ((1,one,0),((1,2),(0,0),(0,50),(0,0))),
        ],
        'sqrt': [
            ((sign|1,),((nan,1),(sign,0),(nan,1),(sign,0))),
        ],
    }
    for args,expected in cases[op]:
        for mode,(value,flags) in zip((0x1f80,0x1fc0,0x9f80,0x9fc0),expected):
            assert evaluate(program,(mode,*args)) == ((value,mode|flags),set())


@pytest.mark.parametrize('arch,mode_attribute', [
    ('x86_64','"denormal-fp-math-f32"="ieee,dynamic"'),
    ('i686','"target-features"="+sse" "denormal-fp-math"="dynamic"'),
])
def test_dynamic_x86_sse_compare_uses_daz_and_preserves_exception_behavior(arch,mode_attribute):
    source = f'target triple = "{arch}-unknown-linux-gnu"\n' + MXCSR + f'''
    declare i1 @llvm.experimental.constrained.fcmps.f32(float,float,metadata,metadata)
    define {{i1,i32}} @compute(i32 %mode,i32 %bits,i32 %rhs) strictfp {mode_attribute} {{
      %slot = alloca i32,align 4
      store i32 %mode,ptr %slot,align 4
      call void @llvm.x86.sse.ldmxcsr(ptr %slot)
      %a = bitcast i32 %bits to float
      %b = bitcast i32 %rhs to float
      %result = call i1 @llvm.experimental.constrained.fcmps.f32(float %a,float %b,
          metadata !"olt",metadata !"fpexcept.strict") strictfp
      call void @llvm.x86.sse.stmxcsr(ptr %slot)
      %status = load i32,ptr %slot,align 4
      %r0 = insertvalue {{i1,i32}} poison,i1 %result,0
      %r = insertvalue {{i1,i32}} %r0,i32 %status,1
      ret {{i1,i32}} %r
    }}'''
    program = compile_ir(source,optimize=True)
    for mode,bit,flags in ((0x1f80,1,2),(0x1fc0,0,0),(0x9f80,1,2),(0x9fc0,0,0)):
        assert evaluate(program,(mode,0x80000001,0)) == ((bit,mode|flags),set())
        assert evaluate(program,(mode,0x80000001,0x7fc00000)) == ((0,mode|1),set())


def test_dynamic_x86_vector_arithmetic_uses_current_mode_after_glibc_restore():
    source = GNU_X86 + MXCSR + '''
    declare i32 @feholdexcept(ptr)
    declare i32 @fesetenv(ptr)
    declare <2 x float> @llvm.experimental.constrained.fadd.v2f32(<2 x float>,<2 x float>,metadata,metadata)
    define {i64,i32} @compute(i32 %mode,i64 %bits) strictfp "denormal-fp-math-f32"="dynamic" {
      %slot = alloca i32,align 4
      %environment = alloca [32 x i8],align 4
      store i32 %mode,ptr %slot,align 4
      call void @llvm.x86.sse.ldmxcsr(ptr %slot)
      %held = call i32 @feholdexcept(ptr %environment)
      store i32 8064,ptr %slot,align 4
      call void @llvm.x86.sse.ldmxcsr(ptr %slot)
      %restored = call i32 @fesetenv(ptr %environment)
      %input = bitcast i64 %bits to <2 x float>
      %sum = call <2 x float> @llvm.experimental.constrained.fadd.v2f32(
          <2 x float> %input, <2 x float> <float 0.0, float 0xB810000000000000>,
          metadata !"round.tonearest",metadata !"fpexcept.strict") strictfp
      %result = bitcast <2 x float> %sum to i64
      call void @llvm.x86.sse.stmxcsr(ptr %slot)
      %status = load i32,ptr %slot,align 4
      %r0 = insertvalue {i64,i32} poison,i64 %result,0
      %r = insertvalue {i64,i32} %r0,i32 %status,1
      ret {i64,i32} %r
    }'''
    program = compile_ir(bitcode(source),optimize=True)
    pair = (0x00800001<<32)|1
    for mode,result,flags in ((0x1f80,0x100000001,2),(0x1fc0,0x100000000,0),
                              (0x9f80,0,50),(0x9fc0,0,48)):
        assert evaluate(program,(mode|4,pair)) == ((result,mode|flags|4),set())


def test_x86_mxcsr_rejects_unmodeled_controls_and_bad_memory_only_on_executed_paths():
    source = GNU_X86 + MXCSR + '''
    define i32 @compute(i32 %input, i2 %select) {
      %slot = alloca i32,align 4
      store i32 %input,ptr %slot,align 4
      switch i2 %select, label %done [ i2 1,label %load i2 2,label %poison i2 3,label %short ]
    load:
      call void @llvm.x86.sse.ldmxcsr(ptr %slot)
      br label %done
    poison:
      store i32 poison,ptr %slot,align 4
      call void @llvm.x86.sse.ldmxcsr(ptr %slot)
      br label %done
    short:
      %p = getelementptr i8,ptr %slot,i32 1
      call void @llvm.x86.sse.ldmxcsr(ptr %p)
      br label %done
    done:
      call void @llvm.x86.sse.stmxcsr(ptr %slot)
      %word = load i32,ptr %slot,align 4
      ret i32 %word
    }'''
    program = compile_ir(source,optimize=True)
    for mode in (0x1fc0,0x9f80,0x9fc0):
        assert evaluate(program,(mode,1)) == ((mode,),set())
    for bad in (0x1f00,0x80001f80,0x11f80):
        assert evaluate(program,(bad,0)) == ((0x1f80,),set())
        assert evaluate(program,(bad,1)) == ((0x1f80,),{'trap.unsupported_fp_control'})
    assert evaluate(program,(0x1f80,2)) == ((0x1f80,),{'trap.undefined_behavior'})
    assert evaluate(program,(0x1f80,3)) == ((0x1f80,),{'trap.invalid_memory'})


def test_mxcsr_intrinsics_require_an_x86_target():
    source = 'target triple = "aarch64-unknown-linux-gnu"\n' + MXCSR + '''
    define void @compute() {
      %slot = alloca i32,align 4
      call void @llvm.x86.sse.stmxcsr(ptr %slot)
      ret void
    }'''
    with pytest.raises(LLVMError,match='requires an x86 target'):
        compile_ir(source)


def test_x87_inexact_cannot_hide_an_observable_mxcsr_change_for_half():
    source = GNU_X86 + MXCSR + '''
    declare i32 @feraiseexcept(i32)
    declare i8 @llvm.experimental.constrained.fptosi.i8.f16(half,metadata)
    define i8 @compute(i16 %bits) strictfp "denormal-fp-math"="ieee,dynamic" {
      call i32 @feraiseexcept(i32 32)
      %value = bitcast i16 %bits to half
      %integer = call i8 @llvm.experimental.constrained.fptosi.i8.f16(half %value,
          metadata !"fpexcept.strict") strictfp
      %slot = alloca i32,align 4
      call void @llvm.x86.sse.stmxcsr(ptr %slot)
      ret i8 %integer
    }'''
    with pytest.raises(LLVMError,match='when inexact may depend on subnormal inputs'):
        compile_ir(source)
    combined = source.replace('call void @llvm.x86.sse.stmxcsr(ptr %slot)','')
    assert evaluate(compile_ir(combined),(1,)) == ((0,),set())
