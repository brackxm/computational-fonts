# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Exercise primary exception ownership and dependent unwinds."""

import ctypes
import re
import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_exceptions import native_exception_library
from test_llvm import Limits, font


PROGRAM = r'''
#include <exception>

struct Error {
    int *destroyed;
    int value;
    ~Error() { *destroyed += 10; }
};

extern "C" int retain_exception(int value) {
    int destroyed=0, observed=0;
    if (std::current_exception()) return -101;
    std::exception_ptr saved;
    try { throw Error{&destroyed,value}; }
    catch (Error&) { saved=std::current_exception(); }
    try {
        auto copy=saved;
        saved=nullptr;
        std::rethrow_exception(copy);
    } catch (const Error& error) {
        observed=error.value+100*destroyed;
    }
    return observed+destroyed;
}

struct Left { int left; };
struct Right { int right; };
struct Derived : Left, Right {
    int *destroyed;
    ~Derived() { *destroyed += 11; }
};
struct Cleanup {
    int *observed;
    ~Cleanup() { *observed = std::uncaught_exceptions(); }
};

extern "C" int nested_exception(int value) {
    int destroyed=0, observed=0, uncaught=0;
    std::exception_ptr saved;
    try {
        try { throw Derived{{31},{value},&destroyed}; }
        catch (Derived& original) {
            saved=std::current_exception();
            try {
                Cleanup cleanup{&uncaught};
                std::rethrow_exception(saved);
            } catch (Right& right) {
                if (std::current_exception()!=saved) return -102;
                saved=nullptr;
                right.right+=7;
                if (value<0) throw;
            }
            observed=original.right+100*destroyed;
        }
    } catch (const Left& left) {
        observed=left.left+100*destroyed;
    }
    return observed+destroyed+20*uncaught;
}

struct CopyError {
    int *destroyed;
    int value;
    CopyError(int *counter,int input) : destroyed(counter), value(input) {}
    __attribute__((noinline)) CopyError(const CopyError& other)
        : destroyed(other.destroyed), value(other.value) {
        if (value<0) throw 17;
    }
    ~CopyError() { *destroyed += 10; }
};

extern "C" int make_exception(int value) {
    int destroyed=0;
    auto saved=std::make_exception_ptr(CopyError(&destroyed,value));
    int observed=0;
    try { std::rethrow_exception(saved); }
    catch (const CopyError& error) { observed=error.value; }
    catch (int error) { observed=error; }
    saved=nullptr;
    return observed+destroyed;
}
'''

# Declare the public libc++ layout and calls so the Apple IR can be generated
# by cross-target Clang without requiring a platform SDK.
LIBCXX_PROGRAM = r'''
namespace std {
class exception_ptr {
    void* value;
public:
    exception_ptr() noexcept : value(nullptr) {}
    exception_ptr(const exception_ptr&) noexcept;
    ~exception_ptr() noexcept;
    exception_ptr& operator=(const exception_ptr&) noexcept;
    static exception_ptr __from_native_exception_pointer(void*) noexcept;
    explicit operator bool() const noexcept { return value; }
};
exception_ptr current_exception() noexcept;
[[noreturn]] void rethrow_exception(exception_ptr);
}
extern "C" void* __cxa_current_primary_exception() noexcept;
extern "C" void __cxa_decrement_exception_refcount(void*) noexcept;
struct Error { int *count; int value; ~Error() { *count+=11; } };

extern "C" int libcxx_exception_ptr(int value) {
    int destroyed=0, observed=0;
    if (std::current_exception()) return -100;
    std::exception_ptr saved;
    try { throw Error{&destroyed,value}; }
    catch (Error&) {
        auto raw=__cxa_current_primary_exception();
        auto owned=std::exception_ptr::__from_native_exception_pointer(raw);
        __cxa_decrement_exception_refcount(raw);
        saved=owned;
    }
    try {
        auto copy=saved;
        saved=std::exception_ptr();
        std::rethrow_exception(copy);
    } catch(const Error& error) { observed=error.value+100*destroyed; }
    return observed+destroyed;
}
'''


def llvm20_lifetime_ir(source):
    # Newer Clang emits size-less marks even when an optimization creates
    # them. LLVM 20 spells a whole-object lifetime with size -1.
    return '\n'.join(re.sub(r'(@llvm\.lifetime\.(?:start|end)\.p0\()(?=ptr\b)',
                            r'\g<1>'+('i64 immarg, ' if line.startswith('declare ') else 'i64 -1, '),line)
                     for line in source.splitlines())


@pytest.fixture(scope='module', params=[(0, False, 'opaque'), (1, True, 'virtual')])
def clang_exception_ptr(request, tmp_path_factory):
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    directory = tmp_path_factory.mktemp('exception-ptr')
    level,binary,pointer_model = request.param
    source = directory/'exception-ptr.cc'
    source.write_text(PROGRAM)
    options = [f'-O{level}', '-std=c++17', str(source)]
    result = subprocess.run([compiler,*options,'-S','-emit-llvm','-o','-'],text=True,capture_output=True)
    if result.returncode and "'exception' file not found" in result.stderr:
        pytest.skip('C++ standard library headers unavailable')
    result.check_returncode()
    ir = llvm20_lifetime_ir(result.stdout)
    return bitcode(ir) if binary else ir,pointer_model,native_exception_library(directory,options)


