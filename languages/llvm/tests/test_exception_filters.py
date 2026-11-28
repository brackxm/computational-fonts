# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Check Itanium landing-pad filters and the legacy unexpected-handler ABI."""

import ctypes
import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_exception_ptr import llvm20_lifetime_ir
from test_exceptions import native_exception_library
from test_llvm import Limits, WasmTrap, font


PROGRAM = r'''
#include <exception>

struct Base { int base; };
struct Derived : Base { explicit Derived(int x) { base=x; } };
struct Guard { int *result; ~Guard() { *result += 9; } };
struct Original { int *destroyed; ~Original() { *destroyed+=10; } };

__attribute__((noinline)) static void replace() { throw 31; }
__attribute__((noinline)) static void reject() { throw 'a'; }
__attribute__((noinline)) static void rethrow_original() { throw; }
__attribute__((noinline)) static void return_normally() {}

__attribute__((noinline)) static void restricted(int n,int *counter) throw (int, const Base&, std::bad_exception) {
    Guard g{counter};
    if (n==0) throw 13;
    if (n==1) throw Derived(17);
    if (n==4) return;
    throw Original{counter};
}

extern "C" int dynamic_filter(int n) {
    int counter=0,result=0;
    auto old=std::set_unexpected(n==3 ? reject : replace);
    try { restricted(n,&counter); result=4; }
    catch (int i) { result=i; }
    catch (const Base& b) { result=b.base; }
    catch (const std::exception& e) { result=e.what()[5]; }
    catch (...) { result=-90; }
    std::set_unexpected(old);
    return 100*counter+result;
}

struct SwitchHandler { ~SwitchHandler() { std::set_unexpected(reject); } };

__attribute__((noinline)) static void snapshot_boundary(int *counter) throw(int) {
    SwitchHandler switch_handler;
    throw Original{counter};
}

extern "C" int captured_handler(int n) {
    int count=n, result=0;
    auto old=std::set_unexpected(replace);
    try { snapshot_boundary(&count); }
    catch (int code) { result=code; }
    std::set_unexpected(old);
    return result+count;
}

__attribute__((noinline)) static void substitution_boundary(int *counter) throw (std::exception) {
    throw Original{counter};
}

extern "C" int substitute_original(int n) {
    int count=n, result=0;
    auto old=std::set_unexpected(rethrow_original);
    try { substitution_boundary(&count); }
    catch (const std::bad_exception&) { result=61; }
    std::set_unexpected(old);
    return result+count;
}

extern "C" int direct_unexpected(int n) {
    int result=0;
    auto old=std::set_unexpected(replace);
    try {
        if (n==0) std::get_unexpected()();
        else std::unexpected();
    } catch (int code) { result=code; }
    std::set_unexpected(old);
    return result;
}

__attribute__((noinline)) static void forbidden() throw(int) { throw 'x'; }

extern "C" int terminate_unexpected(int n) {
    std::set_unexpected(n==0 ? nullptr : n==1 ? return_normally : reject);
    try { forbidden(); }
    catch (...) { return 7; }
    return 9;
}
'''


@pytest.fixture(scope='module')
def clang_filters(tmp_path_factory):
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    directory = tmp_path_factory.mktemp('exception-filters')
    source = directory/'filters.cc'
    source.write_text(PROGRAM)
    options = ['-std=c++14','-Wno-deprecated-declarations',str(source)]
    sources = []
    for level in ('-O0','-O1'):
        result = subprocess.run([compiler,level,*options,'-S','-emit-llvm','-o','-'],text=True,capture_output=True)
        if result.returncode and "'exception' file not found" in result.stderr:
            pytest.skip('C++ standard library headers unavailable')
        result.check_returncode()
        sources.append(llvm20_lifetime_ir(result.stdout))
    return (sources[0],bitcode(sources[1])),native_exception_library(directory,['-O1',*options])


