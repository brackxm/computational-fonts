# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Register-only asm goto execution across LLVM callbr successors."""

import ctypes
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_llvm import LLVMError, WasmTrap, compile_ir, evaluate, font


X86 = 'target triple = "x86_64-unknown-linux-gnu"\n'
ARM = 'target triple = "aarch64-unknown-linux-gnu"\n'


def branch_ir(template, constraints='r,!i,~{cc}', arguments='i32 %input', result='void', target=X86):
    return target + f'''
    define i32 @compute(i32 %input) {{
        {"%out = " if result != 'void' else ''}callbr {result} asm sideeffect "{template}", "{constraints}"({arguments})
            to label %fallthrough [label %jump]
    fallthrough:
        ret i32 5
    jump:
        ret i32 9
    }}'''


@pytest.mark.parametrize('binary', [False, True])
@pytest.mark.parametrize('optimize', [False, True])
def test_register_and_immediate_comparisons(binary, optimize, tmp_path):
    source = branch_ir(r'cmpl $$17, $0; je ${1:l}')
    if binary:
        source = bitcode(source)
    with font(tmp_path, source, optimize=optimize) as machine:
        for operand in (0, 16, 18, 0xffffffff):
            assert machine.invoke(operand) == 5
        assert machine.invoke(17) == 9

    source = branch_ir(r'cmpw $1, ${0:w}; jz ${2:l}', 'r,i,!i,~{cc}', 'i32 %input, i16 -1')
    program = compile_ir(source, optimize=optimize)
    assert evaluate(program, (0x8123ffff,)) == ((9,), set())
    assert evaluate(program, (0x00010000,)) == ((5,), set())


@pytest.mark.parametrize('target,template,expected', [
    (ARM, '', 5), (X86, 'nop', 5), (X86, 'jmp ${0:l}', 9), (ARM, 'nop; b ${0:l}', 9),
])
def test_empty_barrier_and_unconditional_jump(target, template, expected):
    source = branch_ir(template, '!i,~{memory}', '', target=target)
    assert evaluate(compile_ir(bitcode(source), optimize=True), (0,)) == ((expected,), set())


