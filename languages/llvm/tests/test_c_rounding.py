# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""C floating-point rounding calls share LLVM's per-shape rounding state."""

import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_floating_integer import float_bits
from test_llvm import LLVMError, compile_ir, evaluate, font
from test_vectors import native_vector


ROUND_TRIP = '''
declare i32 @fegetround()
declare i32 @fesetround(i32)
declare void @llvm.set.rounding(i32)
declare i32 @llvm.get.rounding()
declare half @llvm.experimental.constrained.fadd.f16(half, half, metadata, metadata)
define {i32,i32,i32,i32,i16} @compute(i32 %initial,i32 %requested) strictfp {
    call void @llvm.set.rounding(i32 %initial)
    %before = call i32 @fegetround()
    %status = call i32 @fesetround(i32 %requested)
    %after = call i32 @fegetround()
    %llvm_mode = call i32 @llvm.get.rounding()
    %sum = call half @llvm.experimental.constrained.fadd.f16(half 0xH3C00,half 0xH1000,
        metadata !"round.dynamic",metadata !"fpexcept.ignore") strictfp
    %bits = bitcast half %sum to i16
    %r0 = insertvalue {i32,i32,i32,i32,i16} poison,i32 %before,0
    %r1 = insertvalue {i32,i32,i32,i32,i16} %r0,i32 %status,1
    %r2 = insertvalue {i32,i32,i32,i32,i16} %r1,i32 %after,2
    %r3 = insertvalue {i32,i32,i32,i32,i16} %r2,i32 %llvm_mode,3
    %r = insertvalue {i32,i32,i32,i32,i16} %r3,i16 %bits,4
    ret {i32,i32,i32,i32,i16} %r
}
'''


@pytest.mark.parametrize('target,encodings,failure', [
    ('i686-unknown-linux-gnu', (0xc00, 0, 0x800, 0x400, -1), 1),
    ('x86_64-unknown-linux-gnu', (0xc00, 0, 0x800, 0x400, -1), 1),
    ('x86_64-unknown-linux-gnux32', (0xc00, 0, 0x800, 0x400, -1), 1),
    ('amd64-unknown-linux-gnu', (0xc00, 0, 0x800, 0x400, -1), 1),
    ('x86_64-unknown-linux-musl', (0xc00, 0, 0x800, 0x400, -1), -1),
    ('aarch64-unknown-linux-gnu', (0xc00000, 0, 0x400000, 0x800000, -1), 1),
    ('arm64-unknown-linux-gnu', (0xc00000, 0, 0x400000, 0x800000, -1), 1),
    ('riscv64-unknown-linux-gnu', (1, 0, 3, 2, 4), None),
    ('loongarch64-unknown-linux-gnu', (0x100, 0, 0x200, 0x300, -1), 1),
])
def test_c_rounding_translates_all_native_modes_and_leaves_state_after_failure(target, encodings, failure):
    source = f'target triple = "{target}"\n' + ROUND_TRIP
    program = compile_ir(bitcode(source), optimize=True)
    assert program.metadata['fenv_library_calls'] == ['fegetround', 'fesetround']
    assert program.metadata['optimization_skipped']['reason'] == 'floating-bit-operations'
    mask = 0xffffffff
    sums = (0x3c00, 0x3c00, 0x3c01, 0x3c00, 0x3c01)
    for initial, before in enumerate(encodings):
        before &= mask
        for mode, requested in enumerate(encodings[:4]):
            expected = (before, 0, requested, mode, sums[mode])
            assert evaluate(program, (initial, requested)) == (expected, set())
        for requested in (4, 0x1000000, -1):
            status = (requested if failure is None else failure) & mask
            expected = (before, status, before, initial, sums[initial])
            assert evaluate(program, (initial, requested & mask)) == (expected, set())


def test_c_rounding_side_effects_are_predicated_during_indirect_dispatch(tmp_path):
    source = '''
    target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fesetround(i32 noundef)
    declare i32 @llvm.get.rounding()
    define internal i32 @unused(i32 %arg) {
        ret i32 77
    }
    define {i32,i32} @compute(i1 %change,i32 %mode) strictfp {
        %target = select i1 %change,ptr @fesetround,ptr @unused
        %status = call i32 %target(i32 %mode)
        %after = call i32 @llvm.get.rounding()
        %r0 = insertvalue {i32,i32} poison,i32 %status,0
        %r = insertvalue {i32,i32} %r0,i32 %after,1
        ret {i32,i32} %r
    }
    '''
    with font(tmp_path, source, function='compute', optimize=True) as machine:
        assert machine.manifest['fenv_library_calls'] == ['fesetround']
        assert machine.invoke(1, 0x400) == (0, 3)
        assert machine.invoke(0, 0x800) == (77, 1)
        assert machine.invoke(1, 0x401) == (1, 1)
    poison = source.replace('%target(i32 %mode)', '%target(i32 poison)')
    program = compile_ir(poison, function='compute')
    assert evaluate(program, (0, 0)) == ((77, 1), set())
    assert evaluate(program, (1, 0))[1] == {'trap.undefined_behavior'}


