# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""IEEE status flags from constrained rounded LLVM operations."""

from fractions import Fraction
import random
import shutil
import struct
import subprocess

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_floating_integer import float_bits
from test_llvm import compile_ir, evaluate, font
from test_vectors import native_vector


X86 = 'x86_64'
INVALID, DIVBYZERO, OVERFLOW, UNDERFLOW, INEXACT = 1, 4, 8, 16, 32
EXTREMA = ('minnum', 'maxnum', 'minimum', 'maximum')


def status_ir(operation, *, behavior='strict', rounding='dynamic', arch=X86, attributes=''):
    # Each entry takes and returns raw bits so host FP modes cannot affect the test.
    name, arguments = {
        'fptrunc': ('fptrunc.f16.f32', [('float', 32)]),
        'ldexp': ('ldexp.f16.i32', [('half', 16), ('i32', 32)]),
    }.get(operation, (operation + '.f16', [('half', 16)] * (3 if operation in ('fma', 'fmuladd') else 2)))
    source_args = ','.join(f'i{width} %bits{i}' for i, (_, width) in enumerate(arguments))
    cast_args = '\n'.join(f'%arg{i} = bitcast i{width} %bits{i} to {typ}'
                          for i, (typ, width) in enumerate(arguments) if typ != f'i{width}')
    types = ','.join(typ for typ, _ in arguments)
    operands = ','.join(f'{typ} %{"bits" if typ == f"i{width}" else "arg"}{i}'
                        for i, (typ, width) in enumerate(arguments))
    if operation not in EXTREMA:
        types += ',metadata'
        operands += f',metadata !"round.{rounding}"'
    return f'''
    target triple = "{arch}-unknown-linux-gnu"
    declare void @llvm.set.rounding(i32)
    declare i32 @fetestexcept(i32)
    declare half @llvm.experimental.constrained.{name}({types},metadata)
    define {{i16,i32}} @compute({source_args},i32 %mode) strictfp {attributes} {{
        call void @llvm.set.rounding(i32 %mode)
        {cast_args}
        %result = call half @llvm.experimental.constrained.{name}({operands},metadata !"fpexcept.{behavior}") strictfp
        %bits = bitcast half %result to i16
        %flags = call i32 @fetestexcept(i32 -1)
        %low = insertvalue {{i16,i32}} poison,i16 %bits,0
        %out = insertvalue {{i16,i32}} %low,i32 %flags,1
        ret {{i16,i32}} %out
    }}'''


def reference_flags(exact, mode):
    if exact == 0:
        return 0
    magnitude = abs(exact)
    exponent = magnitude.numerator.bit_length() - magnitude.denominator.bit_length()
    if magnitude < Fraction(2)**exponent:
        exponent -= 1

    def rounded(unit):
        units = magnitude / unit
        whole, tail = divmod(units.numerator, units.denominator)
        if mode in (1, 4):
            comparison = 2 * tail - units.denominator
            whole += int(comparison > 0 or (comparison == 0 and (mode == 4 or whole % 2)))
        elif mode == (3 if exact < 0 else 2):
            whole += int(tail != 0)
        return whole * unit

    unbounded = rounded(Fraction(2)**(exponent - 10))
    if unbounded >= 2**16:
        return OVERFLOW | INEXACT
    if rounded(Fraction(2)**max(exponent - 10, -24)) == magnitude:
        return 0
    return INEXACT | (UNDERFLOW if unbounded < Fraction(2)**-14 else 0)


