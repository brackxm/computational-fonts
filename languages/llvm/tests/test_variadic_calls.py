# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Portable LLVM variadic argument lists in the closed-module runtime."""

import pytest

from test_bits_hints import bitcode
from test_llvm import LLVMError, WasmTrap, compile_ir, font


LIST_INTRINSICS = '''declare void @llvm.va_start.p0(ptr)
declare void @llvm.va_copy.p0(ptr, ptr)
declare void @llvm.va_end.p0(ptr)
'''


@pytest.mark.parametrize('binary,pointer_model', [(False, 'opaque'), (True, 'virtual')])
def test_variadic_call_retains_argument_types_and_pointer_authority(binary, pointer_model, tmp_path):
    source = LIST_INTRINSICS + '''%values = type { i16, i16, i32, <2 x i8>, i64 }

define %values @take(i16 %base, ...) {
  %list = alloca i64
  call void @llvm.va_start.p0(ptr %list)
  %x = va_arg ptr %list, i16
  %float = va_arg ptr %list, half
  %p = va_arg ptr %list, ptr
  %v = va_arg ptr %list, <2 x i8>
  %pair = va_arg ptr %list, { i64, i1 }
  call void @llvm.va_end.p0(ptr %list)
  %sum = add i16 %base, %x
  %bits = bitcast half %float to i16
  %loaded = load i32, ptr %p
  %big = extractvalue { i64, i1 } %pair, 0
  %a = insertvalue %values poison, i16 %sum, 0
  %b = insertvalue %values %a, i16 %bits, 1
  %c = insertvalue %values %b, i32 %loaded, 2
  %d = insertvalue %values %c, <2 x i8> %v, 3
  %e = insertvalue %values %d, i64 %big, 4
  ret %values %e
}
define %values @compute(i16 %base, i16 %extra, i16 %half_bits, i32 %stored, i64 %large) {
  %float = bitcast i16 %half_bits to half
  %p = alloca i32
  store i32 %stored, ptr %p
  %pair = insertvalue { i64, i1 } zeroinitializer, i64 %large, 0
  %r = call %values (i16, ...) @take(i16 %base, i16 %extra, half %float, ptr %p, <2 x i8> <i8 7, i8 11>, { i64, i1 } %pair)
  ret %values %r
}'''
    with font(tmp_path, bitcode(source) if binary else source, function='compute',
              pointer_model=pointer_model, optimize=True) as machine:
        assert machine.manifest['optimization_skipped']['reason'] == 'variadic-calls'
        assert machine.invoke(10, 9, 0xfc01, 91, 1 << 60) == (19, 0xfc01, 91, 7, 11, 1 << 60)


def test_va_copy_preserves_cursor_across_branches_and_nested_packs(tmp_path):
    source = LIST_INTRINSICS + '''define i32 @nested(ptr %parent, ...) {
  %local = alloca i64
  call void @llvm.va_start.p0(ptr %local)
  %a = va_arg ptr %parent, i32
  %b = va_arg ptr %local, i32
  call void @llvm.va_end.p0(ptr %local)
  %r = add i32 %a, %b
  ret i32 %r
}
define { i32, i32, i32 } @take(i1 %skip, ...) {
entry:
  %list = alloca i64
  %copy = alloca i64
  call void @llvm.va_start.p0(ptr %list)
  %first = va_arg ptr %list, i32
  call void @llvm.va_copy.p0(ptr %copy, ptr %list)
  %borrowed = call i32 (ptr, ...) @nested(ptr %copy, i32 100)
  call void @llvm.va_end.p0(ptr %copy)
  br i1 %skip, label %advance, label %done
advance:
  %unused = va_arg ptr %list, i32
  br label %done
done:
  %last = va_arg ptr %list, i32
  call void @llvm.va_end.p0(ptr %list)
  %a = insertvalue { i32, i32, i32 } poison, i32 %first, 0
  %b = insertvalue { i32, i32, i32 } %a, i32 %borrowed, 1
  %r = insertvalue { i32, i32, i32 } %b, i32 %last, 2
  ret { i32, i32, i32 } %r
}
define { i32, i32, i32 } @compute(i1 %skip, i32 %x, i32 %y, i32 %z) {
  %r = call { i32, i32, i32 } (i1, ...) @take(i1 %skip, i32 %x, i32 %y, i32 %z)
  ret { i32, i32, i32 } %r
}'''
    with font(tmp_path, bitcode(source), function='compute') as machine:
        assert machine.invoke(0, 5, 9, 13) == (5, 109, 9)
        assert machine.invoke(1, 5, 9, 13) == (5, 109, 13)


