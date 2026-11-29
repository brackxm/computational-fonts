# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Exercise register-only inline asm through ordinary calls and invokes."""

import ctypes
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_callbr import X86, clang_aarch64_ir
from test_llvm import LLVMError, Limits, ResourceLimit, compile_ir, evaluate, font


@pytest.mark.parametrize('tail', ['', 'tail ', 'notail '])
@pytest.mark.parametrize('optimize', [False, True])
def test_inline_asm_call_handles_qualified_arguments_and_tail_markers(tail, optimize):
    source = X86 + rf'''
    define i32 @compute(i32 %"a),b") {{
        %value = {tail}call i32 asm alignstack "addl $$7, $0; subl $$2, $0", "=r,0,~{{flags}}"(i32 %"a),b")
        ret i32 %value
    }}'''
    program = compile_ir(bitcode(source), optimize=optimize)
    for value in (0, 1, 73, 0xffffffff):
        assert evaluate(program, (value,)) == (((value + 5) & 0xffffffff,), set())


def test_inline_asm_steps_count_toward_the_lowering_limit():
    source = X86 + r'''
    define i32 @compute(i32 %x) {
        %out = call i32 asm "addl $$1, $0; subl $$2, $0", "=r,0,~{flags}"(i32 %x)
        ret i32 %out
    }'''
    with pytest.raises(ResourceLimit, match='max_lowered_instructions'):
        compile_ir(source, limits=Limits(max_lowered_instructions=3))


@pytest.mark.parametrize('argument_contract,result_contract', [('noundef ', ''), ('', 'noundef ')])
def test_inline_asm_boundary_trap_stops_the_caller(argument_contract, result_contract):
    source = X86 + rf'''
    declare void @abort() noreturn
    define internal i32 @apply(i32 %x) {{
        %value = call {result_contract}i32 asm "addl $$7, $0", "=r,0,~{{flags}}"(i32 {argument_contract}%x)
        ret i32 %value
    }}
    define i32 @compute(i1 %bad) {{
        %x = select i1 %bad, i32 poison, i32 13
        %result = call i32 @apply(i32 %x)
        br i1 %bad, label %should_not_run, label %done
    should_not_run:
        call void @abort()
        unreachable
    done:
        ret i32 %result
    }}'''
    program = compile_ir(source, function='compute')
    assert evaluate(program, (0,)) == ((20,), set())
    assert evaluate(program, (1,))[1] == {'trap.undefined_behavior'}


def test_register_inline_asm_invoke_can_only_take_the_normal_edge():
    source = X86 + r'''
    declare i32 @__gxx_personality_v0(...)
    define i32 @compute(i32 %input) personality ptr @__gxx_personality_v0 {
    entry:
        %value = invoke i32 asm sideeffect unwind "addl $$42, $0", "=r,0,~{flags}"(i32 %input)
            to label %success unwind label %failure
    success:
        %result = phi i32 [%value, %entry]
        ret i32 %result
    failure:
        %exception = landingpad {ptr, i32} cleanup
        ret i32 193
    }'''
    program = compile_ir(bitcode(source), optimize=True)
    assert evaluate(program, (0,)) == ((42,), set())
    assert evaluate(program, (0xffffffff,)) == ((41,), set())


@pytest.mark.parametrize('callee,diagnostic', [
    ('asm sideeffect "jmp ${0:l}", ""()', 'declared indirect label'),
    ('asm sideeffect "call external", ""()', 'unsupported inline asm instruction'),
    ('asm sideeffect inteldialect "mov eax, [rax]", ""()', 'requires a register operand'),
    ('asm sideeffect "", ""() ["deopt"(i32 1)]', 'unsupported inline asm call syntax'),
])
def test_inline_asm_call_rejects_unmodeled_effects(callee, diagnostic):
    with pytest.raises(LLVMError, match=diagnostic):
        compile_ir(X86 + f'define void @compute() {{ call void {callee}\n ret void }}')


