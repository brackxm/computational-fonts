# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Closed floating-point rounding state and constrained LLVM operations."""

import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_constrained_arithmetic import constrained_ir as arithmetic_ir
from test_constrained_casts import cast_ir
from test_constrained_math import constrained_ir as math_ir
from test_constrained_minmax_ldexp import constrained_ir as scaling_ir
from test_constrained_rounding import rounding_ir
from test_floating_integer import float_bits
from test_floating_powi import powi_ir
from test_llvm import LLVMError, Limits, WasmTrap, compile_ir, evaluate, font
from test_vectors import native_vector


MODES = ('towardzero', 'tonearest', 'upward', 'downward', 'tonearestaway')


def runtime_mode_argument(source):
    before, _, signature = source.partition('@compute(')
    parameters, _, body = signature.partition(')')
    attributes, _, body = body.partition('{')
    return ('declare void @llvm.set.rounding(i32)\n' + before +
            f'@compute({parameters}, i32 %mode){attributes}{{\n'
            '  call void @llvm.set.rounding(i32 %mode)\n' +
            body.replace('!"round.tonearest"', '!"round.dynamic"'))


@pytest.mark.parametrize('source,inputs', [
    pytest.param(arithmetic_ir('fadd', 16),
                 ((0x3c00, 0x1000), (0xbc01, 0x9000), (0x3c00, 0xbc00), (0x7bff, 0x7bff)), id='half-add'),
    pytest.param(arithmetic_ir('fsub', 32, 2),
                 ((0x3f800000, 0xbf800001, 0xb3800000, 0xbf800001), (0, 0x7f7fffff, 0, 0xff7fffff)),
                 id='float-vector-subtract'),
    pytest.param(arithmetic_ir('fmul', 16),
                 ((1, 0x3800), (0x7bff, 0x4000), (0xfbff, 0x4000), (0x3c01, 0x3c01)), id='half-multiply'),
    pytest.param(arithmetic_ir('fdiv', 16),
                 ((0x3c00, 0x4200), (0xbc00, 0x4200), (0x7bff, 1), (1, 0x4000)), id='half-divide'),
    pytest.param(math_ir('sqrt', 64)[0],
                 ((0x4000000000000000,), (1,), (0x8000000000000000,)), id='double-square-root'),
    pytest.param(math_ir('fma', 16)[0],
                 ((0x3c00, 0x3c00, 0x1000), (0x3c00, 0x3c00, 0xbc00), (0xfbff, 0x4000, 0)), id='half-fma'),
    pytest.param(math_ir('fmuladd', 32)[0],
                 ((0x3f800000, 0x3f800000, 0x33800000), (0xbf800000, 0x3f800000, 0x3f800000)), id='float-fmuladd'),
    pytest.param(scaling_ir('ldexp', 16)[0],
                 ((1, 0xffffffff), (0x8001, 0xffffffc0), (0x7bff, 1)), id='half-scaling'),
    pytest.param(cast_ir('fptrunc'),
                 tuple((float_bits(value, 64),) for value in (1 + 2**-24, -1 - 2**-24, -2**-200, 2**140, float('inf'))),
                 id='double-to-float'),
    pytest.param(cast_ir('sitofp', 32, 16), ((2049,), (0xfffff7ff,), (65520,), (0x80000000,)), id='signed-to-half'),
    pytest.param(cast_ir('uitofp', 16, 16), ((2049,), (65519,), (65520,), (65535,)), id='unsigned-to-half'),
    pytest.param(rounding_ir('nearbyint', 16, lanes=3),
                 ((0x3800, 0xb800, 1), (0x3e00, 0xc100, 0x8001), (0x3400, 0x3a00, 0x8000)), id='half-vector-round'),
    pytest.param(rounding_ir('rint', 64),
                 tuple((float_bits(value, 64),) for value in (-2.5, 2.5, 0.5, -0.25, 0.0)), id='double-round'),
    pytest.param(rounding_ir('lrint', 16, integer_width=8),
                 tuple((float_bits(value, 16),) for value in (0.5, -2**-24, -1.5, -128.5, 127.5)), id='half-to-i8'),
    pytest.param(rounding_ir('llrint', 32, integer_width=32),
                 tuple((float_bits(value, 32),) for value in (0.5, -2.5, 1.5, -0.25, 2**31)), id='float-to-i32'),
    pytest.param(powi_ir(16, '%exponent', constrained=True, extension=('sext', 2)),
                 ((0x3c01, 2), (0x3c01, 3), (0x4200, 3)), id='half-power'),
])
def test_runtime_rounding_matches_static_circuits(source, inputs):
    limits = Limits(max_gates=32000)
    runtime = compile_ir(bitcode(runtime_mode_argument(source)), limits=limits, optimize=True)
    for code, mode in enumerate(MODES):
        static = compile_ir(source.replace('!"round.tonearest"', f'!"round.{mode}"'), limits=limits)
        for args in inputs:
            assert evaluate(runtime, (*args, code)) == evaluate(static, args), (mode, args)


