# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Observable IEEE exception flags in LLVM and the C floating-point environment."""

import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_floating_integer import float_bits
from test_llvm import compile_ir, evaluate, font
from test_vectors import native_vector


GNU_X86 = 'target triple = "x86_64-unknown-linux-gnu"\n'
TEST_FLAGS = 'declare i32 @fetestexcept(i32)\n'


@pytest.mark.parametrize('arch,flags,width,extra_inexact', [
    ('x86_64', (1, 4, 8, 16, 32), 16, False),
    ('aarch64', (1, 2, 4, 8, 16), 32, True),
    ('riscv64', (16, 8, 4, 2, 1), 32, False),
    ('loongarch64', (0x100000, 0x80000, 0x40000, 0x20000, 0x10000), 32, True),
])
def test_glibc_status_masks_save_restore_and_reset(arch, flags, width, extra_inexact):
    extend = 'zext' if width == 16 else 'bitcast'
    all_flags = sum(flags)
    source = f'''
    target triple = "{arch}-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare i32 @feclearexcept(i32)
    declare i32 @feraiseexcept(i32)
    declare i32 @fesetexcept(i32)
    declare i32 @fegetexceptflag(ptr,i32)
    declare i32 @fesetexceptflag(ptr,i32)
    declare i32 @fetestexceptflag(ptr,i32)
    declare void @llvm.reset.fpmode()
    declare void @llvm.reset.fpenv()
    define {{i32,i32,i32,i32,i32,i32}} @compute(i32 %request,i32 %mask,i1 %reset_all) {{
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