def test_conditional_asm_goto_preserves_phi_inputs_and_branch_priority(tmp_path):
    source = X86 + r'''
    define i32 @compute(i32 %i,i32 %end) {
    entry:
        br label %loop
    loop:
        %current = phi i32 [%i,%entry],[%next,%fallthrough]
        callbr void asm sideeffect "testl $0, $0; jz ${2:l}; cmpl $1, $0; jb ${3:l}", "r,r,!i,!i,~{cc}"(
            i32 %current,i32 %end) to label %fallthrough [label %zero,label %less]
    fallthrough:
        %next = sub i32 %current,1
        br label %loop
    zero:
        br label %return
    less:
        br label %return
    return:
        %result = phi i32 [42,%zero],[%current,%less]
        ret i32 %result
    }'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        for args, expected in (((0, 7), 42), ((3, 5), 3), ((4, 0), 42), ((5, 4), 3)):
            assert machine.invoke(*args) == expected


@pytest.mark.parametrize('noundef', ['', 'noundef '])
def test_poison_branch_input_only_traps_when_callbr_is_executed(noundef, tmp_path):
    source = X86 + rf'''
    define i32 @compute(i1 %run) {{
        br i1 %run,label %asm,label %skip
    asm:
        callbr void asm sideeffect "testl $0, $0; je ${{1:l}}", "r,!i,~{{cc}}"(i32 {noundef}poison)
            to label %fallthrough [label %jump]
    skip:
        ret i32 3
    fallthrough:
        %bad = load i32,ptr null
        ret i32 %bad
    jump:
        %bad2 = load i32,ptr null
        ret i32 %bad2
    }}'''
    program = compile_ir(bitcode(source), optimize=True)
    assert evaluate(program, (1,))[1] == {'trap.undefined_behavior'}
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0) == 3
        with pytest.raises(WasmTrap, match='undefined_behavior'):
            machine.invoke(1)


@pytest.mark.parametrize('template,constraints,args,diagnostic', [
    ('je ${0:l}', '!i', '', 'preceding cmp or test'),
    ('jmp .Llocal', '!i', '', 'declared indirect label'),
    ('cmpq $$2147483648, $0; je ${1:l}', 'r,!i', 'i64 0', 'immediate is out of range'),
    ('testw ${0:w}, ${0:w}; je ${1:l}', 'r,!i', 'i8 0', 'register width'),
    ('movl $$0, $0; jmp ${1:l}', 'r,!i', 'i32 %input', 'unsupported asm goto instruction movl'),
    ('', 'm,!i', 'ptr null', 'integer register-width arguments'),
])
def test_asm_goto_rejects_unmodeled_effects(template, constraints, args, diagnostic):
    with pytest.raises(LLVMError, match=diagnostic):
        compile_ir(branch_ir(template, constraints, args))


def test_output_asm_goto_is_rejected_before_lowering():
    source = branch_ir('jmp ${1:l}', '=r,!i', '', result='i32')
    with pytest.raises(LLVMError, match='without outputs'):
        compile_ir(source)


@pytest.mark.parametrize('template,diagnostic', [
    ('tbz ${0:w}, #32, ${1:l}', 'bit test exceeds'),
    ('tbnz ${0:x}, #63, ${1:l}', 'bit test exceeds'),
    ('cbz ${0:x}, ${1:l}', 'zero test exceeds'),
    ('cbnz ${0:w}, label', 'declared indirect label'),
])
def test_aarch64_asm_goto_rejects_invalid_register_tests(template, diagnostic):
    with pytest.raises(LLVMError, match=diagnostic):
        compile_ir(branch_ir(template, 'r,!i', target=ARM))


def test_aarch64_cbnz_and_hexadecimal_bit_index():
    for template, cases in [
        ('cbnz ${0:w}, ${1:l}', [(0, 5), (1, 9), (0x80000000, 9)]),
        ('tbnz ${0:w}, #0x1F, ${1:l}', [(0, 5), (1, 5), (0x80000000, 9)]),
    ]:
        program = compile_ir(branch_ir(template, 'r,!i', target=ARM), optimize=True)
        for operand, expected in cases:
            assert evaluate(program, (operand,)) == ((expected,), set())


@pytest.mark.parametrize('binary', [False, True])
def test_clang_aarch64_asm_goto_register_and_bit_tests(binary, tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    source = r'''
    unsigned compute(unsigned long long word, unsigned long long flags) {
        asm goto("cbz %w0, %l[zero]\n\ttbnz %x1, #63, %l[high]\n\ttbz %w1, #3, %l[clear]"
            : : "r"(word), "r"(flags) : : zero, high, clear);
        return 5;
    zero: return 7;
    high: return 9;
    clear: return 11;
    }
    '''
    result = subprocess.run(
        [clang, '--target=aarch64-unknown-linux-gnu', '-O1', '-emit-llvm',
         '-c' if binary else '-S', '-x', 'c', '-', '-o', '-'],
        input=source.encode(), capture_output=True, check=True,
    )
    ir = result.stdout if binary else result.stdout.decode()
    with font(tmp_path, ir, optimize=True) as machine:
        for args, expected in (
            ((1 << 32, 1 << 63), 7), ((1, 1 << 63), 9), ((1, 0), 11), ((1, 8), 5),
        ):
            assert machine.invoke(*args) == expected


def test_clang_asm_goto_matches_native_condition_codes(tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    target = llvm.get_triple_parts(llvm.get_default_triple())
    if (target.Arch, target.OS) != ('x86_64', 'linux'):
        pytest.skip('native x86-64 Linux assembler required')
    conditions = ('jo', 'jno', 'jc', 'jnc', 'jz', 'jnz', 'jbe', 'ja', 'js', 'jns', 'jpe',
                  'jpo', 'jl', 'jge', 'jle', 'jg')
    cases = []
    for i, instruction in enumerate(conditions):
        cases.append(f'''case {i}:
            asm goto("cmpl %1, %0\\n\\t{instruction} %l[taken]" : : "r"(left), "r"(right) : "cc" : taken);
            return 0;''')
    source = '''
    unsigned compute(unsigned left, unsigned right, unsigned operation) {
        switch (operation) {
    ''' + '\n'.join(cases) + '''
        default: return 2;
        }
    taken: return 1;
    }
    '''
    bitcode_path = tmp_path / 'goto.bc'
    base = [clang, '-x', 'c', '-']
    compiled = subprocess.run(base + ['-O1', '-emit-llvm', '-c', '-o', str(bitcode_path)],
                              input=source, text=True, capture_output=True)
    assert compiled.returncode == 0, compiled.stderr
    library = tmp_path / 'goto.so'
    subprocess.run(base + ['-O1', '-shared', '-fPIC', '-o', str(library)], input=source, text=True,
                   capture_output=True, check=True)
    native = ctypes.CDLL(str(library)).compute
    native.argtypes = [ctypes.c_uint32] * 3
    native.restype = ctypes.c_uint32
    program = compile_ir(bitcode_path, optimize=True)
    pairs = [(0, 0), (0, 1), (1, 0), (1, 256), (256, 0), (0x80000000, 1), (0x7fffffff, 0xffffffff),
             (0xffffffff, 1), (0, 0x80000000), (0x80000000, 0)]
    for operation in range(len(conditions) + 1):
        for a, b in pairs:
            assert evaluate(program, (a, b, operation)) == ((native(a, b, operation),), set())