def test_rounding_state_follows_calls_paths_and_shaping_invocations(tmp_path):
    source = '''
    declare i32 @llvm.get.rounding()
    declare void @llvm.set.rounding(i32)
    define internal void @update(i32 %mode) strictfp {
      call void @llvm.set.rounding(i32 %mode)
      ret void
    }
    define {i32,i32} @compute(i32 %mode,i1 %write) strictfp {
      %initial = call i32 @llvm.get.rounding()
      br i1 %write,label %change,label %read
    change:
      call void @update(i32 %mode)
      br label %read
    read:
      %current = call i32 @llvm.get.rounding()
      %first = insertvalue {i32,i32} poison,i32 %initial,0
      %result = insertvalue {i32,i32} %first,i32 %current,1
      ret {i32,i32} %result
    }
    '''
    with font(tmp_path, source, function='compute', optimize=True) as machine:
        assert machine.manifest['optimization_skipped']['reason'] == 'floating-bit-operations'
        for mode in (3, 0, 4, 2, 1):
            assert machine.invoke(mode, 1) == (1, mode)
        assert machine.invoke(0xffffffff, 0) == (1, 1)
        with pytest.raises(WasmTrap, match='unsupported_rounding_mode'):
            machine.invoke(5, 1)
    program = compile_ir(source, function='compute')
    for bad in (5, 256, 0xffffffff):
        assert evaluate(program, (bad, 1)) == ((1, 1), {'trap.unsupported_rounding_mode'})
    poison = source.replace('call void @update(i32 %mode)', 'call void @update(i32 poison)')
    program = compile_ir(poison, function='compute')
    assert evaluate(program, (0, 0)) == ((1, 1), set())
    assert evaluate(program, (0, 1)) == ((1, 1), {'trap.undefined_behavior'})


@pytest.mark.parametrize('reset', ['llvm.reset.fpenv', 'llvm.reset.fpmode'])
def test_rounding_reset_restores_nearest_even_on_the_executed_path(reset):
    source = f'''
    declare i32 @llvm.get.rounding()
    declare void @llvm.set.rounding(i32)
    declare void @{reset}()
    define i32 @compute(i32 %mode,i1 %restore) strictfp {{
      call void @llvm.set.rounding(i32 %mode)
      br i1 %restore,label %reset,label %read
    reset:
      call void @{reset}()
      br label %read
    read:
      %current = call i32 @llvm.get.rounding()
      ret i32 %current
    }}
    '''
    program = compile_ir(bitcode(source), optimize=True)
    for mode in range(5):
        assert evaluate(program, (mode, 0)) == ((mode,), set())
        assert evaluate(program, (mode, 1)) == ((1,), set())


