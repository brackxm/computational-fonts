# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Mandatory tail transfers, stack lifetime, and bounded dispatch."""

import pytest

from test_bits_hints import bitcode, native
from test_llvm import ExecutionBoundExceeded, Limits, WasmTrap, font


@pytest.mark.parametrize('optimize', [False, True])
def test_self_musttail_consumes_transfers_without_consuming_call_depth(optimize, tmp_path):
    source = '''
    define i64 @f(i8 %count, i64 %sum) "disable-tail-calls"="true" {
    entry:
      %done = icmp eq i8 %count, 0
      br i1 %done, label %return, label %again
    return:
      ret i64 %sum
    again:
      %n = sub i8 %count, 1
      %next = add i64 %sum, 17
      %result = musttail call i64 @f(i8 %n, i64 %next)
      ret i64 %result
    }'''
    limits = Limits(max_call_depth=1, max_steps=2, max_tail_calls=12)
    with native(source, 64, [8, 64]) as reference, font(
            tmp_path, bitcode(source) if optimize else source, limits=limits, optimize=optimize) as machine:
        for count in (0, 1, 6, 12):
            assert machine.invoke(count, 91) == reference(count, 91) == 91 + 17*count
        with pytest.raises(ExecutionBoundExceeded, match='tail_calls'):
            machine.invoke(13, 91)


@pytest.mark.parametrize('pointer_model', ['opaque', 'virtual'])
def test_musttail_indirect_cycle_joins_paths_and_preserves_effects(pointer_model, tmp_path):
    source = '@value = global i8 0\n'
    for name, amount in [('left', 3), ('right', 7)]:
        source += f'''
        define i8 @{name}(i8 %count, i1 %choose) {{
        entry:
          %old = load i8, ptr @value
          %new = add i8 %old, {amount}
          store i8 %new, ptr @value
          %done = icmp eq i8 %count, 0
          br i1 %done, label %return, label %again
        return:
          ret i8 %new
        again:
          %f = select i1 %choose, ptr @left, ptr @right
          %next_choose = xor i1 %choose, true
          %n = sub i8 %count, 1
          %result = musttail call i8 %f(i8 %n, i1 %next_choose)
          ret i8 %result
        }}'''
    source += '''
    define i8 @f(i8 %count, i1 %choose) {
      %ret = call i8 @left(i8 %count, i1 %choose)
      %stored = load i8, ptr @value
      %r = add i8 %ret, %stored
      ret i8 %r
    }'''
    limits = Limits(max_call_depth=2, max_tail_calls=12)
    with font(tmp_path, bitcode(source), function='f', limits=limits, pointer_model=pointer_model) as machine:
        for count, choose in ((0, 0), (1, 0), (1, 1), (12, 0), (12, 1)):
            amounts = [3 if (choose ^ (i % 2)) else 7 for i in range(count)]
            assert machine.invoke(count, choose) == 2 * (3 + sum(amounts))
        with pytest.raises(ExecutionBoundExceeded, match='tail_calls'):
            machine.invoke(13, 0)


@pytest.mark.parametrize('pointer_model', ['opaque', 'virtual'])
def test_musttail_retires_only_the_outgoing_stack_frame(pointer_model, tmp_path):
    source = '''
    define i8 @load(ptr %address, i1 %use_local) {
      %value = load i8, ptr %address
      ret i8 %value
    }
    define i8 @forward(ptr %older, i1 %use_local) {
      %local = alloca i8
      store i8 77, ptr %local
      %address = select i1 %use_local, ptr %local, ptr %older
      %result = musttail call i8 @load(ptr %address, i1 %use_local)
      ret i8 %result
    }
    define i8 @f(i8 %value, i1 %use_local) {
      %older = alloca i8
      store i8 %value, ptr %older
      %result = call i8 @forward(ptr %older, i1 %use_local)
      ret i8 %result
    }'''
    with font(tmp_path, source, function='f', pointer_model=pointer_model) as machine:
        assert machine.invoke(49, 0) == 49
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(49, 1)


def test_musttail_copies_byval_from_the_retiring_frame_and_reuses_memory_budget(tmp_path):
    source = '''
    define i64 @walk(ptr byval(i64) align 8 %input, i8 %n) {
    entry:
      %value = load i64, ptr %input
      %done = icmp eq i8 %n, 0
      br i1 %done, label %return, label %again
    return:
      ret i64 %value
    again:
      %local = alloca i64
      %incremented = add i64 %value, 6
      store i64 %incremented, ptr %local
      %next = sub i8 %n, 1
      %result = musttail call i64 @walk(ptr byval(i64) align 8 %local, i8 %next)
      ret i64 %result
    }
    define i64 @f(i64 %value, i8 %n) {
      %source = alloca i64
      store i64 %value, ptr %source
      %result = call i64 @walk(ptr byval(i64) align 8 %source, i8 %n)
      %original = load i64, ptr %source
      %combined = add i64 %result, %original
      ret i64 %combined
    }'''
    limits = Limits(max_call_depth=2, max_tail_calls=12, max_memory_bytes=40)
    with font(tmp_path, bitcode(source), function='f', limits=limits) as machine:
        assert machine.invoke(17, 0) == 34
        assert machine.invoke(17, 12) == 106