@pytest.mark.parametrize('operation,exact', [
    ('fadd', lambda a, b, z: a + b),
    ('fsub', lambda a, b, z: a - b),
    ('fmul', lambda a, b, z: a * b),
    ('fdiv', lambda a, b, z: a / b if b else None),
    ('fma', lambda a, b, z: a * b + z),
    ('fmuladd', lambda a, b, z: a * b + z),
    ('ldexp', lambda a, b, z: a * Fraction(2)**b),
])
def test_binary16_flags_match_exact_arithmetic(operation, exact):
    program = compile_ir(bitcode(status_ir(operation)), optimize=True)
    rng = random.Random(821)
    boundaries = (0, 1, 2, 0x3ff, 0x400, 0x401, 0x3555, 0x3bff, 0x3c00, 0x3c01, 0x4000,
                  0x7bfe, 0x7bff, 0x8000, 0x8001, 0x8400, 0xbc00, 0xfbff)
    samples = [tuple(rng.choice(boundaries) for _ in range(3)) for _ in range(192)]
    samples += [tuple(rng.randrange(0x7c00) | (rng.randrange(2) << 15) for _ in range(3)) for _ in range(96)]
    # The exact sum can be finite even if the intermediate product would overflow.
    samples.append((0x7bff, 0x4000, 0xfbff))
    for a, b, z in samples:
        operands = (a, b, z) if operation in ('fma', 'fmuladd') else (a, b)
        values = [Fraction(struct.unpack('<e', bits.to_bytes(2, 'little'))[0]) for bits in (a, b, z)]
        if operation == 'ldexp':
            power = b % 97 - 48
            operands = (a, power & 0xffffffff)
            values[1] = power
        value = exact(*values)
        for mode in range(5):
            flags = (DIVBYZERO if values[0] else INVALID) if value is None else reference_flags(value, mode)
            result, traps = evaluate(program, (*operands, mode))
            assert not traps and result[-1] == flags, (operation, operands, mode, result, flags)


@pytest.mark.parametrize('operation,cases', [
    ('fadd', [((0x7c00, 0xfc00), INVALID), ((0x7c01, 0), INVALID), ((0x7e00, 0x7c00), 0)]),
    ('fsub', [((0x7c00, 0x7c00), INVALID), ((0x7c00, 0xfc00), 0)]),
    ('fmul', [((0, 0xfc00), INVALID), ((0x7c01, 0), INVALID), ((0x7e00, 0x7c00), 0)]),
    ('fdiv', [((0x3c00, 0x8000), DIVBYZERO), ((0, 0), INVALID), ((0xfc00, 0x7c00), INVALID),
              ((0x7c00, 0), 0), ((0x7e00, 0), 0), ((0x7c01, 0), INVALID)]),
    ('frem', [((0x7c00, 0x4000), INVALID), ((0x3c00, 0), INVALID), ((0x3c00, 0x7c01), INVALID),
              ((0x7c00, 0x7e00), 0), ((0x7e00, 0), 0), ((0x0400, 0x03ff), 0)]),
    ('fma', [((0, 0x7c00, 0x7e00), 0), ((0, 0x7c00, 0), INVALID),
             ((0x7c00, 0x3c00, 0xfc00), INVALID), ((0x7c00, 0x7e00, 0xfc00), 0),
             ((0, 0, 0x7c01), INVALID)]),
    ('ldexp', [((0x7c01, 0), INVALID), ((0x7e00, 0x7fffffff), 0), ((0x7c00, 0x80000000), 0),
               ((0x3c00, 0x80000000), UNDERFLOW | INEXACT), ((0x3c00, 0x7fffffff), OVERFLOW | INEXACT)]),
])
def test_arithmetic_special_values_with_all_exception_behaviors(operation, cases):
    for behavior in ('strict', 'maytrap', 'ignore'):
        program = compile_ir(bitcode(status_ir(operation, behavior=behavior)), optimize=True)
        for inputs, flags in cases:
            result, traps = evaluate(program, (*inputs, 1))
            assert not traps and result[-1] == (flags if behavior != 'ignore' else 0)


@pytest.mark.parametrize('operation', EXTREMA)
def test_extrema_raise_invalid_only_for_signaling_nan(operation):
    program = compile_ir(status_ir(operation, behavior='maytrap'), optimize=True)
    assert evaluate(program, (0xfc01, 0x3c00, 1)) == ((0x7e00, INVALID), set())
    expected = 0x3c00 if operation.endswith('num') else 0x7e00
    assert evaluate(program, (0x3c00, 0xfe01, 1)) == ((expected, 0), set())
    sign = 0x8000 if operation.startswith('min') else 0
    assert evaluate(program, (0, 0x8000, 1)) == ((sign, 0), set())