def test_clang_inline_asm_calls_match_native_register_results(tmp_path):
    clang = shutil.which('clang')
    target = llvm.get_triple_parts(llvm.get_default_triple())
    if clang is None or (target.Arch, target.OS) != ('x86_64', 'linux'):
        pytest.skip('native x86-64 Linux Clang required')
    source = r'''
    unsigned long long compute(unsigned seed, unsigned increment) {
        unsigned output;
        asm volatile("" : : : "memory");
        asm("movl %2, %1\n\tsubl $8, %1\n\tbswap %1\n\taddl %2, %0"
            : "+r"(seed), "=&r"(output) : "r"(increment) : "cc");
        return ((unsigned long long)seed << 32) | output;
    }
    '''
    base = [clang, '-O1', '-x', 'c', '-']
    ll = subprocess.run(base + ['-emit-llvm', '-S', '-o', '-'], input=source, text=True,
                        capture_output=True, check=True).stdout
    assert 'tail call' in ll and '~{memory}' in ll
    library = tmp_path / 'registers.so'
    subprocess.run(base + ['-shared', '-fPIC', '-o', str(library)], input=source, text=True,
                   capture_output=True, check=True)
    native = ctypes.CDLL(str(library)).compute
    native.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    native.restype = ctypes.c_uint64
    with font(tmp_path, ll, optimize=True) as machine:
        for args in ((0, 0), (7, 1), (3, 0xffffffff), (0x7fffffff, 1)):
            assert machine.invoke(*args) == native(*args)


@pytest.mark.parametrize('binary', [False, True])
def test_clang_aarch64_inline_asm_calls(binary, tmp_path):
    source = r'''
    unsigned compute(unsigned input) {
        unsigned output;
        asm volatile("" : : : "memory");
        asm("mov %w0, %w1" : "=r"(output) : "r"(input));
        return output ^ 127;
    }
    '''
    with font(tmp_path, clang_aarch64_ir(source, binary), optimize=True) as machine:
        for value in (0, 3, 0xffffffff):
            assert machine.invoke(value) == value ^ 127


def test_x86_bswap_preserves_flags_before_an_asm_goto_jump():
    source = X86 + r'''
    define i32 @compute(i32 %x) {
        %out = callbr i32 asm "testl $0, $0; bswapl $0; js ${2:l}", "=r,0,!i,~{flags}"(i32 %x)
            to label %normal [label %negative]
    normal:
        ret i32 %out
    negative:
        %tagged = xor i32 %out, 42
        ret i32 %tagged
    }'''
    program = compile_ir(bitcode(source), optimize=True)
    assert evaluate(program, (0x00000080,)) == ((0x80000000,), set())
    assert evaluate(program, (0x80000000,)) == ((0x80 ^ 42,), set())


def test_inline_asm_and_llvm_bswap_agree_on_64_bit_values():
    source = X86 + r'''
    declare i64 @llvm.bswap.i64(i64)
    define {i64, i64} @compute(i64 %x) {
        %asm = call i64 asm "bswapq $0", "=r,0"(i64 %x)
        %ir = call i64 @llvm.bswap.i64(i64 %x)
        %first = insertvalue {i64, i64} poison, i64 %asm, 0
        %both = insertvalue {i64, i64} %first, i64 %ir, 1
        ret {i64, i64} %both
    }'''
    program = compile_ir(bitcode(source), optimize=True)
    for value in (0, 123, 0x0123456789abcdef, 0xffffffffffffffff):
        swapped = int.from_bytes(value.to_bytes(8, 'little'), 'big')
        assert evaluate(program, (value,)) == ((swapped, swapped), set())


