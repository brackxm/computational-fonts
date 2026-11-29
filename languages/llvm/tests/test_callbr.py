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
    ('movl $$0, $0; jmp ${1:l}', 'r,!i', 'i32 %input', 'full output register'),
    ('', 'm,!i', 'ptr null', 'integer register-width arguments'),
])
def test_asm_goto_rejects_unmodeled_effects(template, constraints, args, diagnostic):
    with pytest.raises(LLVMError, match=diagnostic):
        compile_ir(branch_ir(template, constraints, args))


@pytest.mark.parametrize('target,template', [
    (X86, 'addl $$1, $0; jz ${1:l}'),
    (ARM, 'cbz ${0:w}, ${1:l}'),
])
def test_asm_goto_rejects_reading_an_uninitialized_output(target, template):
    source = branch_ir(template, '=r,!i', '', result='i32', target=target)
    with pytest.raises(LLVMError, match='reads a write-only output before assigning it'):
        compile_ir(source)


def test_tied_output_can_be_read_through_its_matching_operand():
    source = X86 + r'''
    define i32 @compute(i32 %input) {
        %result = callbr i32 asm "addl $$1, $1; jz ${2:l}; subl $$2, $0", "=r,0,!i,~{cc}"(i32 %input)
            to label %fallthrough [label %jump]
    fallthrough:
        ret i32 %result
    jump:
        %branch = phi i32 [%result, %0]
        ret i32 %branch
    }'''
    program = compile_ir(source, optimize=True)
    for value, expected in ((0xffffffff, 0), (0, 0xffffffff), (18, 17)):
        assert evaluate(program, (value,)) == ((expected,), set())


def test_early_clobber_output_keeps_other_input_registers_available():
    source = X86 + r'''
    define i32 @compute(i32 %input, i32 %other) {
        %result = callbr i32 asm "subl $1, $0; addl $1, $0; jz ${3:l}", "=&r,r,0,!i,~{cc}"(
            i32 %other, i32 %input) to label %fallthrough [label %jump]
    fallthrough:
        ret i32 %result
    jump:
        ret i32 42
    }'''
    program = compile_ir(source, optimize=True)
    assert evaluate(program, (0, 1)) == ((42,), set())
    assert evaluate(program, (73, 73)) == ((73,), set())


@pytest.mark.parametrize('template,diagnostic', [
    ('movw $$1, ${0:w}', 'full output register'),
    ('movl $$1, $1', 'full output register'),
    ('movl $$1, $0; cmpl $1, $0; je ${3:l}', 'early-clobber output'),
    ('movl $$1, $0; je ${3:l}', 'preceding cmp or test'),
])
def test_output_asm_goto_rejects_unmodeled_register_writes(template, diagnostic):
    with pytest.raises(LLVMError, match=diagnostic):
        compile_ir(branch_ir(template, '=r,r,0,!i', 'i32 %input, i32 4', result='i32'))


@pytest.mark.parametrize('template,trap', [('jmp ${2:l}', True), ('movl $$42, $0; jmp ${2:l}', False)])
def test_tied_register_output_noundef_is_checked_on_selected_edges(template, trap):
    source = X86 + rf'''
    define i32 @compute(i1 %run) {{
        br i1 %run, label %asm, label %skip
    asm:
        %result = callbr noundef i32 asm sideeffect "{template}", "=r,0,!i"(i32 poison)
            to label %fallthrough [label %jump]
    fallthrough:
        unreachable
    jump:
        ret i32 %result
    skip:
        ret i32 3
    }}'''
    program = compile_ir(bitcode(source), optimize=True)
    assert evaluate(program, (0,)) == ((3,), set())
    if trap:
        assert evaluate(program, (1,))[1] == {'trap.undefined_behavior'}
    else:
        assert evaluate(program, (1,)) == ((42,), set())


def test_separate_outputs_capture_the_registers_at_each_exit():
    source = X86 + r'''
    %registers = type { i32, i32 }
    define %registers @compute(i32 %input) {
        %result = callbr %registers asm "movl $2, $0; testl $0, $0; jz ${3:l}; movl $$71, $1",
            "=r,=r,r,!i,~{cc}"(i32 %input) to label %fallthrough [label %jump]
    fallthrough:
        ret %registers %result
    jump:
        ret %registers %result
    }'''
    program = compile_ir(bitcode(source), optimize=True)
    assert evaluate(program, (0,)) == ((0, 0), set())
    assert evaluate(program, (31,)) == ((31, 71), set())


def test_aggregate_noundef_checks_all_output_registers():
    source = X86 + r'''
    define i32 @compute(i32 %input) {
        %result = callbr noundef {i32, i32} asm "testl $2, $2; jz ${5:l}; movl $$71, $1",
            "=r,=r,r,0,1,!i,~{cc}"(i32 %input, i32 42, i32 poison)
            to label %fallthrough [label %jump]
    fallthrough:
        %first = extractvalue {i32,i32} %result, 0
        ret i32 %first
    jump:
        ret i32 17
    }'''
    program = compile_ir(source)
    assert evaluate(program, (0,))[1] == {'trap.undefined_behavior'}
    assert evaluate(program, (1,)) == ((42,), set())