@pytest.mark.parametrize('triple,target_abi', [
    ('unknown-unknown-unknown', ''),
    ('x86_64-pc-linux-android', ''),
    ('riscv64-unknown-linux-gnu', 'lp64'),
    ('loongarch64-unknown-linux-gnu', 'lp64s'),
])
def test_c_rounding_requires_a_known_target_libc_profile(triple, target_abi):
    source = f'target triple = "{triple}"\n' + ROUND_TRIP
    if target_abi:
        source += f'\n!llvm.module.flags = !{{!0}}\n!0 = !{{i32 1, !"target-abi", !"{target_abi}"}}\n'
    with pytest.raises(LLVMError, match='supported target libc ABI'):
        compile_ir(source)


def test_defined_c_rounding_function_keeps_its_body_and_call_effects(tmp_path):
    source = '''
    declare i32 @llvm.get.rounding()
    define i32 @fesetround(i32 %arg) { ret i32 %arg }
    define {i32,i32} @compute(i32 %mode) {
        %status = call i32 @fesetround(i32 %mode)
        %current = call i32 @llvm.get.rounding()
        %r0 = insertvalue {i32,i32} poison,i32 %status,0
        %r = insertvalue {i32,i32} %r0,i32 %current,1
        ret {i32,i32} %r
    }
    '''
    with font(tmp_path, bitcode(source), function='compute', optimize=True) as machine:
        assert machine.manifest['optimization_skipped'] == {
            'reason': 'custom-library-definitions', 'functions': ['fesetround'],
        }
        assert machine.invoke(0x800) == (0x800, 1)


@pytest.mark.parametrize('level', [0, 1])
def test_clang_standard_fenv_rounding_matches_native(level, tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    source = '''
    #include <fenv.h>
    #include <math.h>

    unsigned long long compute(unsigned left, unsigned right, int mode) {
        int saved = fegetround();
        fesetround(FE_DOWNWARD);
        int status = fesetround(mode);
        unsigned result;
        if (status) {
            result = (unsigned)fegetround();
        } else {
            float a = __builtin_bit_cast(float, left);
            float b = __builtin_bit_cast(float, right);
            result = __builtin_bit_cast(unsigned, nearbyintf(a + b));
        }
        fesetround(saved);
        return ((unsigned long long)(unsigned)status << 32) | result;
    }
    '''
    frontend = subprocess.run(
        [clang, f'-O{level}', '-frounding-math', '-ffp-exception-behavior=ignore',
         '-S', '-emit-llvm', '-x', 'c', '-', '-o', '-'],
        input=source, capture_output=True, text=True,
    )
    if frontend.returncode and 'file not found' in frontend.stderr:
        pytest.skip('C floating-point headers unavailable')
    assert frontend.returncode == 0, frontend.stderr
    ir = frontend.stdout
    with llvm.parse_assembly(ir) as module:
        target = llvm.get_triple_parts(module.triple)
    if (target.Arch, target.OS, target.Env) != ('x86_64', 'linux', 'gnu'):
        pytest.skip('native GNU x86-64 C rounding profile required')
    with native_vector(tmp_path, ir, link_flags=('-lm',)) as native, font(
        tmp_path, bitcode(ir) if level else ir, optimize=True,
    ) as machine:
        assert machine.manifest['fenv_library_calls'] == ['fegetround', 'fesetround']
        for left, right in ((0.5, 2**-25), (-0.5, -2**-25), (-0.75, 0.0), (1.5, 0.0), (2.5, 0.0)):
            a, b = float_bits(left, 32), float_bits(right, 32)
            for mode in (0, 0x400, 0x800, 0xc00, 4, 0x401, 0xffffffff):
                expected = native(a, b, mode)
                if mode in (4, 0x401, 0xffffffff):
                    assert expected == (1 << 32) | 0x400
                assert machine.invoke(a, b, mode) == expected
