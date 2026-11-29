# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Exercise explicitly constructed standard Itanium exception objects."""

import ctypes
from dataclasses import replace
import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_exceptions import native_exception_library
from test_llvm import Limits, compile_ir, evaluate, font
from test_relative_vtables import RELATIVE_FLAG


LIMITS = Limits(max_steps=40, max_call_depth=8, max_memory_bytes=1024, max_gates=32000)
PROGRAM = r'''
#include <exception>
#include <new>
#include <typeinfo>

extern "C" int throw_standard(int kind) {
    try {
        switch (static_cast<unsigned>(kind) % 6) {
        case 0: throw std::exception();
        case 1: throw std::bad_alloc();
        case 2: throw std::bad_array_new_length();
        case 3: throw std::bad_cast();
        case 4: throw std::bad_typeid();
        case 5: throw std::bad_exception();
        }
        __builtin_unreachable();
    } catch (const std::exception& e) {
        return e.what()[5] + typeid(e).name()[2];
    }
}

extern "C" int copy_and_throw(int value) {
    std::bad_array_new_length original;
    try {
        if (value) throw original;
    } catch (const std::bad_alloc& e) {
        return e.what()[5] + typeid(e).name()[2];
    }
    return original.what()[5];
}

__attribute__((noinline,optnone)) int inspect_and_delete(std::exception* object) {
    int result = object->what()[9];
    delete object;
    return result;
}

extern "C" int delete_standard(int kind) {
    std::exception* object;
    if (kind) object = new std::bad_typeid();
    else object = new std::bad_alloc();
    return inspect_and_delete(object);
}

extern "C" int static_standard(int unused) {
    static std::bad_alloc object;
    return object.what()[5];
}

extern "C" int save_standard(int value) {
    std::exception_ptr saved;
    try {
        if (value) throw std::bad_alloc();
        throw std::bad_array_new_length();
    } catch (...) {
        saved = std::current_exception();
    }
    try {
        std::rethrow_exception(saved);
    } catch (const std::bad_array_new_length&) { return 21; }
      catch (const std::bad_alloc&) { return 23; }
}
'''


@pytest.fixture(scope='module', params=[(0, False), (1, False), (1, True)])
def clang_standard_exceptions(request, tmp_path_factory):
    clang = shutil.which('clang++')
    if not clang:
        pytest.skip('Clang C++ unavailable')
    level, relative = request.param
    directory = tmp_path_factory.mktemp('standard-exceptions')
    path = directory / 'standard.cc'
    path.write_text(PROGRAM)
    options = [f'-O{level}', '-std=c++17', str(path)]
    flags = [RELATIVE_FLAG] if relative else []
    emitted = subprocess.run([clang, *options, *flags, '-S', '-emit-llvm', '-o', '-'],
                             capture_output=True, text=True)
    if emitted.returncode and any(reason in emitted.stderr for reason in (
            'unknown argument', "'exception' file not found")):
        pytest.skip('Clang relative vtables or C++ headers unavailable')
    assert emitted.returncode == 0, emitted.stderr
    return emitted.stdout, native_exception_library(directory, options), level, relative


@pytest.mark.parametrize('entry', ['copy_and_throw', 'delete_standard', 'static_standard', 'save_standard'])
def test_constructed_standard_exception_objects_match_native(clang_standard_exceptions, entry, tmp_path):
    source,native,level,relative = clang_standard_exceptions
    oracle = getattr(native,entry)
    oracle.argtypes = [ctypes.c_int32]
    oracle.restype = ctypes.c_int32
    with font(tmp_path, source, function=entry, limits=LIMITS, optimize=bool(level),
              pointer_model='virtual' if relative else 'opaque') as machine:
        for value in (0,1):
            assert machine.invoke(value) == oracle(value)


@pytest.mark.parametrize('clang_standard_exceptions', [(1, False), (1, True)], indirect=True)
def test_clang_optimized_throw_selects_vtable_rtti_and_destructor(clang_standard_exceptions, tmp_path):
    source,native,_,relative = clang_standard_exceptions
    oracle = native.throw_standard
    oracle.argtypes = [ctypes.c_int32]
    oracle.restype = ctypes.c_int32
    limits = replace(LIMITS, max_gates=Limits().max_gates)
    with font(tmp_path, source, function='throw_standard', limits=limits, optimize=True,
              pointer_model='virtual' if relative else 'opaque') as machine:
        for kind in range(6):
            assert machine.invoke(kind) == oracle(kind)


@pytest.mark.parametrize('triple,result,returned', [
    ('x86_64-unknown-linux-gnu', 'void', False),
    ('arm64-apple-macosx13.0.0', 'ptr', True),
])
def test_imported_standard_exception_copy_constructor_and_deleting_destructor(triple, result, returned):
    original = '%original = ' if returned else ''
    copied = '%copied = ' if returned else ''
    source_pointer = '%original' if returned else '%source'
    object_pointer = '%copied' if returned else '%object'
    source = f'''
target triple = "{triple}"
declare ptr @_Znwm(i64)
declare {result} @_ZNSt9bad_allocC1Ev(ptr)
declare {result} @_ZNSt9bad_allocC1ERKS_(ptr, ptr)
declare ptr @_ZNKSt9bad_alloc4whatEv(ptr)

define i8 @compute(i1 %read_after_delete) {{
    %source = alloca ptr, align 8
    %object = call ptr @_Znwm(i64 8)
    {original}call {result} @_ZNSt9bad_allocC1Ev(ptr %source)
    {copied}call {result} @_ZNSt9bad_allocC1ERKS_(ptr %object, ptr {source_pointer})
    %table = load ptr, ptr {object_pointer}, align 8
    %what_slot = getelementptr ptr, ptr %table, i64 2
    %what = load ptr, ptr %what_slot, align 8
    %is_what = icmp eq ptr %what, @_ZNKSt9bad_alloc4whatEv
    %delete_slot = getelementptr ptr, ptr %table, i64 1
    %delete = load ptr, ptr %delete_slot, align 8
    call void %delete(ptr {object_pointer})
    br i1 %read_after_delete, label %dead, label %done
dead:
    %stale = load i8, ptr {object_pointer}
    ret i8 %stale
done:
    %ok = zext i1 %is_what to i8
    ret i8 %ok
}}
'''
    program = compile_ir(bitcode(source), limits=LIMITS, optimize=True)
    assert evaluate(program, [0]) == ((1,), set())
    assert 'trap.invalid_memory' in evaluate(program, [1])[1]
