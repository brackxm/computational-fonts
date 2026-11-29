# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Closed calls preserve convention identity and select the callee's va_list ABI."""

from contextlib import nullcontext

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode, native
from test_llvm import LLVMError, Limits, WasmTrap, compile_ir, font


X86_64_CONVENTIONS = [
    'coldcc', 'ghccc', 'preserve_mostcc', 'preserve_allcc', 'preserve_nonecc',
    'cxx_fast_tlscc', 'swiftcc', 'x86_64_sysvcc', 'win64cc', 'x86_vectorcallcc', 'x86_regcallcc',
]
AARCH64_CONVENTIONS = ['aarch64_vector_pcs', 'aarch64_sve_vector_pcs']
VA_LIST_DECLARATIONS = '''
declare void @llvm.va_start.p0(ptr)
declare void @llvm.va_copy.p0(ptr, ptr)
declare void @llvm.va_end.p0(ptr)
'''
NATIVE_X86_64 = llvm.get_default_triple().split('-')[0] == 'x86_64'


def fixed_call_ir(definition_cc, call_cc):
    return f'''
    define {definition_cc} i64 @left(i64 %input) {{
        %result = add i64 %input, 13
        ret i64 %result
    }}
    define {definition_cc} i64 @right(i64 %input) {{
        %result = mul i64 %input, 3
        ret i64 %result
    }}
    define i64 @f(i64 %input, i1 %choose) {{
        %direct = call {call_cc} i64 @left(i64 %input)
        %target = select i1 %choose, ptr @left, ptr @right
        %value = call {call_cc} i64 %target(i64 %input)
        %result = xor i64 %direct, %value
        ret i64 %result
    }}'''


@pytest.mark.parametrize('convention', X86_64_CONVENTIONS)
@pytest.mark.parametrize('optimize', [False, True])
def test_closed_calling_conventions_match_native(convention, optimize, tmp_path):
    if not NATIVE_X86_64:
        pytest.skip('Native convention comparison requires x86-64')
    source = fixed_call_ir(convention, convention)
    with native(source, 64, [64, 1]) as reference, font(
            tmp_path, bitcode(source) if optimize else source, function='f', optimize=optimize) as machine:
        for value in (7, 40, (1 << 64) - 1):
            for choose in (0, 1):
                assert machine.invoke(value, choose) == reference(value, choose)
        assert machine.manifest['indirect_calls'][0]['targets'] == ['left', 'right']


@pytest.mark.parametrize('convention', AARCH64_CONVENTIONS)
def test_aarch64_vector_preservation_conventions(convention, tmp_path):
    source = 'target triple = "aarch64-unknown-linux-gnu"\n' + fixed_call_ir(convention, convention)
    with font(tmp_path, source, function='f', optimize=True) as machine:
        assert machine.invoke(7, 0) == (20 ^ 21)
        assert machine.invoke(7, 1) == 0


@pytest.mark.parametrize('number,convention', [(9, 'coldcc'), (21, 'preserve_nonecc'),
                                             (78, 'x86_64_sysvcc'), (79, 'win64cc')])
def test_numeric_calling_conventions_match_named_calls(number, convention, tmp_path):
    source = fixed_call_ir(f'cc {number}', convention)
    with font(tmp_path, source, function='f') as machine:
        assert machine.invoke(7, 0) == (20 ^ 21)
        assert machine.invoke(7, 1) == 0


def test_calling_convention_mismatch_is_checked_for_direct_and_indirect_calls(tmp_path):
    source = '''
    define preserve_mostcc i32 @special(i32 %x) { ret i32 %x }
    define i32 @ordinary(i32 %x) { ret i32 %x }
    define i32 @f(i32 %x, i1 %choose) {
      %target = select i1 %choose, ptr @special, ptr @ordinary
      %r = call preserve_mostcc i32 %target(i32 %x)
      ret i32 %r
    }'''
    with font(tmp_path, source, function='f', optimize=True) as machine:
        assert machine.invoke(91, 1) == 91
        with pytest.raises(WasmTrap, match='invalid_indirect_call'):
            machine.invoke(91, 0)
    with pytest.raises(LLVMError, match='calling convention mismatch'):
        compile_ir(source.replace('i32 %target(i32 %x)', 'i32 @ordinary(i32 %x)'), function='f')


@pytest.mark.parametrize('convention', ['cc 42', 'anyregcc', 'tailcc'])
def test_unmodeled_calling_conventions_are_rejected(convention):
    with pytest.raises(LLVMError, match='unsupported calling convention'):
        compile_ir(fixed_call_ir(convention, convention), function='f')


def test_nondefault_conventions_keep_external_and_startup_abi_checks():
    external = '''
    declare preserve_mostcc void @abort()
    define void @f() {
      call preserve_mostcc void @abort()
      ret void
    }'''
    with pytest.raises(LLVMError, match='ccc'):
        compile_ir(external)
    startup = '''
    @llvm.global_ctors = appending global [1 x {i32, ptr, ptr}]
        [{i32, ptr, ptr} {i32 65535, ptr @init, ptr null}]
    define coldcc void @init() { ret void }
    define i8 @f() { ret i8 7 }
    '''
    with pytest.raises(LLVMError, match='constructors must'):
        compile_ir(startup, function='f')