def test_x86_dword_updates_zero_extend_the_written_register():
    source = X86 + r'''
    define i64 @compute(i64 %x) {
        %result = call i64 asm "addl $$1, ${0:k}; bswapl ${0:k}", "=r,0,~{flags}"(i64 %x)
        ret i64 %result
    }'''
    program = compile_ir(source, optimize=True)
    for value, expected in ((0xffffffff00000000, 0x01000000), (0x12345678ffffffff, 0),
                            (0x9977000010203040, 0x41302010)):
        assert evaluate(program, (value,)) == ((expected,), set())


@pytest.mark.parametrize('operation,width,group', [
    ('rev', 32, 4), ('rev', 64, 8), ('rev16', 32, 2), ('rev16', 64, 2),
    ('rev32', 64, 4), ('rev64', 64, 8),
])
def test_clang_aarch64_inline_asm_byte_reversal(operation, width, group, tmp_path):
    c_type, register = ('unsigned', 'w') if width == 32 else ('unsigned long long', 'x')
    source = f'''
    {c_type} compute({c_type} input) {{
        {c_type} output;
        asm("{operation} %{register}0, %{register}1" : "=r"(output) : "r"(input));
        return output;
    }}
    '''
    raw = bytes(range(1, width // 8 + 1))
    expected = b''.join(raw[start:start + group][::-1] for start in range(0, len(raw), group))
    with font(tmp_path, clang_aarch64_ir(source, True), optimize=True) as machine:
        assert machine.invoke(int.from_bytes(raw, 'little')) == int.from_bytes(expected, 'little')


def test_clang_aarch64_w_register_write_zero_extends_into_x_register(tmp_path):
    source = r'''
    unsigned long long compute(unsigned long long input) {
        unsigned long long output;
        asm("rev %w0, %w1" : "=r"(output) : "r"(input));
        return output;
    }
    '''
    with font(tmp_path, clang_aarch64_ir(source, True), optimize=True) as machine:
        assert machine.invoke(0xfedcba9812345678) == 0x78563412


@pytest.mark.parametrize('dialect,binary', [('att', False), ('intel', True)])
def test_clang_x86_asm_templates_select_the_requested_dialect(dialect, binary, tmp_path):
    clang = shutil.which('clang')
    target = llvm.get_triple_parts(llvm.get_default_triple())
    if clang is None or (target.Arch, target.OS) != ('x86_64', 'linux'):
        pytest.skip('native x86-64 Linux Clang required')
    source = r'''
    unsigned long long compute(unsigned long long value, unsigned long long amount) {
        asm goto("sub{q %1, %0| %0, %1}; cmp{q $%c2, %0| %0, %c2}\n\tjb %l[below]"
                 "\n\tbswap{q %0| %0}"
            : "+r"(value) : "r"(amount), "i"(42) : "cc" : below);
        unsigned long long mask;
        asm("movabs{q $0xfedcba9876543210, %0| %0, 0xfedcba9876543210}" : "=r"(mask));
        return value ^ mask;
    below: return value ^ 0xf0f0f0f0f0f0f0f0ull;
    }
    '''
    base = [clang, f'-masm={dialect}', '-O1', '-x', 'c', '-']
    path = tmp_path / ('dialect.bc' if binary else 'dialect.ll')
    subprocess.run(base + ['-emit-llvm', '-c' if binary else '-S', '-o', str(path)], input=source,
                   text=True, capture_output=True, check=True)
    library = tmp_path / 'dialect.so'
    subprocess.run(base + ['-shared', '-fPIC', '-o', str(library)], input=source, text=True,
                   capture_output=True, check=True)
    native = ctypes.CDLL(str(library)).compute
    native.argtypes = [ctypes.c_uint64, ctypes.c_uint64]
    native.restype = ctypes.c_uint64
    with font(tmp_path, path, optimize=True) as machine:
        for args in ((41, 0), (99, 57), (99, 58), (0, 1), (0x1234567890abcdef, 0x3456)):
            assert machine.invoke(*args) == native(*args)


def test_intel_inline_asm_literals_and_condition_carry():
    source = X86 + r'''
    define i64 @compute(i64 %input) {
        %out = callbr i64 asm inteldialect
            "cmp $0, 0xffffffffffffffff; je ${2:l}; sub $0, 012; add $0, 0ffh${:comment} ignored",
            "=r,0,!i,~{cc}"(i64 %input) to label %fallthrough [label %equal]
    fallthrough:
        ret i64 %out
    equal:
        ret i64 42
    }'''
    program = compile_ir(bitcode(source), optimize=True)
    for value, expected in ((0, 245), (20, 265), (0xffffffffffffffff, 42)):
        assert evaluate(program, (value,)) == ((expected,), set())


def test_att_inline_asm_infers_width_and_parses_octal_immediates():
    source = X86 + r'''
    define i32 @compute(i32 %x) {
        %out = call i32 asm "sub $$010, $0; add $$2, $0", "=r,0,~{cc}"(i32 %x)
        ret i32 %out
    }'''
    program = compile_ir(source)
    assert evaluate(program, (10,)) == ((4,), set())


@pytest.mark.parametrize('template,diagnostic', [
    ('mov $0, $1', 'register width does not match'),
    ('movabs $0, $0', 'requires a 64-bit register and an immediate'),
    ('movq $0, 7', 'requires an unsuffixed mnemonic'),
    ('mov $0, 7$(trailing', 'unterminated inline asm dialect alternative'),
])
def test_intel_inline_asm_checks_width_and_template_syntax(template, diagnostic):
    source = X86 + f'''
    define i64 @compute(i32 %x) {{
        %out = call i64 asm inteldialect "{template}", "=r,r"(i32 %x)
        ret i64 %out
    }}'''
    with pytest.raises(LLVMError, match=diagnostic):
        compile_ir(source)


@pytest.mark.parametrize('instruction', ['subl', 'xorl'])
def test_x86_zero_idiom_uses_the_output_and_its_matching_register(instruction):
    source = X86 + f'''
    define i32 @compute() {{
        %out = call i32 asm "{instruction} $1, $0", "=r,0,~{{cc}}"(i32 poison)
        ret i32 %out
    }}'''
    assert evaluate(compile_ir(source), ()) == ((0,), set())


def test_clang_intel_logical_instructions_and_flags_match_native(tmp_path):
    clang = shutil.which('clang')
    target = llvm.get_triple_parts(llvm.get_default_triple())
    if clang is None or (target.Arch, target.OS) != ('x86_64', 'linux'):
        pytest.skip('native x86-64 Linux Clang required')
    source = r'''
    unsigned compute(unsigned input) {
        unsigned output;
        asm goto("xor %0, %0; jne %l[unexpected]; or %0, %1; jz %l[zero]\n\tand %0, 0xf000ffff"
                 "\n\txor %0, 0x80000000; not %0; js %l[negative]; jp %l[even]"
            : "=&r"(output) : "r"(input) : "cc" : unexpected, zero, negative, even);
        return output;
    unexpected: return 0x13579bdf;
    zero: return output ^ 0x87654321;
    negative: return output ^ 0x16384a01;
    even: return output ^ 0x24789abc;
    }
    '''
    base = [clang, '-masm=intel', '-O1', '-x', 'c', '-']
    path = tmp_path / 'logic.bc'
    library = tmp_path / 'logic.so'
    subprocess.run(base + ['-emit-llvm', '-c', '-o', str(path)], input=source,
                   text=True, capture_output=True, check=True)
    subprocess.run(base + ['-shared', '-fPIC', '-o', str(library)], input=source, text=True,
                   capture_output=True, check=True)
    native = ctypes.CDLL(str(library)).compute
    native.argtypes = [ctypes.c_uint32]
    native.restype = ctypes.c_uint32
    with font(tmp_path, path, optimize=True) as machine:
        for value in (0, 1, 0x7fffffff, 0x80000000, 0x80000001, 0xffffffff, 0xfffedcba):
            assert machine.invoke(value) == native(value)