@pytest.mark.parametrize('name', ['retain_exception','nested_exception','make_exception'])
def test_clang_exception_ptr_matches_native(clang_exception_ptr, name, tmp_path):
    ir,pointer_model,library = clang_exception_ptr
    native = getattr(library,name)
    native.argtypes = [ctypes.c_int32]
    native.restype = ctypes.c_uint32
    limits = Limits(max_steps=64,max_call_depth=8,max_memory_bytes=1024,max_heap_alloc_bytes=64,max_gates=32000)
    with font(tmp_path,ir,function=name,pointer_model=pointer_model,limits=limits,optimize=True) as machine:
        assert machine.manifest['exception_handling'] == 'itanium-cxx'
        for value in (-22,-1,0,9,57):
            assert machine.invoke(value&0xffffffff) == native(value), (name,value)


def test_clang_apple_arm64_libcxx_exception_ptr(tmp_path):
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    result = subprocess.run([compiler,'-target','arm64-apple-macosx11.0','-std=c++17','-O1',
                             '-S','-emit-llvm','-x','c++','-','-o','-'],
                            input=LIBCXX_PROGRAM,text=True,capture_output=True,check=True)
    limits = Limits(max_steps=64,max_call_depth=8,max_memory_bytes=1024,max_gates=32000)
    with font(tmp_path,llvm20_lifetime_ir(result.stdout),function='libcxx_exception_ptr',
              pointer_model='virtual',limits=limits) as machine:
        for value in (-22,-1,0,9,57):
            assert machine.invoke(value&0xffffffff) == (value+11)&0xffffffff


def test_primary_exception_abi_uses_distinct_unwind_handles(tmp_path):
    source = '''
    @_ZTIi = external constant ptr
    @destroyed = internal global i32 0
    declare i32 @__gxx_personality_v0(...)
    declare ptr @__cxa_allocate_exception(i64)
    declare void @__cxa_throw(ptr, ptr, ptr)
    declare ptr @__cxa_current_primary_exception()
    declare void @__cxa_rethrow_primary_exception(ptr)
    declare void @__cxa_increment_exception_refcount(ptr)
    declare void @__cxa_decrement_exception_refcount(ptr)
    declare ptr @__cxa_begin_catch(ptr)
    declare ptr @__cxa_get_exception_ptr(ptr)
    declare void @__cxa_end_catch()

    define internal void @destroy(ptr %payload) {
      %value = load i32, ptr %payload, align 4
      store i32 %value, ptr @destroyed, align 4
      ret void
    }

    define i32 @compute(i32 %value) personality ptr @__gxx_personality_v0 {
      %empty = call ptr @__cxa_current_primary_exception()
      call void @__cxa_rethrow_primary_exception(ptr %empty)
      call void @__cxa_increment_exception_refcount(ptr %empty)
      call void @__cxa_decrement_exception_refcount(ptr %empty)
      %payload = call ptr @__cxa_allocate_exception(i64 4)
      store i32 %value, ptr %payload, align 4
      invoke void @__cxa_throw(ptr %payload, ptr @_ZTIi, ptr @destroy)
          to label %unexpected unwind label %first
    first:
      %p = landingpad { ptr, i32 } catch ptr @_ZTIi
      %first_handle = extractvalue { ptr, i32 } %p, 0
      %first_value = call ptr @__cxa_begin_catch(ptr %first_handle)
      %owner = call ptr @__cxa_current_primary_exception()
      invoke void @__cxa_rethrow_primary_exception(ptr %owner)
          to label %unexpected unwind label %second
    second:
      %q = landingpad { ptr, i32 } catch ptr @_ZTIi
      %second_handle = extractvalue { ptr, i32 } %q, 0
      %second_value = call ptr @__cxa_begin_catch(ptr %second_handle)
      %owner_again = call ptr @__cxa_current_primary_exception()
      %same_owner = icmp eq ptr %owner, %owner_again
      %distinct_handles = icmp ne ptr %first_handle, %second_handle
      %same_payload = icmp eq ptr %first_value, %second_value
      %ok1 = and i1 %same_owner, %distinct_handles
      %ok2 = and i1 %ok1, %same_payload
      call void @__cxa_decrement_exception_refcount(ptr %owner_again)
      call void @__cxa_decrement_exception_refcount(ptr %owner)
      call void @__cxa_end_catch()
      %before = load i32, ptr @destroyed, align 4
      %live = icmp eq i32 %before, 0
      %ok3 = and i1 %ok2, %live
      %original = call ptr @__cxa_get_exception_ptr(ptr %first_handle)
      %original_value = load i32, ptr %original, align 4
      call void @__cxa_end_catch()
      %after = load i32, ptr @destroyed, align 4
      %sum = add i32 %original_value, %after
      %result = select i1 %ok3, i32 %sum, i32 0
      ret i32 %result
    unexpected:
      unreachable
    }
    '''
    with font(tmp_path,source,function='compute',limits=Limits(max_steps=32,max_call_depth=5)) as machine:
        assert machine.invoke(37) == 74
