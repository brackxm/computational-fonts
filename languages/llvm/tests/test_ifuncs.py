# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""ELF load-time ifunc resolution through normal font entry points."""

import ctypes
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_llvm import LLVMError, Limits, WasmTrap, compile_ir, font


STARTUP = '''
target triple = "x86_64-unknown-linux-gnu"
@"selected fn" = ifunc i32 (i32), ptr @resolve
@alias = alias i32 (i32), ptr @"selected fn"
@table = constant [1 x ptr] [ptr @alias]
@use_increment = global i1 true
@calls = global i32 0
@llvm.global_ctors = appending global [1 x { i32, ptr, ptr }]
    [{ i32, ptr, ptr } { i32 100, ptr @initialize, ptr null }]

define internal ptr @resolve() {
    %count = load i32, ptr @calls
    %next = add i32 %count, 1
    store i32 %next, ptr @calls
    %choose = load i1, ptr @use_increment
    %target = select i1 %choose, ptr @increment, ptr @decrement
    ret ptr %target
}
define internal i32 @increment(i32 %input) {
    %result = add i32 %input, 7
    ret i32 %result
}
define internal i32 @decrement(i32 %input) {
    %result = sub i32 %input, 3
    ret i32 %result
}
define internal void @initialize() {
    store i1 false, ptr @use_increment
    ret void
}
define { i32, i32, i1 } @compute(i32 %input) {
    %first = call i32 @"selected fn"(i32 %input)
    %callback = load ptr, ptr @table
    %second = call i32 %callback(i32 %first)
    %count = load i32, ptr @calls
    %same = icmp eq ptr @"selected fn", @increment
    %partial = insertvalue { i32, i32, i1 } poison, i32 %second, 0
    %with_count = insertvalue { i32, i32, i1 } %partial, i32 %count, 1
    %result = insertvalue { i32, i32, i1 } %with_count, i1 %same, 2
    ret { i32, i32, i1 } %result
}'''


@pytest.mark.parametrize('binary,optimize', [(False, False), (True, True)])
@pytest.mark.parametrize('pointer_model', ['opaque', 'virtual'])
def test_ifunc_startup_runs_once_before_constructors(binary, optimize, pointer_model, tmp_path):
    source = bitcode(STARTUP) if binary else STARTUP
    with font(tmp_path, source, function='compute', optimize=optimize, pointer_model=pointer_model) as machine:
        for value in (0, 12, 0xffffffff, 0):
            assert machine.invoke(value) == ((value + 14) & 0xffffffff, 1, 1)
        assert machine.manifest['ifunc_targets'] == {'@"selected fn"': 'increment'}
        if optimize:
            assert machine.manifest['optimization_skipped'] == {'reason': 'ifunc-resolution'}


@pytest.mark.parametrize('entry', ['selected fn', 'alias'])
@pytest.mark.parametrize('linkage', ['', 'weak ', 'linkonce '])
def test_ifunc_is_a_valid_entry_symbol(entry, linkage, tmp_path):
    source = STARTUP.replace('= ifunc ', f'= {linkage}ifunc ')
    with font(tmp_path, source, function=entry) as machine:
        assert machine.invoke(8) == 15


@pytest.mark.parametrize('target,diagnostic', [
    ('@"selected fn"', 'cyclic ifunc resolver dependency'),
    ('@resolve', 'incompatible function'),
    ('poison', 'defined function base'),
])
def test_ifunc_rejects_invalid_resolver_targets(target, diagnostic):
    source = STARTUP.replace('ret ptr %target', f'ret ptr {target}')
    with pytest.raises(LLVMError, match=diagnostic):
        compile_ir(source, function='compute')


def test_ifunc_rejects_targets_without_elf_startup():
    source = STARTUP.replace('x86_64-unknown-linux-gnu', 'x86_64-apple-darwin')
    with pytest.raises(LLVMError, match='ifunc resolution requires an ELF target'):
        compile_ir(source, function='compute')


def test_ifunc_null_pointer_and_invalid_call(tmp_path):
    source = '''
    target triple = "x86_64-unknown-linux-gnu"
    @absent = ifunc i1 (), ptr @resolve
    define ptr @resolve() { ret ptr null }
    define i1 @compute(i1 %call) {
      br i1 %call, label %invoke, label %address
    invoke:
      %result = call i1 @absent()
      ret i1 %result
    address:
      %is_null = icmp eq ptr @absent, null
      ret i1 %is_null
    }'''
    with font(tmp_path, source, function='compute', optimize=True) as machine:
        assert machine.invoke(0) == 1
        assert machine.manifest['ifunc_targets'] == {'absent': None}
        with pytest.raises(WasmTrap, match='invalid_indirect_call'):
            machine.invoke(1)