@pytest.mark.parametrize('arch,expected,invalid', [
    (X86, 32, 0), ('aarch64', 24, 1), ('riscv64', 1, 16), ('loongarch64', 0x10000, 0x100000),
])
def test_tininess_and_quiet_nan_follow_target_defaults(arch, expected, invalid):
    # Below the smallest half normal but rounds up at binary16 precision even with an unbounded exponent.
    value = float_bits(2**-14 - 2**-27, 32)
    truncation = compile_ir(status_ir('fptrunc', arch=arch), optimize=True)
    assert evaluate(truncation, (value, 1)) == ((0x0400, expected), set())
    fused = compile_ir(status_ir('fma', arch=arch), optimize=True)
    assert evaluate(fused, (0, 0x7c00, 0x7e00, 1)) == ((0x7e00, invalid), set())


def test_narrowing_binary16_flags_at_the_subnormal_and_overflow_boundaries():
    program = compile_ir(status_ir('fptrunc'), optimize=True)
    cases = [0.0, -0.0, 2**-149, 2**-25, 2**-24, 2**-14 - 2**-24, 2**-14 - 2**-25,
             2**-14 - 2**-26, 2**-14 - 2**-27, 2**-14, 65504, 65519, 65520, 65536]
    for mode in range(5):
        for case in cases:
            for value in (case, -case):
                flags = reference_flags(Fraction(value), mode)
                assert evaluate(program, (float_bits(value, 32), mode))[0][-1] == flags
        for bits, flags in ((0x7f800000, 0), (0x7fc00001, 0), (0x7f800001, INVALID)):
            assert evaluate(program, (bits, mode))[0][-1] == flags


