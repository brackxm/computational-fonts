# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Execute closed Itanium C++ exceptions through LLVM landing pads."""

import ctypes
import shutil
import subprocess
import sys

import pytest

from test_bits_hints import bitcode
from test_llvm import ExecutionBoundExceeded, Limits, WasmTrap, font


PROGRAM = r'''
#define noinline __attribute__((noinline))
struct Mark { int *counter; ~Mark() { *counter += 7; } };
struct Error { int value; };
struct Counted { int *counter; int value; ~Counted() { *counter += 11; } };

noinline static int fail(int x) {
    if (x < 0) throw Error{x};
    if (x == 0) throw 91;
    if (x == 1) throw 14L;
    return x+100;
}

noinline static int forward(int x) { return fail(x); }

noinline static int clean(int x, int *counter) {
    Mark mark{counter};
    return forward(x);
}

noinline static int alternate(int x, int *counter) { return clean(x,counter)+1; }

extern "C" int compute(int x) {
    int counter=2;
    try {
        using Callback = int (*)(int,int *);
        Callback callback=(x&1) ? clean : alternate;
        int result=callback(x,&counter);
        return result+counter;
    } catch (const Error& error) {
        return error.value+counter;
    } catch (int value) {
        return value+counter;
    } catch (...) {
        return 1000+counter;
    }
}

noinline static void throw_counted(int x,int *counter) { throw Counted{counter,x}; }

extern "C" int rethrow(int x) {
    int counter=0, value=0;
    try {
        try {
            throw_counted(x,&counter);
        } catch (const Counted& error) {
            counter+=2;
            try { throw 3; } catch (int nested) { counter+=nested; }
            if (x < 0) throw;
            value=error.value;
        }
    } catch (const Counted& error) {
        value=100+error.value;
    }
    return value+counter;
}
'''


@pytest.fixture(scope='module', params=[(0, False, 'opaque'), (1, True, 'virtual')])
def clang_exceptions(request, tmp_path_factory):
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    level,binary,pointer_model = request.param
    directory = tmp_path_factory.mktemp('itanium-exceptions')
    source = directory/'exceptions.cc'
    source.write_text(PROGRAM)
    options = [f'-O{level}', '-fexceptions', str(source)]
    ir = subprocess.run([compiler,*options,'-S','-emit-llvm','-o','-'],text=True,capture_output=True,check=True).stdout
    library = directory/'reference.so'
    linker = shutil.which('clang++')
    runtime = [] if linker else ['-lc++' if sys.platform=='darwin' else '-lstdc++']
    subprocess.run([linker or compiler,*options,'-shared','-fPIC',*runtime,'-o',str(library)],capture_output=True,check=True)
    return bitcode(ir) if binary else ir,pointer_model,ctypes.CDLL(str(library))


@pytest.mark.parametrize('name', ['compute','rethrow'])
def test_clang_exceptions_match_native(clang_exceptions, name, tmp_path):
    ir,pointer_model,library = clang_exceptions
    native = getattr(library,name)
    native.argtypes = [ctypes.c_int32]
    native.restype = ctypes.c_uint32
    with font(tmp_path,ir,function=name,pointer_model=pointer_model,optimize=True,
              limits=Limits(max_steps=64,max_call_depth=8,max_memory_bytes=1024)) as machine:
        assert machine.manifest['exception_handling'] == 'itanium-cxx'
        assert machine.manifest['optimization_skipped']['reason'] == 'exception-handling'
        for value in (-22,-1,0,1,2,57):
            assert machine.invoke(value&0xffffffff) == native(value)


def test_uncaught_exception_skips_cleanup_without_a_handler(tmp_path):
    source = '''@_ZTIi = external constant ptr
declare i32 @__gxx_personality_v0(...)
declare ptr @__cxa_allocate_exception(i64)
declare void @__cxa_throw(ptr, ptr, ptr)
declare void @llvm.trap()
define i32 @throw_if(i1 %throw) {
  br i1 %throw, label %raise, label %return
raise:
  %value = call ptr @__cxa_allocate_exception(i64 4)
  store i32 7, ptr %value
  call void @__cxa_throw(ptr %value, ptr @_ZTIi, ptr null)
  unreachable
return:
  ret i32 11
}
define i32 @compute(i1 %throw) personality ptr @__gxx_personality_v0 {
  %r = invoke i32 @throw_if(i1 %throw) to label %return unwind label %cleanup
return:
  ret i32 %r
cleanup:
  %exception = landingpad { ptr, i32 } cleanup
  call void @llvm.trap()
  resume { ptr, i32 } %exception
}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0) == 11
        with pytest.raises(WasmTrap,match='uncaught_exception'):
            machine.invoke(1)
    with font(tmp_path,source,function='compute',limits=Limits(max_heap_alloc_bytes=1)) as machine:
        assert machine.invoke(0) == 11
        with pytest.raises(ExecutionBoundExceeded,match='heap_alloc_bytes'):
            machine.invoke(1)


def test_invoke_nounwind_contract_prevents_catching_escape(tmp_path):
    source = '''@_ZTIi = external constant ptr
declare i32 @__gxx_personality_v0(...)
declare ptr @__cxa_allocate_exception(i64)
declare void @__cxa_throw(ptr, ptr, ptr)
declare ptr @__cxa_begin_catch(ptr)
declare void @__cxa_end_catch()
define i32 @throw_if(i1 %throw) {
  br i1 %throw, label %raise, label %return
raise:
  %value = call ptr @__cxa_allocate_exception(i64 4)
  store i32 17, ptr %value
  call void @__cxa_throw(ptr %value, ptr @_ZTIi, ptr null)
  unreachable
return:
  ret i32 11
}
define i32 @compute(i1 %throw) personality ptr @__gxx_personality_v0 {
  %r = invoke i32 @throw_if(i1 %throw) nounwind to label %return unwind label %catch
return:
  ret i32 %r
catch:
  %exception = landingpad { ptr, i32 } catch ptr @_ZTIi
  %handle = extractvalue { ptr, i32 } %exception, 0
  %p = call ptr @__cxa_begin_catch(ptr %handle)
  %distinct = icmp ne ptr %handle, %p
  %value = load i32, ptr %p
  call void @__cxa_end_catch()
  %routed = select i1 %distinct, i32 %value, i32 0
  ret i32 %routed
}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0) == 11
        with pytest.raises(WasmTrap,match='undefined_behavior'):
            machine.invoke(1)
    with font(tmp_path,source.replace(' nounwind',''),function='compute') as machine:
        assert machine.invoke(1) == 17
