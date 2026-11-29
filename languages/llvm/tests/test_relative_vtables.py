# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Relative pointer loads and Clang's relative Itanium C++ vtables."""

import ctypes
import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_exception_filters import PROGRAM as FILTER_PROGRAM
from test_exception_ptr import llvm20_lifetime_ir
from test_exceptions import native_exception_library
from test_llvm import Limits, WasmTrap, compile_ir, evaluate, font


RELATIVE_FLAG = '-fexperimental-relative-c++-abi-vtables'
LIMITS = Limits(max_steps=48, max_call_depth=7, max_memory_bytes=1024,
                max_heap_alloc_bytes=64, max_gates=32000)

DISPATCH = r'''
#include <typeinfo>

struct Base {
    int value;
    explicit Base(int value) : value(value) {}
    virtual int first() const { return value + 3; }
    virtual int second() const { return value + 5; }
};
struct Derived : Base {
    using Base::Base;
    int first() const override { return value + 19; }
    int second() const override { return value + 29; }
};

__attribute__((noinline)) static int invoke(Base* object, int second) {
    return second ? object->second() : object->first();
}

__attribute__((noinline)) static int invoke_member(Base* object, int second) {
    using Member = int (Base::*)() const;
    Member method = second ? &Base::second : &Base::first;
    return (object->*method)();
}

extern "C" int compute(int which, int value) {
    Base base(value);
    Derived derived(value);
    return invoke(which & 1 ? &derived : &base, which & 2);
}

extern "C" int compute_member(int which, int value) {
    Base base(value);
    Derived derived(value);
    return invoke_member(which & 1 ? &derived : &base, which & 2);
}

__attribute__((noinline)) static bool is_derived(const Base& object) {
    return &typeid(object) == &typeid(Derived);
}

extern "C" int compute_typeid(int which, int value) {
    Base base(value);
    Derived derived(value);
    return is_derived(which & 1 ? derived : base);
}
'''

EXCEPTIONS = r'''
struct Root {
    int value;
    explicit Root(int value) : value(value) {}
};
struct Left : virtual Root {
    int left;
    explicit Left(int value) : Root(value), left(value + 11) {}
};
struct Right : virtual Root {
    int right;
    explicit Right(int value) : Root(value), right(value + 23) {}
};
struct Problem : Left, Right {
    explicit Problem(int value) : Root(value), Left(value + 5), Right(value + 7) {}
};

extern "C" int catch_root(int value) {
    try { throw Problem(value); }
    catch (const Root& root) { return root.value + 3; }
}

extern "C" int catch_root_pointer(int value, int null_pointer) {
    Problem instance(value);
    try { throw (null_pointer ? nullptr : &instance); }
    catch (const Root* root) { return root ? root->value + 5 : 29; }
}
'''


def relative_ir(path, source, *options):
    compiler = shutil.which('clang++') or shutil.which('clang')
    if not compiler:
        pytest.skip('Clang unavailable')
    path.write_text(source)
    result = subprocess.run([compiler, *options, RELATIVE_FLAG, '-S', '-emit-llvm', str(path), '-o', '-'],
                            capture_output=True, text=True)
    if result.returncode and any(reason in result.stderr for reason in (
            'unknown argument', "'exception' file not found", "'typeinfo' file not found")):
        pytest.skip('Clang relative vtables or C++ headers unavailable')
    result.check_returncode()
    return llvm20_lifetime_ir(result.stdout)


@pytest.mark.parametrize('width,pointer_model', [(32, 'opaque'), (64, 'virtual'), (8, 'opaque')])
def test_load_relative_uses_signed_indices_and_displacements(width, pointer_model, tmp_path):
    source = f'''
@words = constant [5 x i32] [i32 71, i32 -8, i32 101, i32 8, i32 207]
declare ptr @llvm.load.relative.i{width}(ptr, i{width})
define i32 @compute(i{width} %index) {{
    %base = getelementptr [5 x i32], ptr @words, i64 0, i64 2
    %ptr = call ptr @llvm.load.relative.i{width}(ptr %base, i{width} %index)
    %value = load i32, ptr %ptr, align 4
    ret i32 %value
}}
'''
    with font(tmp_path, bitcode(source), pointer_model=pointer_model, optimize=True) as machine:
        assert machine.invoke((1 << width) - 4) == 71
        assert machine.invoke(4) == 207
        for offset in (0, 1, 16):
            with pytest.raises(WasmTrap, match='invalid_memory'):
                machine.invoke(offset)