@pytest.mark.parametrize('target', ['x86_64-unknown-linux-gnu', 'x86_64-pc-windows-msvc'])
def test_explicit_x64_variadic_conventions_can_share_one_module(target, tmp_path):
    source = f'target triple = "{target}"\n' + VA_LIST_DECLARATIONS
    for convention, name, storage in (
        ('win64cc', 'microsoft', 'ptr'),
        ('x86_64_sysvcc', 'system_v', '{i32, i32, ptr, ptr}'),
    ):
        source += f'''
        define {convention} i64 @{name}(i32 %bias, ...) {{
          %list = alloca {storage}, align 8
          %copy = alloca {storage}, align 8
          call void @llvm.va_start.p0(ptr %list)
          %a = va_arg ptr %list, i64
          call void @llvm.va_copy.p0(ptr %copy, ptr %list)
          %b = va_arg ptr %list, i64
          %c = va_arg ptr %copy, i64
          call void @llvm.va_end.p0(ptr %copy)
          call void @llvm.va_end.p0(ptr %list)
          %offset = zext i32 %bias to i64
          %sum = add i64 %a, %b
          %sum_copy = add i64 %sum, %c
          %result = add i64 %sum_copy, %offset
          ret i64 %result
        }}'''
    source += '''
    define i64 @f(i64 %x, i64 %y) {
      %slot = alloca ptr
      store ptr @microsoft, ptr %slot
      %callee = load ptr, ptr %slot
      %first = call win64cc i64 (i32, ...) %callee(i32 7, i64 %x, i64 %y)
      %second = call x86_64_sysvcc i64 (i32, ...) @system_v(i32 11, i64 %y, i64 %x)
      %result = xor i64 %first, %second
      ret i64 %result
    }'''
    reference = native(source, 64, [64, 64]) if NATIVE_X86_64 else nullcontext()
    with reference as oracle, font(tmp_path, bitcode(source), function='f', optimize=True,
                                   limits=Limits(max_memory_bytes=256)) as machine:
        for x, y in ((0, 0), (17, 39), (5, (1 << 64) - 1)):
            mask = (1 << 64) - 1
            expected = ((x + 2*y + 7) & mask) ^ ((y + 2*x + 11) & mask)
            assert machine.invoke(x, y) == expected
            if oracle is not None:
                assert oracle(x, y) == expected
        assert machine.manifest['optimization_skipped']['reason'] == 'variadic-calls'


def test_explicit_sysv_variadic_byval_uses_the_stack_on_a_windows_triple(tmp_path):
    source = 'target triple = "x86_64-pc-windows-msvc"\n' + VA_LIST_DECLARATIONS + '''
    %Payload = type { i64, i64, i64 }
    define x86_64_sysvcc i64 @read(i32 %named, ...) {
      %list = alloca {i32, i32, ptr, ptr}, align 8
      call void @llvm.va_start.p0(ptr %list)
      %field = getelementptr {i32, i32, ptr, ptr}, ptr %list, i32 0, i32 2
      %overflow = load ptr, ptr %field
      %data = load %Payload, ptr %overflow
      %first = extractvalue %Payload %data, 0
      %third = extractvalue %Payload %data, 2
      %result = xor i64 %first, %third
      call void @llvm.va_end.p0(ptr %list)
      ret i64 %result
    }
    define i64 @f(i64 %x, i64 %y) {
      %buf = alloca %Payload, align 8
      %partial = insertvalue %Payload zeroinitializer, i64 %x, 0
      %data = insertvalue %Payload %partial, i64 %y, 2
      store %Payload %data, ptr %buf
      %result = call x86_64_sysvcc i64 (i32, ...) @read(i32 0, ptr byval(%Payload) align 8 %buf)
      ret i64 %result
    }'''
    reference = native(source, 64, [64, 64]) if NATIVE_X86_64 else nullcontext()
    with reference as oracle, font(tmp_path, source, function='f',
                                   limits=Limits(max_memory_bytes=128)) as machine:
        assert machine.invoke(37, 68) == (37 ^ 68)
        if oracle is not None:
            assert oracle(37, 68) == (37 ^ 68)


@pytest.mark.parametrize('convention', ['fastcc', 'preserve_mostcc'])
def test_fixed_arity_helpers_can_copy_default_va_lists(convention, tmp_path):
    source = 'target triple = "x86_64-unknown-linux-gnu"\n' + VA_LIST_DECLARATIONS + f'''
    %List = type {{ i32, i32, ptr, ptr }}
    define {convention} i64 @copy_first(ptr %list) {{
      %copy = alloca %List, align 8
      call void @llvm.va_copy.p0(ptr %copy, ptr %list)
      %word = va_arg ptr %copy, i64
      call void @llvm.va_end.p0(ptr %copy)
      ret i64 %word
    }}
    define i64 @read(i32 %fixed, ...) {{
      %list = alloca %List, align 8
      call void @llvm.va_start.p0(ptr %list)
      %copied = call {convention} i64 @copy_first(ptr %list)
      %first = va_arg ptr %list, i64
      %second = va_arg ptr %list, i64
      call void @llvm.va_end.p0(ptr %list)
      %sum = add i64 %copied, %first
      %result = add i64 %sum, %second
      ret i64 %result
    }}
    define i64 @f(i64 %x, i64 %y) {{
      %result = call i64 (i32, ...) @read(i32 0, i64 %x, i64 %y)
      ret i64 %result
    }}'''
    reference = native(source, 64, [64, 64]) if NATIVE_X86_64 else nullcontext()
    with reference as oracle, font(tmp_path, source, function='f',
                                   limits=Limits(max_memory_bytes=128)) as machine:
        assert machine.invoke(29, 14) == 72
        if oracle is not None:
            assert oracle(29, 14) == 72