@pytest.mark.parametrize('convention', ['tailcc', 'swifttailcc'])
@pytest.mark.parametrize('marker', ['musttail', 'tail'])
def test_tail_conventions_can_change_the_parameter_list(convention, marker, tmp_path):
    source = f'''
    define {convention} i64 @return(i64 %value) {{ ret i64 %value }}
    define {convention} i64 @combine(i32 %a, i32 %b) {{
      %a64 = zext i32 %a to i64
      %b64 = zext i32 %b to i64
      %shifted = shl i64 %a64, 32
      %packed = or i64 %shifted, %b64
      %result = {marker} call {convention} i64 @return(i64 %packed)
      ret i64 %result
    }}
    define i64 @f(i32 %a, i32 %b) {{
      %r = call {convention} i64 @combine(i32 %a, i32 %b)
      ret i64 %r
    }}'''
    with font(tmp_path, source, function='f', limits=Limits(max_call_depth=2)) as machine:
        assert machine.invoke(73, 55) == (73 << 32) | 55


def test_musttail_preserves_call_site_return_promises(tmp_path):
    source = '''
    define i8 @identity(i8 %x) { ret i8 %x }
    define i8 @f(i8 %x) {
      %r = musttail call range(i8 0, 8) i8 @identity(i8 %x)
      ret i8 %r
    }'''
    with font(tmp_path, source, function='f', limits=Limits(max_call_depth=1)) as machine:
        assert machine.invoke(7) == 7
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(8)


def test_musttail_can_discard_the_result_and_still_execute_the_callee(tmp_path):
    source = '''
    @global = global i8 0
    define i8 @store(i8 %value) {
      store i8 %value, ptr @global
      ret i8 128
    }
    define i8 @discard(i8 %value) {
      %unused = musttail call i8 @store(i8 %value)
      ret i8 undef
    }
    define i8 @f(i8 %value) {
      %unused = call i8 @discard(i8 %value)
      %stored = load i8, ptr @global
      ret i8 %stored
    }'''
    with font(tmp_path, source, function='f', limits=Limits(max_call_depth=2)) as machine:
        assert machine.invoke(117) == 117


@pytest.mark.parametrize('abi', ['portable', 'sysv'])
def test_musttail_thunk_forwards_packaged_variadic_arguments(abi, tmp_path):
    source = '''
    declare void @llvm.va_start.p0(ptr)
    declare void @llvm.va_end.p0(ptr)
    define i64 @read(i32 %fixed, ...) {
      %list = alloca i64
      call void @llvm.va_start.p0(ptr %list)
      %value = va_arg ptr %list, i64
      call void @llvm.va_end.p0(ptr %list)
      %wide = zext i32 %fixed to i64
      %result = add i64 %wide, %value
      ret i64 %result
    }
    define i64 @forward(i32 %fixed, ...) "thunk" {
      %next = add i32 %fixed, 5
      %r = musttail call i64 (i32, ...) @read(i32 %next, ...)
      ret i64 %r
    }
    define i64 @f(i64 %value) {
      %r = call i64 (i32, ...) @forward(i32 12, i64 %value)
      ret i64 %r
    }'''
    if abi == 'sysv':
        source = 'target triple = "x86_64-unknown-linux-gnu"\n' + source.replace(
            '%list = alloca i64', '%list = alloca { i32, i32, ptr, ptr }')
    with font(tmp_path, bitcode(source), function='f', limits=Limits(max_call_depth=2)) as machine:
        assert machine.invoke(59) == 76


def test_musttail_can_transfer_to_a_modeled_external_function(tmp_path):
    source = '''
    declare void @abort()
    define void @f() {
      musttail call void @abort()
      ret void
    }'''
    with font(tmp_path, source, limits=Limits(max_call_depth=1)) as machine:
        with pytest.raises(WasmTrap, match='abort'):
            machine.invoke()


def test_musttail_keeps_the_callers_sret_storage_live(tmp_path):
    source = '''
    define void @fill(ptr sret(i64) %output, i64 %input) {
      store i64 %input, ptr %output
      ret void
    }
    define void @f(ptr sret(i64) %output, i64 %input) {
      %result = xor i64 %input, 119
      musttail call void @fill(ptr sret(i64) %output, i64 %result)
      ret void
    }'''
    with font(tmp_path, source, function='f', limits=Limits(max_call_depth=1)) as machine:
        assert machine.invoke(43) == (43 ^ 119)