def test_load_relative_signed_symbol_relocation_preserves_target_origin(tmp_path):
    source = r'''
@target = constant [2 x i32] [i32 21, i32 1234]
@table = constant [2 x i32] [i32 0, i32 trunc (i64 sub (
    i64 ptrtoint (ptr getelementptr ([2 x i32], ptr @target, i64 0, i64 1) to i64),
    i64 ptrtoint (ptr @table to i64)) to i32)]
declare ptr @llvm.load.relative.i32(ptr, i32)
define i32 @compute() {
    %earlier = load i32, ptr @target, align 4
    %slot = getelementptr [2 x i32], ptr @table, i64 0, i64 1
    %delta = load i32, ptr %slot, align 4
    %negative = icmp slt i32 %delta, 0
    %address = call ptr @llvm.load.relative.i32(ptr @table, i32 4)
    %loaded = load i32, ptr %address, align 4
    %result = select i1 %negative, i32 %loaded, i32 %earlier
    ret i32 %result
}
'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.manifest['virtual_address_shift'] == 13
        assert machine.invoke() == 1234


def test_relative_offset_without_origin_does_not_grant_cross_object_access(tmp_path):
    source = r'''
@other = constant i32 79
declare ptr @llvm.load.relative.i32(ptr, i32)
define i32 @compute(i32 %delta) {
    %other = load i32, ptr @other, align 4
    %slot = alloca i32, align 4
    store i32 %delta, ptr %slot, align 4
    %address = call ptr @llvm.load.relative.i32(ptr %slot, i32 0)
    %loaded = load i32, ptr %address, align 4
    %result = add i32 %loaded, %other
    ret i32 %result
}
'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(0) == 79
        # @other precedes the stack slot by one compact address bank.
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(2**32 - 2**13)


def test_dso_local_equivalent_can_be_used_as_callee(tmp_path):
    source = r'''
define internal i32 @increment(i32 %value) {
    %result = add i32 %value, 4
    ret i32 %result
}
define i32 @compute(i32 %value) {
    %result = call i32 dso_local_equivalent @increment(i32 %value)
    ret i32 %result
}
'''
    with font(tmp_path, bitcode(source), function='compute', optimize=True) as machine:
        assert machine.invoke(31) == 35


@pytest.mark.parametrize('level,binary', [('-O0', False), ('-O1', True)])
def test_clang_relative_virtual_dispatch_matches_native(level, binary, tmp_path):
    path = tmp_path / 'dispatch.cc'
    source = relative_ir(path, DISPATCH, level, '-std=c++17')
    assert 'llvm.load.relative.i32' in source and 'dso_local_equivalent' in source
    library = native_exception_library(tmp_path, [level, '-std=c++17', RELATIVE_FLAG, str(path)])
    for entry in ('compute', 'compute_member', 'compute_typeid'):
        native = getattr(library, entry)
        native.argtypes = (ctypes.c_int32, ctypes.c_int32)
        native.restype = ctypes.c_uint32
        with font(tmp_path, bitcode(source) if binary else source, function=entry, pointer_model='virtual',
                  optimize=True, limits=LIMITS) as machine:
            for which in range(4):
                for value in (40, -19):
                    assert machine.invoke(which, value & 0xffffffff) == native(which, value)


@pytest.mark.parametrize('target', [None, 'aarch64-linux-gnu', 'riscv64-linux-gnu', 'arm64-apple-macos13'])
def test_clang_relative_virtual_base_exception_matching(target, tmp_path):
    path = tmp_path / 'exceptions.cc'
    options = ['-O1', '-std=c++17'] + ([f'--target={target}'] if target else [])
    source = relative_ir(path, EXCEPTIONS, *options)
    # Compare C++ semantics with the host's classic Itanium exception ABI.
    # Platform C++ runtimes need the same vtable layout as their linked code.
    library = native_exception_library(tmp_path, ['-O1', '-std=c++17', str(path)]) if not target else None
    fixtures = [('catch_root', [((38,), 41), ((-21,), -18)]),
                ('catch_root_pointer', [((32, 0), 37), ((-29, 0), -24), ((99, 1), 29)])]
    for entry, cases in fixtures:
        program = compile_ir(bitcode(source), function=entry, pointer_model='virtual', limits=LIMITS)
        if library:
            native = getattr(library, entry)
            native.argtypes = (ctypes.c_int32,) * len(cases[0][0])
            native.restype = ctypes.c_uint32
        for args, result in cases:
            expected = result & 0xffffffff
            if library:
                assert native(*args) == expected
            assert evaluate(program, tuple(value & 0xffffffff for value in args)) == ((expected,), set())


def test_relative_bad_exception_what(tmp_path):
    path = tmp_path / 'filters.cc'
    source = relative_ir(path, FILTER_PROGRAM, '-O1', '-std=c++14', '-Wno-deprecated-declarations')
    assert 'llvm.load.relative.i32' in source
    program = compile_ir(bitcode(source), function='dynamic_filter', pointer_model='virtual', limits=LIMITS)
    assert evaluate(program, (3,)) == ((1900 + ord('b'),), set())