@pytest.mark.parametrize('width', [32, 64])
@pytest.mark.parametrize('as_bitcode', [False, True])
def test_riscv_fcsr_save_restore_and_reset(width, as_bitcode, tmp_path):
    word = f'i{width}'
    result = '{' + ', '.join([word]*5 + ['i32']) + '}'
    source = f'''target triple = "riscv{width}-unknown-linux-gnu"
    declare {word} @llvm.get.fpenv.{word}()
    declare {word} @llvm.get.fpmode.{word}()
    declare void @llvm.set.fpenv.{word}({word})
    declare void @llvm.set.fpmode.{word}({word})
    declare void @llvm.reset.fpenv()
    declare void @llvm.reset.fpmode()
    declare i32 @llvm.get.rounding()
    define void @restore_mode({word} %saved) strictfp {{
      call void @llvm.set.fpmode.{word}({word} %saved)
      ret void
    }}
    define {result} @compute({word} %fcsr) strictfp {{
      %initial = call {word} @llvm.get.fpenv.{word}()
      call void @llvm.set.fpenv.{word}({word} %fcsr)
      %saved = call {word} @llvm.get.fpmode.{word}()
      call void @llvm.set.fpenv.{word}({word} 18)
      call void @restore_mode({word} %saved)
      %restored = call {word} @llvm.get.fpenv.{word}()
      %rounding = call i32 @llvm.get.rounding()
      call void @llvm.reset.fpmode()
      %reset_mode = call {word} @llvm.get.fpenv.{word}()
      call void @llvm.reset.fpenv()
      %reset_env = call {word} @llvm.get.fpmode.{word}()
      %r0 = insertvalue {result} poison, {word} %initial, 0
      %r1 = insertvalue {result} %r0, {word} %saved, 1
      %r2 = insertvalue {result} %r1, {word} %restored, 2
      %r3 = insertvalue {result} %r2, {word} %reset_mode, 3
      %r4 = insertvalue {result} %r3, {word} %reset_env, 4
      %r = insertvalue {result} %r4, i32 %rounding, 5
      ret {result} %r
    }}'''
    with font(tmp_path, bitcode(source) if as_bitcode else source, function='compute',
              optimize=True) as machine:
        assert machine.manifest['floating_exception_status'] == 'ieee-sticky-masked-v1'
        for frm in range(8):
            rounding = (1, 0, 3, 2, 4, 0, 0, 0)[frm]
            for flags in (0, 1, 2, 4, 8, 16, 31):
                raw = (frm << 5) | flags
                with_reserved_bits = raw | (1 << (width-1)) | (1 << 8)
                assert machine.invoke(with_reserved_bits) == (0, raw, (frm << 5) | 18, 18, 0, rounding)