def test_indirect_variadic_targets_match_fixed_signature(tmp_path):
    source = LIST_INTRINSICS + '''define i32 @first(...) {
  %list = alloca i64
  call void @llvm.va_start.p0(ptr %list)
  %value = va_arg ptr %list, i32
  call void @llvm.va_end.p0(ptr %list)
  ret i32 %value
}
define i32 @incompatible(i32 %x) { ret i32 %x }
define i32 @compute(i1 %valid, i32 %value) {
  %target = select i1 %valid, ptr @first, ptr @incompatible
  %r = call i32 (...) %target(i32 %value)
  ret i32 %r
}'''
    with font(tmp_path, source, function='compute') as machine:
        assert machine.invoke(1, 42) == 42
        with pytest.raises(WasmTrap, match='invalid_indirect_call'):
            machine.invoke(0, 42)


@pytest.mark.parametrize('passed,operation,expected', [
    ('', 'read', 'undefined_behavior'),
    ('i16 17', 'read', 'undefined_behavior'),
    ('i32 17', 'ended', 'undefined_behavior'),
    ('i32 poison', 'read', 'poison_result'),
    ('i32 noundef poison', 'ignore', 'undefined_behavior'),
])
def test_invalid_varargs_and_poison_are_diagnosed(passed, operation, expected, tmp_path):
    start = 'call void @llvm.va_start.p0(ptr %list)'
    end = 'call void @llvm.va_end.p0(ptr %list)'
    read = '%r = va_arg ptr %list, i32'
    bodies = {
        'read': f'{start}\n{read}\n{end}\nret i32 %r',
        'ended': f'{start}\n{end}\n{read}\nret i32 %r',
        'ignore': f'{start}\n{end}\nret i32 0',
    }
    source = LIST_INTRINSICS + f'''define i32 @take(...) {{
  %list = alloca i64
  {bodies[operation]}
}}
define i32 @compute() {{
  %r = call i32 (...) @take({passed})
  ret i32 %r
}}'''
    with font(tmp_path, source, function='compute') as machine:
        with pytest.raises(WasmTrap, match=expected):
            machine.invoke()


def test_closed_variadic_calls_with_no_extra_arguments(tmp_path):
    source = LIST_INTRINSICS + '''define i32 @take(i32 %fixed, ...) {
  %list = alloca i64
  call void @llvm.va_start.p0(ptr %list)
  call void @llvm.va_end.p0(ptr %list)
  ret i32 %fixed
}
define i32 @compute(i32 %value) {
  %r = call i32 (i32, ...) @take(i32 %value)
  ret i32 %r
}'''
    with font(tmp_path, source, function='compute') as machine:
        assert machine.invoke(43) == 43
    with pytest.raises(LLVMError, match='target-specific va_list'):
        compile_ir('target triple = "powerpc64le-unknown-linux-gnu"\n' + source, function='compute')
    with pytest.raises(LLVMError, match='variadic entry'):
        compile_ir(source, function='take')


def test_va_arg_advances_across_loop_iterations(tmp_path):
    source = LIST_INTRINSICS + '''define i32 @sum(i32 %count, ...) {
entry:
  %list = alloca i64
  call void @llvm.va_start.p0(ptr %list)
  br label %header
header:
  %accumulator = phi i32 [ 0, %entry ], [ %sum, %next ]
  %index = phi i32 [ 0, %entry ], [ %increment, %next ]
  %more = icmp ult i32 %index, %count
  br i1 %more, label %next, label %done
next:
  %value = va_arg ptr %list, i32
  %sum = add i32 %accumulator, %value
  %increment = add i32 %index, 1
  br label %header
done:
  call void @llvm.va_end.p0(ptr %list)
  ret i32 %accumulator
}
define i32 @compute(i32 %count, i32 %a, i32 %b, i32 %c) {
  %r = call i32 (i32, ...) @sum(i32 %count, i32 %a, i32 %b, i32 %c)
  ret i32 %r
}'''
    with font(tmp_path, source, function='compute') as machine:
        assert machine.invoke(0, 2, 3, 7) == 0
        assert machine.invoke(3, 2, 3, 7) == 12
        with pytest.raises(WasmTrap, match='undefined_behavior'):
            machine.invoke(4, 2, 3, 7)


def test_va_arg_rejects_a_list_from_a_returned_frame(tmp_path):
    source = LIST_INTRINSICS + '''define void @escape(ptr %list, ...) {
  call void @llvm.va_start.p0(ptr %list)
  ret void
}
define i32 @compute(i32 %value) {
  %list = alloca i64
  call void (ptr, ...) @escape(ptr %list, i32 %value)
  %r = va_arg ptr %list, i32
  ret i32 %r
}'''
    with font(tmp_path, source, function='compute') as machine:
        with pytest.raises(WasmTrap, match='undefined_behavior'):
            machine.invoke(41)
