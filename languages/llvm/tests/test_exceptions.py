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

INHERITANCE_PROGRAM = r'''
struct Root { int root; };
struct Prefix { int prefix; };
struct Plain : Root { int child; };
struct Multiple : Prefix, Plain { int child; };
struct Private : private Root { explicit Private(int x) { root=x; } };
struct Repeat : Plain, Private { explicit Repeat(int x) : Plain{{x},1}, Private(x+1) {} };
struct Tracked : Prefix, Root {
    int *destroyed;
    ~Tracked() { *destroyed=prefix+root; }
};

noinline static void throw_base(int which,int x) {
    if (which==0) throw Plain{{x},1};
    if (which==1) throw Multiple{{101},{{x},2},3};
    if (which==2) throw Private(x);
    throw Repeat(x);
}

extern "C" int catch_base(int which,int x) {
    try { throw_base(which,x); }
    catch (const Root& value) { return value.root; }
    catch (...) { return -101; }
    return 0;
}

extern "C" int rethrow_base(int unused,int x) {
    int caught=0, destroyed=0;
    try {
        try { throw Tracked{{13},{x},&destroyed}; }
        catch (Root& root) { root.root+=3; throw; }
    } catch (const Prefix& prefix) { caught=prefix.prefix; }
    return caught+2*destroyed;
}

struct CopyBase {
    int value;
    explicit CopyBase(int x) : value(x) {}
    noinline CopyBase(const CopyBase& other) noexcept : value(other.value+1) {}
};
struct CopyDerived : Prefix, CopyBase {
    explicit CopyDerived(int x) : Prefix{97}, CopyBase(x) {}
};

extern "C" int copy_base(int unused,int x) {
    try { throw CopyDerived(x); }
    catch (CopyBase base) { return base.value; }
}

struct VirtualLeft : private virtual Root { int left; };
struct VirtualRight : virtual Root { int right; };
struct Diamond : VirtualLeft, VirtualRight { int own; };

extern "C" int catch_virtual_base(int unused,int x) {
    Diamond value;
    static_cast<VirtualRight&>(value).root=x;
    value.left=1;
    value.right=2;
    value.own=3;
    try { throw value; }
    catch (const Root& root) { return root.root; }
    catch (...) { return -102; }
}
'''


@pytest.fixture(scope='module', params=[(0, False, 'opaque'), (1, True, 'virtual')])
def clang_exceptions(request, tmp_path_factory):
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    level,binary,pointer_model = request.param
    directory = tmp_path_factory.mktemp('itanium-exceptions')
    source = directory/'exceptions.cc'
    source.write_text(PROGRAM+INHERITANCE_PROGRAM)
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


@pytest.mark.parametrize('name', ['catch_base','rethrow_base','copy_base','catch_virtual_base'])
def test_clang_inherited_exception_catches_match_native(clang_exceptions, name, tmp_path):
    ir,pointer_model,library = clang_exceptions
    if name=='catch_virtual_base': pointer_model = 'virtual'
    native = getattr(library,name)
    native.argtypes = [ctypes.c_int32,ctypes.c_int32]
    native.restype = ctypes.c_uint32
    with font(tmp_path,ir,function=name,pointer_model=pointer_model,
              limits=Limits(max_steps=64,max_call_depth=8,max_memory_bytes=1024,
                            max_heap_alloc_bytes=128,max_gates=32000)) as machine:
        for which,value in ((0,-22),(1,11),(2,73),(3,-19),(0,57)):
            assert machine.invoke(which,value&0xffffffff) == native(which,value), (name,which,value)


def test_darwin_arm64_inherited_catch_calls_this_returning_destructor(tmp_path):
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    ir = subprocess.run(
        [compiler,'-target','arm64-apple-macosx11.0','-O1','-S','-emit-llvm','-x','c++','-','-o','-'],
        input=PROGRAM+INHERITANCE_PROGRAM,text=True,capture_output=True,check=True,
    ).stdout
    limits = Limits(max_steps=64,max_call_depth=8,max_memory_bytes=1024,max_heap_alloc_bytes=128)
    with font(tmp_path,ir,function='rethrow_base',pointer_model='virtual',limits=limits) as machine:
        assert machine.invoke(0,23) == 91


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