@pytest.mark.parametrize('width', [32,64])
def test_riscv_fcsr_rounds_only_on_executed_dynamic_paths(width, tmp_path):
    word = f'i{width}'
    result = '{i16, ' + word + '}'
    source = f'''target triple = "riscv{width}-unknown-linux-gnu"
    declare void @llvm.set.fpenv.{word}({word})
    declare {word} @llvm.get.fpenv.{word}()
    declare half @llvm.experimental.constrained.rint.f16(half, metadata, metadata)
    define {result} @compute({word} %env, i2 %action) strictfp {{
    entry:
      call void @llvm.set.fpenv.{word}({word} %env)
      switch i2 %action, label %finish [i2 1, label %dynamic i2 2, label %static]
    dynamic:
      %a = call half @llvm.experimental.constrained.rint.f16(half 0xH3800,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      br label %finish
    static:
      %b = call half @llvm.experimental.constrained.rint.f16(half 0xH3800,
          metadata !"round.tonearest", metadata !"fpexcept.strict") strictfp
      br label %finish
    finish:
      %value = phi half [0xH4000, %entry], [%a, %dynamic], [%b, %static]
      %bits = bitcast half %value to i16
      %current = call {word} @llvm.get.fpenv.{word}()
      %r0 = insertvalue {result} poison, i16 %bits, 0
      %r = insertvalue {result} %r0, {word} %current, 1
      ret {result} %r
    }}'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        for frm in range(8):
            env = (frm << 5) | 8
            assert machine.invoke(env,0) == (0x4000,env)
            assert machine.invoke(env,2) == (0,env|1)
            if frm<5:
                assert machine.invoke(env,1) == (0x3c00 if frm in (3,4) else 0,env|1)
            else:
                with pytest.raises(WasmTrap,match='unsupported_rounding_mode'):
                    machine.invoke(env,1)


def test_riscv_fcsr_interoperates_with_c_rounding_and_exception_flags():
    source = '''target triple = "riscv64-unknown-linux-gnu"
    declare void @llvm.set.fpenv.i64(i64)
    declare i64 @llvm.get.fpenv.i64()
    declare i32 @fegetround()
    declare i32 @fetestexcept(i32)
    declare i32 @feclearexcept(i32)
    define {i32,i32,i64} @compute(i64 %env) strictfp {
      call void @llvm.set.fpenv.i64(i64 %env)
      %mode = call i32 @fegetround()
      %flags = call i32 @fetestexcept(i32 31)
      call i32 @feclearexcept(i32 5)
      %current = call i64 @llvm.get.fpenv.i64()
      %r0 = insertvalue {i32,i32,i64} poison, i32 %mode, 0
      %r1 = insertvalue {i32,i32,i64} %r0, i32 %flags, 1
      %r = insertvalue {i32,i32,i64} %r1, i64 %current, 2
      ret {i32,i32,i64} %r
    }'''
    program = compile_ir(source)
    for frm in range(8):
        for flags in (0,5,11,31):
            assert evaluate(program, ((frm << 5)|flags,)) == ((frm,flags,(frm << 5)|(flags & 26)),set())


def test_riscv_fcsr_controls_strict_arithmetic_and_atomic_updates():
    source = '''target triple = "riscv64-unknown-linux-gnu"
    @cell = global float 1.0, align 4
    declare void @llvm.set.fpenv.i64(i64)
    declare i64 @llvm.get.fpenv.i64()
    declare float @llvm.experimental.constrained.fadd.f32(float, float, metadata, metadata)
    define {i32, i64} @compute(i64 %env, i1 %atomic) strictfp {
      call void @llvm.set.fpenv.i64(i64 %env)
      %half_ulp = bitcast i32 864026624 to float
      br i1 %atomic, label %rmw, label %add
    rmw:
      %old = atomicrmw fadd ptr @cell, float %half_ulp monotonic, align 4
      %updated = load float, ptr @cell, align 4
      br label %join
    add:
      %sum = call float @llvm.experimental.constrained.fadd.f32(float 1.0, float %half_ulp,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      br label %join
    join:
      %value = phi float [%updated, %rmw], [%sum, %add]
      %bits = bitcast float %value to i32
      %state = call i64 @llvm.get.fpenv.i64()
      %r0 = insertvalue {i32, i64} poison, i32 %bits, 0
      %r = insertvalue {i32, i64} %r0, i64 %state, 1
      ret {i32, i64} %r
    }'''
    program = compile_ir(bitcode(source))
    for atomic in (0,1):
        for frm in range(5):
            env = frm << 5
            expected = 0x3f800001 if frm in (3,4) else 0x3f800000
            assert evaluate(program,(env,atomic)) == ((expected,env|1),set())
        for frm in (5,6,7):
            _,flags = evaluate(program,(frm << 5,atomic))
            assert flags == {'trap.unsupported_rounding_mode'}


@pytest.mark.parametrize('field', ['env','mode'])
def test_riscv_fcsr_poison_write_traps_only_on_taken_path(field):
    source = f'''target triple = "riscv32-unknown-linux-gnu"
    declare void @llvm.set.fp{field}.i32(i32)
    declare i32 @llvm.get.fpenv.i32()
    define i32 @compute(i1 %write) strictfp {{
      br i1 %write, label %update, label %read
    update:
      call void @llvm.set.fp{field}.i32(i32 poison)
      br label %read
    read:
      %value = call i32 @llvm.get.fpenv.i32()
      ret i32 %value
    }}'''
    program = compile_ir(source)
    assert evaluate(program,(0,)) == ((0,),set())
    assert evaluate(program,(1,)) == ((0,),{'trap.undefined_behavior'})


@pytest.mark.parametrize('target,width,error', [
    ('x86_64',32,'requires i256'), ('riscv32',64,'XLEN'), ('riscv64',32,'XLEN'),
])
def test_raw_floating_environment_access_checks_the_target_signature(target,width,error):
    word = f'i{width}'
    source = f'''target triple = "{target}-unknown-linux-gnu"
    declare {word} @llvm.get.fpenv.{word}()
    define {word} @compute() {{
      %state = call {word} @llvm.get.fpenv.{word}()
      ret {word} %state
    }}'''
    with pytest.raises(LLVMError,match=error):
        compile_ir(source)


@pytest.mark.parametrize('level', [0, 1])
def test_clang_save_set_round_and_restore(level, tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    source = '''
    unsigned compute(unsigned left, unsigned right, int mode) {
        int saved = __builtin_flt_rounds();
        float a = __builtin_bit_cast(float, left);
        float b = __builtin_bit_cast(float, right);
        __builtin_set_flt_rounds(mode);
        float first = a + b;
        __builtin_set_flt_rounds(saved);
        float second = a + b;
        return __builtin_bit_cast(unsigned, first) ^ __builtin_bit_cast(unsigned, second);
    }
    '''
    frontend = subprocess.run(
        [clang, f'-O{level}', '-frounding-math', '-ffp-exception-behavior=ignore', '-S', '-emit-llvm', '-x', 'c', '-', '-o', '-'],
        input=source, text=True, capture_output=True,
    )
    if frontend.returncode and '__builtin_set_flt_rounds' in frontend.stderr:
        pytest.skip('Clang rounding builtins unavailable')
    assert frontend.returncode == 0, frontend.stderr
    ir = frontend.stdout
    assert 'round.dynamic' in ir
    with native_vector(tmp_path, ir) as native, font(tmp_path, bitcode(ir), optimize=True) as machine:
        assert set(machine.manifest['floating_bit_intrinsics']) == {
            'llvm.get.rounding', 'llvm.set.rounding', 'llvm.experimental.constrained.fadd.f32',
        }
        for left, right in ((1, 2**-24), (-1, -2**-24), (1, -1), (1 + 2**-23, 2**-24)):
            lhs, rhs = float_bits(left, 32), float_bits(right, 32)
            for mode in range(4):
                assert machine.invoke(lhs, rhs, mode) == native(lhs, rhs, mode)


def test_clang_half_addition_reads_the_runtime_mode(tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    frontend = subprocess.run(
        [clang, '--target=x86_64-unknown-linux-gnu', '-mavx512fp16', '-O1', '-frounding-math',
         '-ffp-exception-behavior=ignore', '-emit-llvm', '-c', '-x', 'c', '-', '-o', '-'],
        input=b'''
        _Float16 compute(_Float16 a, _Float16 b, int mode) {
            int saved = __builtin_flt_rounds();
            __builtin_set_flt_rounds(mode);
            _Float16 result = a + b;
            __builtin_set_flt_rounds(saved);
            return result;
        }
        ''', capture_output=True,
    )
    if frontend.returncode:
        pytest.skip(f'Clang binary16 rounding builtins unavailable: {frontend.stderr.decode().strip()}')
    with font(tmp_path, frontend.stdout, float_entry=True, optimize=True) as machine:
        assert 'llvm.experimental.constrained.fadd.f16' in machine.manifest['floating_bit_intrinsics']
        outputs = [machine.invoke(0x3c00, 0x1000, mode) for mode in range(5)]
        assert outputs == [0x3c00, 0x3c00, 0x3c01, 0x3c00, 0x3c01]
        outputs = [machine.invoke(0x3c00, 0xbc00, mode) for mode in range(5)]
        assert outputs == [0, 0, 0, 0x8000, 0]