def test_status_only_vector_division_accumulates_defined_active_lanes(tmp_path):
    source = '''
    target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare <4 x half> @llvm.experimental.constrained.fdiv.v4f16(<4 x half>,<4 x half>,metadata,metadata)
    define i32 @compute(<4 x i16> %left,<4 x i16> %right,i1 %run) strictfp {
        br i1 %run,label %divide,label %read
    divide:
        %a = bitcast <4 x i16> %left to <4 x half>
        %b = bitcast <4 x i16> %right to <4 x half>
        %masked = insertelement <4 x half> %a,half poison,i32 3
        %result = call <4 x half> @llvm.experimental.constrained.fdiv.v4f16(<4 x half> %masked,
            <4 x half> %b,metadata !"round.tonearest",metadata !"fpexcept.strict") strictfp
        br label %read
    read:
        %flags = call i32 @fetestexcept(i32 -1)
        ret i32 %flags
    }'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        inputs = (0x3c00, 0x3c00, 0, 0x7c01, 0, 0x4200, 0, 0)
        assert machine.invoke(*inputs, 0) == 0
        assert machine.invoke(*inputs, 1) == INVALID | DIVBYZERO | INEXACT
        assert machine.invoke(0x3c00, 0x3c00, 0, 0x7c01, 0x3c00, 0x3c00, 0x3c00, 0, 1) == 0


def test_flushed_subnormal_operand_participates_as_zero():
    attributes = '"denormal-fp-math"="ieee,preserve-sign"'
    division = compile_ir(status_ir('fdiv', attributes=attributes))
    assert evaluate(division, (0x8001, 0, 1)) == ((0x7e00, INVALID), set())
    assert evaluate(division, (0x3c00, 0x8001, 1)) == ((0xfc00, DIVBYZERO), set())
    truncation = compile_ir(status_ir('fptrunc', attributes=attributes))
    assert evaluate(truncation, (0x80000001, 1)) == ((0x8000, 0), set())


def test_widened_binary64_remainder_observes_domain_errors():
    source = '''
    target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare double @llvm.experimental.constrained.fpext.f64.f32(float,metadata)
    declare double @llvm.experimental.constrained.frem.f64(double,double,metadata,metadata)
    define i32 @compute(i32 %left,i32 %right) strictfp {
        %a = bitcast i32 %left to float
        %b = bitcast i32 %right to float
        %wide_a = call double @llvm.experimental.constrained.fpext.f64.f32(
            float %a,metadata !"fpexcept.ignore") strictfp
        %wide_b = call double @llvm.experimental.constrained.fpext.f64.f32(
            float %b,metadata !"fpexcept.ignore") strictfp
        %remainder = call double @llvm.experimental.constrained.frem.f64(double %wide_a,
            double %wide_b,metadata !"round.tonearest",metadata !"fpexcept.strict") strictfp
        %flags = call i32 @fetestexcept(i32 -1)
        ret i32 %flags
    }'''
    program = compile_ir(bitcode(source), optimize=True)
    for left, right, flags in ((0x7f800000, 0x3f800000, INVALID), (0x3f800000, 0, INVALID),
                               (0x7f800000, 0x7fc00001, 0), (0x7f800001, 0, 0),
                               (0x00800000, 0x007fffff, 0)):
        assert evaluate(program, (left, right)) == ((flags,), set())


def test_clang_strict_division_and_narrowing_match_native_x86_flags(tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    source = '''
    #include <fenv.h>
    #pragma STDC FENV_ACCESS ON

    unsigned long long compute(unsigned long long input, unsigned divisor, int rounding, int narrow) {
        int mode = fegetround();
        fexcept_t saved;
        fegetexceptflag(&saved, FE_ALL_EXCEPT);
        feclearexcept(FE_ALL_EXCEPT);
        fesetround(rounding);
        float result;
        if (narrow) {
            result = (float)__builtin_bit_cast(double, input);
        } else {
            float a = __builtin_bit_cast(float, (unsigned)input);
            float b = __builtin_bit_cast(float, divisor);
            result = a / b;
        }
        unsigned flags = fetestexcept(FE_ALL_EXCEPT);
        fesetround(mode);
        fesetexceptflag(&saved, FE_ALL_EXCEPT);
        return ((unsigned long long)flags << 32) | __builtin_bit_cast(unsigned, result);
    }
    '''
    frontend = subprocess.run([clang, '-O1', '-S', '-emit-llvm', '-x', 'c', '-', '-o', '-'],
                              input=source, text=True, capture_output=True)
    if frontend.returncode and ('file not found' in frontend.stderr or 'FENV_ACCESS' in frontend.stderr):
        pytest.skip('Clang strict floating-point environment unavailable')
    assert frontend.returncode == 0, frontend.stderr
    source = frontend.stdout
    with llvm.parse_assembly(source) as module:
        target = llvm.get_triple_parts(module.triple)
    if (target.Arch, target.OS, target.Env) != (X86, 'linux', 'gnu'):
        pytest.skip('native GNU x86-64 status ABI required')

    with native_vector(tmp_path, source, link_flags=('-lm',)) as native, font(
        tmp_path, bitcode(source), optimize=True,
    ) as machine:
        assert set(machine.manifest['floating_bit_intrinsics']) == {
            'llvm.experimental.constrained.fdiv.f32', 'llvm.experimental.constrained.fptrunc.f32.f64',
        }
        divisions = [(1, 0), (-1, 0), (0, -1), (1, 3), (1, 2), (2**-126, 2), (2**-126, 3),
                     (2**-149, 2), (2**127, 0.25)]
        narrowings = [float.fromhex(value) for value in (
            '0x1.fffffcp-127', '0x1.fffffep-127', '0x1.fffffdp-127', '0x1.ffffffp-127',
            '0x1.ffffff8p-127', '0x1p-151', '0x1p-149', '0x1.ffffffp+127', '0x1p+128',
        )]
        for mode in (0, 0x400, 0x800, 0xc00):
            for left, right in divisions:
                args = (float_bits(left, 32), float_bits(right, 32), mode, 0)
                assert machine.invoke(*args) == native(*args), args
            for value in narrowings:
                for sign in (1, -1):
                    args = (float_bits(sign * value, 64), 0, mode, 1)
                    assert machine.invoke(*args) == native(*args), args
