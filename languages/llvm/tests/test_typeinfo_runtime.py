# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Exercise C++ type_info and typeid through the Itanium runtime."""

import ctypes
import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_exception_ptr import llvm20_lifetime_ir
from test_exceptions import native_exception_library
from test_llvm import Limits, compile_ir, evaluate, font
from test_relative_vtables import RELATIVE_FLAG


LIMITS = Limits(max_memory_bytes=512, max_call_depth=7, max_gates=32000)
PROGRAM = r'''
#include <typeinfo>
struct Base { virtual int value() { return 7; } };
struct Derived : Base {};

static __attribute__((noinline)) const std::type_info& choose(int which) {
    if (which==0) return typeid(int);
    if (which==1) return typeid(const int*);
    if (which==2) return typeid(Derived);
    return typeid(std::bad_cast);
}
extern "C" int name(int which, int index) {
    return static_cast<unsigned char>(choose(which).name()[index]);
}
extern "C" int eq(int a, int b) { return choose(a)==choose(b); }
extern "C" int before(int a, int b) { return choose(a).before(choose(b)); }
extern "C" unsigned long long hash(int which) { return choose(which).hash_code(); }
extern "C" int bad(int which) {
    Base b;
    Base* p = which ? &b : nullptr;
    try { return &typeid(*p)==&typeid(Base); }
    catch (const std::bad_typeid& e) { return e.what()[5]; }
}
extern "C" int bad_name(int which) {
    Base b;
    Base* p = which ? &b : nullptr;
    try { return typeid(*p).name()[0]; }
    catch (const std::exception& e) { return typeid(e).name()[0]; }
}
'''


@pytest.fixture(scope='module', params=[('-O0', False), ('-O1', False), ('-O1', True)])
def clang_typeinfo(request, tmp_path_factory):
    clang = shutil.which('clang++') or shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    level,relative = request.param
    directory = tmp_path_factory.mktemp('typeinfo-runtime')
    path = directory / 'typeinfo.cc'
    path.write_text(PROGRAM)
    options = [level, '-std=c++17', str(path)]
    flags = [RELATIVE_FLAG] if relative else []
    emitted = subprocess.run([clang, *options, *flags, '-S', '-emit-llvm', '-o', '-'],
                             text=True, capture_output=True)
    if emitted.returncode and any(reason in emitted.stderr for reason in ('unknown argument', "'typeinfo' file not found")):
        pytest.skip('Clang relative vtables or standard headers unavailable')
    assert emitted.returncode == 0, emitted.stderr
    source = llvm20_lifetime_ir(emitted.stdout)
    assert '@__cxa_bad_typeid(' in source
    return source, native_exception_library(directory, options)


@pytest.mark.parametrize('entry,inputs', [
    ('name', [(i, j) for i in range(4) for j in range(2) if i or j==0]),
    ('eq', [(i, j) for i in range(4) for j in range(4)]),
    ('before', [(i, j) for i in range(4) for j in range(4)]),
    ('hash', [(i,) for i in range(4)]),
    ('bad', [(0,), (1,)]),
    ('bad_name', [(0,), (1,)]),
])
def test_typeinfo_operations_match_native(clang_typeinfo, entry, inputs):
    source,native = clang_typeinfo
    if entry in ('before','hash') and '@_ZSt11_Hash_bytesPKvmm(' not in source:
        pytest.skip('native type_info ordering or hashing depends on native addresses')
    reference = getattr(native,entry)
    reference.argtypes = (ctypes.c_int32,) * len(inputs[0])
    reference.restype = ctypes.c_uint64 if entry=='hash' else ctypes.c_uint32
    program = compile_ir(bitcode(source), function=entry, limits=LIMITS, pointer_model='virtual', optimize=True)
    for args in inputs:
        assert evaluate(program,args) == ((reference(*args),),set())


def test_runtime_rtti_name_symbol_matches_the_loaded_name(tmp_path):
    source = r'''
@_ZTIi = external constant ptr
@_ZTSi = external constant [2 x i8]
define i1 @compute() {
    %name = load ptr, ptr getelementptr (i8, ptr @_ZTIi, i64 8), align 8
    %same = icmp eq ptr %name, @_ZTSi
    ret i1 %same
}
'''
    with font(tmp_path, source) as machine:
        assert machine.invoke() == 1


def test_external_typeinfo_identity_only_uses_no_memory(tmp_path):
    source = r'''
@_ZTIi = external constant ptr
@_ZTIl = external constant ptr
define i1 @compute(i1 %choose) {
    %type = select i1 %choose, ptr @_ZTIi, ptr @_ZTIl
    %equal = icmp eq ptr %type, @_ZTIi
    ret i1 %equal
}
'''
    with font(tmp_path, source, limits=Limits(max_memory_bytes=1)) as machine:
        assert machine.invoke(1) == 1
        assert machine.invoke(0) == 0


def test_native_libstdcxx_hash_bytes_reads_full_words_and_tail(tmp_path):
    compiler = shutil.which('clang++')
    if compiler is None:
        pytest.skip('Clang unavailable')
    native_source = tmp_path / 'hash.cc'
    native_source.write_text(r'''
#include <bits/hash_bytes.h>
#include <string.h>
extern "C" unsigned long long native_hash(unsigned long long word, unsigned short tail,
                                         unsigned char length, unsigned long long seed) {
    char data[10];
    memcpy(data, &word, 8);
    memcpy(data + 8, &tail, 2);
    return std::_Hash_bytes(data, length, seed);
}
''')
    headers = subprocess.run([compiler, '-fsyntax-only', str(native_source)], capture_output=True, text=True)
    if "'bits/hash_bytes.h' file not found" in headers.stderr:
        pytest.skip('libstdc++ headers unavailable')
    assert headers.returncode == 0, headers.stderr
    native = native_exception_library(tmp_path, [str(native_source)]).native_hash
    native.argtypes = (ctypes.c_uint64,ctypes.c_uint16,ctypes.c_uint8,ctypes.c_uint64)
    native.restype = ctypes.c_uint64
    source = r'''
declare i64 @_ZSt11_Hash_bytesPKvmm(ptr, i64, i64)
define i64 @compute(i64 %word, i16 %tail, i8 %length, i64 %seed) {
    %data = alloca [10 x i8], align 8
    store i64 %word, ptr %data, align 8
    %tailptr = getelementptr inbounds i8, ptr %data, i64 8
    store i16 %tail, ptr %tailptr, align 2
    %size = zext i8 %length to i64
    %result = call i64 @_ZSt11_Hash_bytesPKvmm(ptr %data, i64 %size, i64 %seed)
    ret i64 %result
}
'''
    program = compile_ir(source, limits=LIMITS)
    for length in range(11):
        for word,tail,seed in ((0,0,0), (0x0123456789abcdef,0x80ff,9), (2**64-1,765,2**64-3)):
            args = (word,tail,length,seed)
            assert evaluate(program,args) == ((native(*args),),set())
    assert 'trap.invalid_memory' in evaluate(program,(0,0,11,0))[1]