@pytest.mark.parametrize('template,diagnostic', [
    ('tbz ${0:w}, #32, ${1:l}', 'bit test exceeds'),
    ('tbnz ${0:x}, #63, ${1:l}', 'bit test exceeds'),
    ('cbz ${0:x}, ${1:l}', 'zero test exceeds'),
    ('cbnz ${0:w}, label', 'declared indirect label'),
    ('b.eq ${1:l}', 'preceding cmp, cmn, or tst'),
    ('cmp ${0:w}, #4096', 'requires a 12-bit immediate'),
    ('cmn ${0:w}, #1, lsl #13', 'requires a 12-bit immediate'),
    ('tst ${0:w}, #0x80000005', 'requires an encodable AArch64 bitmask'),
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


def clang_aarch64_ir(source, binary):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    result = subprocess.run(
        [clang, '--target=aarch64-unknown-linux-gnu', '-O1', '-emit-llvm',
         '-c' if binary else '-S', '-x', 'c', '-', '-o', '-'],
        input=source.encode(), capture_output=True, check=True,
    )
    return result.stdout if binary else result.stdout.decode()


@pytest.mark.parametrize('binary', [False, True])
def test_clang_aarch64_asm_goto_register_and_bit_tests(binary, tmp_path):
    source = r'''
    unsigned compute(unsigned long long word, unsigned long long flags) {
        unsigned result;
        asm goto("mov %w0, %w1\n\tcbz %w1, %l[zero]\n\ttbnz %x2, #63, %l[high]\n\ttbz %w2, #3, %l[clear]"
            : "=&r"(result) : "r"(word), "r"(flags) : : zero, high, clear);
        return result ^ 5;
    zero: return result ^ 7;
    high: return result ^ 9;
    clear: return result ^ 11;
    }
    '''
    ir = clang_aarch64_ir(source, binary)
    with font(tmp_path, ir, optimize=True) as machine:
        for args, expected in (
            ((1 << 32, 1 << 63), 7), ((1, 1 << 63), 8), ((3, 0), 8), ((1, 8), 4),
        ):
            assert machine.invoke(*args) == expected


@pytest.mark.parametrize('binary', [False, True])
def test_clang_aarch64_asm_goto_uses_latest_arithmetic_flags(binary, tmp_path):
    source = r'''
    unsigned compute(unsigned left, unsigned right) {
        asm goto("cmp %w0, %w1\n\tb.lt %l[less]\n\tcmn %w0, #1, lsl #12\n\tb.cs %l[carry]"
                 "\n\ttst %w0, %w1\n\tb.mi %l[negative]\n\ttst %w1, #0x55555555\n\tb.eq %l[clear]"
                  : : "r"(left), "r"(right) : "cc" : less, carry, negative, clear);
        return 0;
    less: return 1;
    carry: return 2;
    negative: return 3;
    clear: return 4;
    }
    '''
    with font(tmp_path, clang_aarch64_ir(source, binary), optimize=True) as machine:
        for args, expected in (
            ((2, 3), 1), ((0xfffff000, 0x80000000), 2), ((0x80000000, 0x80000000), 3),
            ((6, 2), 4), ((6, 3), 0),
        ):
            assert machine.invoke(*args) == expected


@pytest.mark.parametrize('operation', ['cmp', 'cmn', 'tst'])
@pytest.mark.parametrize('width', [32, 64])
def test_aarch64_flag_predicates_match_integer_arithmetic(operation, width):
    register = 'w' if width == 32 else 'x'
    sign = 1 << (width - 1)
    mask = (1 << width) - 1
    scenarios = []
    for left, right in ((0, 0), (0, 1), (1, 0), (sign, 1), (sign - 1, 1), (sign, sign),
                        (mask, 1), (mask, mask), (sign - 1, mask), (1, mask)):
        signed_left = left if left < sign else left - (1 << width)
        signed_right = right if right < sign else right - (1 << width)
        if operation == 'cmp':
            exact = signed_left - signed_right
            carry = left >= right
        elif operation == 'cmn':
            exact = signed_left + signed_right
            carry = left + right > mask
        else:
            exact = signed_left & signed_right
            carry = False
        negative = bool(exact & sign)
        overflow = operation != 'tst' and not -sign <= exact < sign
        zero = (exact & mask) == 0
        less = negative != overflow
        scenarios.append(((left, right), {
            'al': True, 'eq': zero, 'ne': not zero, 'cs': carry, 'hs': carry,
            'cc': not carry, 'lo': not carry, 'hi': carry and not zero, 'ls': not carry or zero,
            'mi': negative, 'pl': not negative, 'vs': overflow, 'vc': not overflow,
            'lt': less, 'ge': not less, 'le': less or zero, 'gt': not less and not zero,
        }))
    for condition in scenarios[0][1]:
        source = ARM + f'''
        define i1 @compute(i{width} %left, i{width} %right) {{
            callbr void asm sideeffect "{operation} ${{0:{register}}}, ${{1:{register}}}; b.{condition} ${{2:l}}",
                "r,r,!i,~{{cc}}"(i{width} %left, i{width} %right) to label %fallthrough [label %jump]
        fallthrough:
            ret i1 false
        jump:
            ret i1 true
        }}'''
        program = compile_ir(source, optimize=True)
        for args, expected in scenarios:
            assert evaluate(program, args) == ((int(expected[condition]),), set())


def test_aarch64_tied_output_reaches_both_successors():
    source = ARM + r'''
    define i32 @compute(i32 %input) {
        %result = callbr i32 asm "cbnz ${0:w}, ${2:l}", "=r,0,!i"(i32 %input)
            to label %fallthrough [label %jump]
    fallthrough:
        ret i32 %result
    jump:
        %adjusted = add i32 %result, 2
        ret i32 %adjusted
    }'''
    program = compile_ir(bitcode(source), optimize=True)
    assert evaluate(program, (0,)) == ((0,), set())
    assert evaluate(program, (31,)) == ((33,), set())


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


def test_clang_tied_asm_goto_matches_native_output_on_both_edges(tmp_path):
    clang = shutil.which('clang')
    target = llvm.get_triple_parts(llvm.get_default_triple())
    if clang is None or (target.Arch, target.OS) != ('x86_64', 'linux'):
        pytest.skip('native x86-64 Linux Clang required')
    source = r'''
    unsigned compute(unsigned value, unsigned increment) {
        asm goto("addl %1, %0\n\tjc %l[carry]\n\tsubl $7, %0\n\tjo %l[overflow]"
                 "\n\tmovl $19, %0\n\tjs %l[negative]"
            : "+r"(value) : "r"(increment) : "cc" : carry, overflow, negative);
        return value ^ 0x10000000u;
    carry: return value ^ 0x20000000u;
    overflow: return value ^ 0x40000000u;
    negative: return value ^ 0x80000000u;
    }
    '''
    base = [clang, '-O1', '-x', 'c', '-']
    bitcode_path = tmp_path / 'output.bc'
    library = tmp_path / 'output.so'
    subprocess.run(base + ['-emit-llvm', '-c', '-o', str(bitcode_path)], input=source, text=True,
                   capture_output=True, check=True)
    subprocess.run(base + ['-shared', '-fPIC', '-o', str(library)], input=source, text=True,
                   capture_output=True, check=True)
    native = ctypes.CDLL(str(library)).compute
    native.argtypes = [ctypes.c_uint32] * 2
    native.restype = ctypes.c_uint32
    with font(tmp_path, bitcode_path, optimize=True) as machine:
        for args in ((0, 0), (5, 19), (0xffffffff, 1), (0x80000000, 0), (0x7fffffff, 1)):
            assert machine.invoke(*args) == native(*args)


def test_clang_mixed_asm_goto_outputs_match_native_register_values(tmp_path):
    clang = shutil.which('clang')
    target = llvm.get_triple_parts(llvm.get_default_triple())
    if clang is None or (target.Arch, target.OS) != ('x86_64', 'linux'):
        pytest.skip('native x86-64 Linux Clang required')
    source = r'''
    unsigned long long compute(unsigned value, unsigned increment, unsigned long long seed) {
        unsigned long long out;
        asm goto("movq %3, %1\n\taddl %2, %0\n\tjc %l[carry]\n\tsubq $7, %1"
            : "+r"(value), "=&r"(out) : "r"(increment), "r"(seed) : "cc" : carry);
        return out ^ value;
    carry: return out ^ (value + 23u);
    }
    '''
    base = [clang, '-O1', '-x', 'c', '-']
    bitcode_path = tmp_path / 'mixed.bc'
    library = tmp_path / 'mixed.so'
    subprocess.run(base + ['-emit-llvm', '-c', '-o', str(bitcode_path)], input=source, text=True,
                   capture_output=True, check=True)
    subprocess.run(base + ['-shared', '-fPIC', '-o', str(library)], input=source, text=True,
                   capture_output=True, check=True)
    native = ctypes.CDLL(str(library)).compute
    native.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint64]
    native.restype = ctypes.c_uint64
    with font(tmp_path, bitcode_path, optimize=True) as machine:
        for args in ((0, 0, 0), (17, 205, 1 << 63), (0xffffffff, 1, 0x123456789abcdef),
                     (0x80000000, 0x80000000, 0xffffffffffffffff)):
            assert machine.invoke(*args) == native(*args)