@pytest.mark.parametrize('name,level,inputs', [
    ('dynamic_filter',1,range(5)),
    ('captured_handler',0,(-1,0,2)),
    ('captured_handler',1,(-1,0,2)),
    ('substitute_original',0,(-1,0,2)),
    ('substitute_original',1,(-1,0,2)),
    ('direct_unexpected',1,(0,1)),
])
def test_clang_filters_match_native(clang_filters, name, level, inputs, tmp_path):
    sources,library = clang_filters
    native = getattr(library,name)
    native.argtypes = [ctypes.c_int32]
    native.restype = ctypes.c_uint32
    limits = Limits(max_steps=64,max_call_depth=8,max_memory_bytes=1024,max_heap_alloc_bytes=64,max_gates=32000)
    with font(tmp_path,sources[level],function=name,pointer_model='virtual' if level else 'opaque',
              limits=limits,optimize=True) as machine:
        assert machine.manifest['exception_handling']=='itanium-cxx'
        for value in inputs:
            assert machine.invoke(value&0xffffffff)==native(value), (name,value)


def test_default_returning_or_rejecting_unexpected_handler_terminates(clang_filters, tmp_path):
    sources,_ = clang_filters
    limits = Limits(max_steps=32,max_call_depth=6,max_memory_bytes=256)
    with font(tmp_path,sources[1],function='terminate_unexpected',limits=limits) as machine:
        for value in (0,1,2):
            with pytest.raises(WasmTrap,match='uncaught_exception'):
                machine.invoke(value)


@pytest.mark.parametrize('clauses,expected', [
    ('filter [2 x ptr] [ptr @_ZTIi, ptr @_ZTIl]\ncatch ptr @_ZTIi\ncatch ptr null', (82,84,91)),
    ('catch ptr @_ZTIi\nfilter [0 x ptr] zeroinitializer\ncatch ptr null', (82,91,91)),
    ('filter [1 x ptr] [ptr @_ZTIl]\ncatch ptr @_ZTIi\ncatch ptr null', (91,84,91)),
])
def test_landingpad_filters_preserve_clause_order_and_negative_selectors(clauses, expected, tmp_path):
    source = '''
    @_ZTIi = external constant ptr
    @_ZTIl = external constant ptr
    @_ZTIc = external constant ptr
    declare i32 @__gxx_personality_v0(...)
    declare ptr @__cxa_allocate_exception(i64)
    declare void @__cxa_throw(ptr, ptr, ptr)
    declare ptr @__cxa_begin_catch(ptr)
    declare void @__cxa_end_catch()
    declare i32 @llvm.eh.typeid.for(ptr)

    define void @throw_value(i2 %kind) {
      %payload = call ptr @__cxa_allocate_exception(i64 8)
      store i64 0, ptr %payload, align 8
      %int = icmp eq i2 %kind, 0
      %long = icmp eq i2 %kind, 1
      %other = select i1 %long, ptr @_ZTIl, ptr @_ZTIc
      %type = select i1 %int, ptr @_ZTIi, ptr %other
      call void @__cxa_throw(ptr %payload, ptr %type, ptr null)
      unreachable
    }

    define i32 @compute(i2 %kind) personality ptr @__gxx_personality_v0 {
      invoke void @throw_value(i2 %kind) to label %done unwind label %handler
    done:
      ret i32 0
    handler:
      %record = landingpad { ptr, i32 } CLAUSES
      %handle = extractvalue { ptr, i32 } %record, 0
      %selector = extractvalue { ptr, i32 } %record, 1
      %int_type = call i32 @llvm.eh.typeid.for(ptr @_ZTIi)
      %int = icmp eq i32 %selector, %int_type
      %negative = icmp slt i32 %selector, 0
      %positive = select i1 %int, i32 82, i32 84
      %result = select i1 %negative, i32 91, i32 %positive
      call ptr @__cxa_begin_catch(ptr %handle)
      call void @__cxa_end_catch()
      ret i32 %result
    }
    '''.replace('CLAUSES',clauses)
    with font(tmp_path,source,function='compute',limits=Limits(max_steps=24)) as machine:
        for value,result in enumerate(expected):
            assert machine.invoke(value)==result