def test_ifunc_resolves_dependencies_and_dispatches_only_to_the_selected_target(tmp_path):
    source = '''
    target triple = "x86_64-unknown-linux-gnu"
    @outer = ifunc i16 (i16), ptr @resolve_outer
    @inner = ifunc i16 (i16), ptr @resolve_inner
    @counter = global i16 0
    define ptr @resolve_inner() {
      store i16 10, ptr @counter
      ret ptr @increment
    }
    define ptr @resolve_outer() {
      %value = call i16 @inner(i16 7)
      %expected = icmp eq i16 %value, 17
      %target = select i1 %expected, ptr @increment, ptr @decrement
      ret ptr %target
    }
    define i16 @increment(i16 %arg) {
      %count = load i16, ptr @counter
      %result = add i16 %arg, %count
      ret i16 %result
    }
    define i16 @decrement(i16 %arg) {
      %result = sub i16 %arg, 10
      ret i16 %result
    }
    define i16 @compute(i16 %arg) {
      %result = call i16 @outer(i16 %arg)
      ret i16 %result
    }'''
    with font(tmp_path, bitcode(source), function='compute', limits=Limits(max_indirect_targets=1)) as machine:
        assert machine.invoke(31) == 41
        assert machine.manifest['ifunc_targets'] == {'inner': 'increment', 'outer': 'increment'}


def test_ifunc_rejects_access_to_an_unfinished_global_initializer():
    source = '''
    target triple = "x86_64-unknown-linux-gnu"
    @target = ifunc i16 (), ptr @resolve
    @table = global { i1, ptr } { i1 true, ptr @target }
    define ptr @resolve() {
      %choose = load i1, ptr @table
      %target = select i1 %choose, ptr @selected, ptr null
      ret ptr %target
    }
    define i16 @selected() { ret i16 7 }
    define i16 @compute() {
      %slot = getelementptr { i1, ptr }, ptr @table, i32 0, i32 1
      %callback = load ptr, ptr %slot
      %result = call i16 %callback()
      ret i16 %result
    }'''
    with pytest.raises(LLVMError, match='unfinished initializer'):
        compile_ir(source, function='compute')


@pytest.mark.skipif(llvm.llvm_version_info < (22,), reason='LLVM 22 added ifunc metadata')
def test_ifunc_type_metadata_tracks_the_resolved_address(tmp_path):
    source = '''
    target triple = "x86_64-unknown-linux-gnu"
    @entry = ifunc i16 (i16), ptr @resolve, !type !0
    declare i1 @llvm.type.test(ptr, metadata)
    define ptr @resolve() { ret ptr @target }
    define i16 @target(i16 %arg) { ret i16 %arg }
    define i1 @compute(i1 %selected) {
      %pointer = select i1 %selected, ptr @entry, ptr null
      %matches = call i1 @llvm.type.test(ptr %pointer, metadata !"signature")
      ret i1 %matches
    }
    !0 = !{i64 0, !"signature"}'''
    with font(tmp_path, source, function='compute', optimize=True) as machine:
        assert machine.invoke(1) == 1
        assert machine.invoke(0) == 0


@pytest.mark.parametrize('level', [0, 1])
def test_clang_ifunc_matches_the_native_loader(level, tmp_path):
    clang = shutil.which('clang')
    if not clang or llvm.get_triple_parts(llvm.get_default_triple()).OS != 'linux':
        pytest.skip('Clang and a Linux ELF loader are required')
    source = tmp_path / 'ifunc.c'
    source.write_text('''
        typedef int (*implementation)(int);
        static volatile int choose = 1;
        static volatile int resolved;
        static int increment(int x) { return x + 7; }
        static int decrement(int x) { return x - 3; }
        static implementation resolve(void) {
            resolved = 31;
            return choose ? increment : decrement;
        }
        static int target(int) __attribute__((ifunc("resolve")));
        __attribute__((constructor)) static void initialize(void) { choose = 0; }
        int compute(int input) { return target(input) + resolved; }
    ''')
    common = [clang, f'-O{level}', '-fPIC', str(source)]
    native = tmp_path / 'native.so'
    subprocess.run(common + ['-shared', '-Wl,-z,now', '-o', str(native)], check=True, capture_output=True)
    module = subprocess.run(common + ['-S', '-emit-llvm', '-o', '-'], check=True, capture_output=True, text=True).stdout
    assert ' ifunc ' in module
    reference = ctypes.CDLL(str(native)).compute
    reference.argtypes = [ctypes.c_int]
    reference.restype = ctypes.c_int
    with font(tmp_path, bitcode(module) if level else module, function='compute', optimize=True) as machine:
        for value in (0, 7, 1234):
            assert machine.invoke(value) == reference(value) == value + 38
