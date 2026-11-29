# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Execute closed Itanium C++ exceptions through LLVM landing pads."""

import ctypes
import shutil
import subprocess
import sys

import pytest
from llvmlite import binding as llvm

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

POINTER_PROGRAM = r'''
noinline static void throw_pointer(int which, Multiple *multiple, Private *hidden, Repeat *repeat) {
    if (which==0) throw multiple;
    if (which==1) throw static_cast<Multiple*>(nullptr);
    if (which==2) throw hidden;
    throw repeat;
}

extern "C" int catch_base_pointer(int which,int x) {
    Multiple values[2] = {{{10},{{11},12},13}, {{101},{{x},2},3}};
    Private hidden(x);
    Repeat repeat(x);
    try { throw_pointer(which,&values[1],&hidden,&repeat); }
    catch (const Root* root) { return root ? root->root : -1; }
    catch (...) { return -2; }
    return 0;
}

extern "C" int catch_virtual_pointer(int which,int x) {
    Diamond value;
    static_cast<VirtualRight&>(value).root=x;
    try { throw (which ? nullptr : &value); }
    catch (const Root* root) { return root ? root->root : -3; }
    catch (...) { return -4; }
}

extern "C" int rethrow_pointer_reference(int which,int x) {
    int first=x, second=x+17;
    try {
        try { throw &first; }
        catch (int*& pointer) { pointer = which ? nullptr : &second; throw; }
    } catch (const int* pointer) { return pointer ? *pointer : -5; }
}

extern "C" int rethrow_converted_pointer(int which,int x) {
    Multiple value{{103},{{x},2},3};
    try {
        try { throw &value; }
        catch (Root* root) { root->root += which; throw; }
    } catch (Multiple* pointer) { return pointer->prefix + pointer->root; }
}

extern "C" int catch_qualified_pointer(int which,int x) {
    int *pointer=&x;
    try {
        if (which==0) throw &pointer;
        if (which==1) throw static_cast<const volatile int*>(pointer);
        if (which==2) throw static_cast<const int*>(pointer);
        throw pointer;
    } catch (const int**) { return -6; }
      catch (const int* const* pointer) { return **pointer; }
      catch (void* pointer) { return *static_cast<int*>(pointer)+1; }
      catch (const void* pointer) { return *static_cast<const int*>(pointer)+2; }
      catch (const volatile int*) { return 29; }
}

static int callback() noexcept { return 53; }
extern "C" int catch_function_or_null_pointer(int which,int x) {
    using Function = int(*)();
    using Noexcept = int(*)() noexcept;
    int array[1] = {x};
    try {
        if (which==0) throw static_cast<Noexcept>(callback);
        if (which==1) throw nullptr;
        if (which==2) throw static_cast<Function>(callback);
        throw &array;
    } catch (int (*pointer)[1]) { return pointer ? (*pointer)[0]+3 : -7; }
      catch (void*) { return -8; }
      catch (Noexcept pointer) { return pointer ? pointer()+1 : -9; }
      catch (Function pointer) { return pointer ? pointer()+2 : -10; }
}

extern "C" int catch_null_function_pointer(int which,int unused) {
    try { throw nullptr; }
    catch (int(*function)()) { return function ? function() : which+1; }
}
'''

MEMBER_POINTER_PROGRAM = r'''
struct MemberOwner {
    int first, second;
    int plain() noexcept { return first; }
    virtual int method() noexcept { return second; }
};
struct MemberPrefix { virtual int spare() noexcept { return 101; } int prefix; };
struct MemberDerived : MemberPrefix, MemberOwner {
    int method() noexcept override { return second+17; }
};

extern "C" int catch_data_member(int which,int x) {
    MemberOwner value;
    value.first=x;
    value.second=x+4;
    using Member = int MemberOwner::*;
    try {
        if (which==0) throw &MemberOwner::first;
        if (which==1) throw static_cast<const int MemberOwner::*>(&MemberOwner::second);
        if (which==2) throw nullptr;
        if (which==3) throw static_cast<int MemberDerived::*>(&MemberOwner::first);
        throw static_cast<Member>(nullptr);
    } catch (Member const& member) { return member ? value.*member : -30; }
      catch (const int MemberOwner::* member) { return member ? value.*member : -31; }
      catch (...) { return -32; }
}

extern "C" int catch_function_member(int which,int x) {
    MemberOwner value;
    value.first=x;
    value.second=x+4;
    using Method = int (MemberOwner::*)();
    using Noexcept = int (MemberOwner::*)() noexcept;
    Noexcept selected = which==0 ? &MemberOwner::plain : which==1 ? &MemberOwner::method : nullptr;
    try {
        if (which==2) throw nullptr;
        throw selected;
    } catch (Method method) { return method ? (value.*method)() : -33; }
}

extern "C" int catch_adjusted_member_function(int which,int x) {
    // The extra storage satisfies the call site's dereferenceable attribute
    // when the member function adjusts this to the secondary base.
    struct Arena { MemberDerived object; int padding[8]; } arena;
    auto &value=arena.object;
    value.first=x;
    value.second=x+4;
    using Method = int (MemberDerived::*)() noexcept;
    Method selected = which ? static_cast<Method>(&MemberOwner::method) : static_cast<Method>(&MemberOwner::plain);
    try { throw selected; }
    catch (Method method) { return (value.*method)(); }
}

extern "C" int rethrow_member_reference(int which,int x) {
    MemberOwner value;
    value.first=x;
    value.second=x+4;
    using Member = int MemberOwner::*;
    try {
        try { throw &MemberOwner::first; }
        catch (Member& member) { member = which ? nullptr : &MemberOwner::second; throw; }
    } catch (const int MemberOwner::* member) { return member ? value.*member : -35; }
}

extern "C" int catch_nested_member_pointer(int which,int x) {
    MemberOwner value;
    value.first=x;
    value.second=x+7;
    using Member = int MemberOwner::*;
    Member member = which ? &MemberOwner::second : &MemberOwner::first;
    try { throw &member; }
    catch (const int MemberOwner::**) { return -36; }
    catch (const int MemberOwner::* const* pointer) { return value.*(*pointer); }
    catch (...) { return -37; }
}
'''

INCOMPLETE_RTTI_PROGRAM = (r'''
struct Forward;
struct Other;
extern "C" void throw_complete(int);
extern "C" void throw_incomplete(int which) {
    if (which==0) throw static_cast<Forward**>(nullptr);
    if (which==1) throw static_cast<int Forward::*>(nullptr);
    if (which==2) throw static_cast<Forward***>(nullptr);
    if (which==3) throw static_cast<int (Forward::*)() noexcept>(nullptr);
    throw static_cast<Other**>(nullptr);
}
extern "C" int catch_incomplete_rtti(int which) {
    try { throw_complete(which); }
    catch (const Forward* const*) { return 101; }
    catch (const int Forward::*member) { return member ? 102 : 104; }
    catch (Forward***) { return 103; }
    catch (...) { return 199; }
    return 0;
}
''', r'''
struct Forward { int member; };
extern "C" void throw_incomplete(int);
extern "C" void throw_complete(int which) {
    if (which==0) throw static_cast<Forward**>(nullptr);
    if (which==1) throw &Forward::member;
    if (which==2) throw static_cast<Forward***>(nullptr);
    throw 41;
}
extern "C" int catch_complete_rtti(int which) {
    try { throw_incomplete(which); }
    catch (Forward** pointer) { return pointer ? 1 : 201; }
    catch (int Forward::*member) { return member ? 2 : 202; }
    catch (const Forward* const* const*) { return 203; }
    catch (int (Forward::*method)()) { return method ? 3 : 204; }
    catch (...) { return 299; }
    return 0;
}
''')


def native_exception_library(directory, options):
    library = directory/'reference.so'
    compiler = shutil.which('clang++')
    runtime = [] if compiler else ['-lc++' if sys.platform=='darwin' else '-lstdc++']
    subprocess.run([compiler or 'clang',*options,'-shared','-fPIC',*runtime,'-o',str(library)],
                   capture_output=True,check=True)
    return ctypes.CDLL(str(library))


@pytest.fixture(scope='module', params=[(0, False, 'opaque'), (1, True, 'virtual')])
def clang_exceptions(request, tmp_path_factory):
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    level,binary,pointer_model = request.param
    directory = tmp_path_factory.mktemp('itanium-exceptions')
    source = directory/'exceptions.cc'
    source.write_text(PROGRAM+INHERITANCE_PROGRAM+POINTER_PROGRAM+MEMBER_POINTER_PROGRAM)
    options = [f'-O{level}', '-std=c++17', '-fexceptions', str(source)]
    ir = subprocess.run([compiler,*options,'-S','-emit-llvm','-o','-'],text=True,capture_output=True,check=True).stdout
    return bitcode(ir) if binary else ir,pointer_model,native_exception_library(directory,options)


@pytest.fixture(scope='module')
def linked_incomplete_rtti(tmp_path_factory):
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    directory = tmp_path_factory.mktemp('incomplete-exception-rtti')
    options = ['-O1','-std=c++17','-fexceptions']
    paths,sources = [],[]
    for index,text in enumerate(INCOMPLETE_RTTI_PROGRAM):
        path = directory/f'exception-{index}.cc'
        path.write_text(text)
        paths.append(str(path))
        sources.append(subprocess.run([compiler,*options,str(path),'-S','-emit-llvm','-o','-'],
                                      text=True,capture_output=True,check=True).stdout)
    with (llvm.create_context() as ctx,
          llvm.parse_assembly(sources[0],context=ctx) as incomplete,
          llvm.parse_assembly(sources[1],context=ctx) as complete):
        incomplete.link_in(complete,preserve=True)
        incomplete.verify()
        binary = incomplete.as_bitcode()
    return binary,native_exception_library(directory,options+paths)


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


@pytest.mark.parametrize('name', [
    'catch_base_pointer','catch_virtual_pointer','rethrow_pointer_reference','rethrow_converted_pointer',
    'catch_qualified_pointer','catch_function_or_null_pointer','catch_null_function_pointer',
])
def test_clang_pointer_exception_catches_match_native(clang_exceptions, name, tmp_path):
    ir,pointer_model,library = clang_exceptions
    if name=='catch_virtual_pointer': pointer_model = 'virtual'
    native = getattr(library,name)
    native.argtypes = [ctypes.c_int32,ctypes.c_int32]
    native.restype = ctypes.c_uint32
    with font(tmp_path,ir,function=name,pointer_model=pointer_model,
              limits=Limits(max_steps=64,max_call_depth=8,max_memory_bytes=1024,
                            max_heap_alloc_bytes=128,max_gates=32000)) as machine:
        for which,value in ((0,-22),(1,11),(2,73),(3,-19),(0,57)):
            assert machine.invoke(which,value&0xffffffff) == native(which,value), (name,which,value)


@pytest.mark.parametrize('name', [
    'catch_data_member','catch_function_member','catch_adjusted_member_function',
    'rethrow_member_reference','catch_nested_member_pointer',
])
def test_clang_member_pointer_catches_match_native(clang_exceptions, name, tmp_path):
    ir,pointer_model,library = clang_exceptions
    if name in ('catch_function_member','catch_adjusted_member_function'): pointer_model = 'virtual'
    native = getattr(library,name)
    native.argtypes = [ctypes.c_int32,ctypes.c_int32]
    native.restype = ctypes.c_uint32
    with font(tmp_path,ir,function=name,pointer_model=pointer_model,
              limits=Limits(max_steps=64,max_call_depth=8,max_memory_bytes=1024,
                            max_heap_alloc_bytes=128,max_gates=32000)) as machine:
        for which,value in ((0,-22),(1,11),(2,73),(3,-19),(4,57)):
            assert machine.invoke(which,value&0xffffffff) == native(which,value), (name,which,value)


@pytest.mark.parametrize('name', ['catch_incomplete_rtti','catch_complete_rtti'])
def test_linked_incomplete_rtti_matches_native(linked_incomplete_rtti, name, tmp_path):
    ir,library = linked_incomplete_rtti
    native = getattr(library,name)
    native.argtypes = [ctypes.c_int32]
    native.restype = ctypes.c_uint32
    with font(tmp_path,ir,function=name,pointer_model='virtual',
              limits=Limits(max_steps=64,max_call_depth=8,max_memory_bytes=1024)) as machine:
        for which in range(5):
            assert machine.invoke(which) == native(which), (name,which)


def test_virtual_pointer_catch_adjusts_before_unwind_cleanup(tmp_path):
    # The two vtable address points put the virtual base at different offsets.
    # A cleanup changes the vptr after the handler has been selected.
    source = '''
    @before = private constant i64 8
    @after = private constant i64 12
    @_ZTVN10__cxxabiv117__class_type_infoE = external global [0 x ptr]
    @_ZTVN10__cxxabiv121__vmi_class_type_infoE = external global [0 x ptr]
    @_ZTVN10__cxxabiv119__pointer_type_infoE = external global [0 x ptr]
    @_ZTI4Root = constant { ptr, ptr } {
      ptr getelementptr (ptr, ptr @_ZTVN10__cxxabiv117__class_type_infoE, i64 2), ptr null }
    @_ZTI7Derived = constant { ptr, ptr, i32, i32, ptr, i64 } {
      ptr getelementptr (ptr, ptr @_ZTVN10__cxxabiv121__vmi_class_type_infoE, i64 2),
      ptr null, i32 0, i32 1, ptr @_ZTI4Root, i64 -2045 }
    @_ZTIP4Root = constant { ptr, ptr, i32, ptr } {
      ptr getelementptr (ptr, ptr @_ZTVN10__cxxabiv119__pointer_type_infoE, i64 2),
      ptr null, i32 0, ptr @_ZTI4Root }
    @_ZTIP7Derived = constant { ptr, ptr, i32, ptr } {
      ptr getelementptr (ptr, ptr @_ZTVN10__cxxabiv119__pointer_type_infoE, i64 2),
      ptr null, i32 0, ptr @_ZTI7Derived }
    declare i32 @__gxx_personality_v0(...)
    declare ptr @__cxa_allocate_exception(i64)
    declare void @__cxa_throw(ptr, ptr, ptr)
    declare ptr @__cxa_begin_catch(ptr)
    declare ptr @__cxa_get_exception_ptr(ptr)
    declare void @__cxa_end_catch()

    define internal void @raise(ptr %value) {
      %exception = call ptr @__cxa_allocate_exception(i64 8)
      store ptr %value, ptr %exception, align 8
      call void @__cxa_throw(ptr %exception, ptr @_ZTIP7Derived, ptr null)
      unreachable
    }

    define internal void @unwind(ptr %value) personality ptr @__gxx_personality_v0 {
      invoke void @raise(ptr %value) to label %return unwind label %clean
    return:
      ret void
    clean:
      %exception = landingpad { ptr, i32 } cleanup
      store ptr getelementptr (i64, ptr @after, i64 1), ptr %value, align 8
      resume { ptr, i32 } %exception
    }

    define i32 @compute(i32 %input) personality ptr @__gxx_personality_v0 {
      %value = alloca { ptr, i32, i32 }, align 8
      %root = getelementptr { ptr, i32, i32 }, ptr %value, i32 0, i32 1
      %other = getelementptr { ptr, i32, i32 }, ptr %value, i32 0, i32 2
      store ptr getelementptr (i64, ptr @before, i64 1), ptr %value, align 8
      store i32 %input, ptr %root, align 4
      store i32 12, ptr %other, align 4
      invoke void @unwind(ptr %value) to label %return unwind label %catch
    return:
      ret i32 0
    catch:
      %exception = landingpad { ptr, i32 } catch ptr @_ZTIP4Root
      %handle = extractvalue { ptr, i32 } %exception, 0
      %adjusted = call ptr @__cxa_get_exception_ptr(ptr %handle)
      %caught = call ptr @__cxa_begin_catch(ptr %handle)
      %same = icmp eq ptr %caught, %adjusted
      %vptr = load ptr, ptr %value, align 8
      %cleaned = icmp eq ptr %vptr, getelementptr (i64, ptr @after, i64 1)
      %valid = and i1 %same, %cleaned
      %result = load i32, ptr %caught, align 4
      call void @__cxa_end_catch()
      %checked = select i1 %valid, i32 %result, i32 0
      ret i32 %checked
    }
    '''
    with font(tmp_path,source,function='compute',limits=Limits(max_memory_bytes=128)) as machine:
        assert machine.invoke(37) == 37


def test_dynamic_throw_rejects_a_pointer_outside_the_rtti_set(tmp_path):
    source = '''
    @_ZTIi = external constant ptr
    @unrelated = global i8 0
    declare ptr @__cxa_allocate_exception(i64)
    declare void @__cxa_throw(ptr, ptr, ptr)
    define i32 @compute(i1 %valid) {
      %type = select i1 %valid, ptr @_ZTIi, ptr @unrelated
      %value = call ptr @__cxa_allocate_exception(i64 4)
      store i32 3, ptr %value, align 4
      call void @__cxa_throw(ptr %value, ptr %type, ptr null)
      unreachable
    }
    '''
    with font(tmp_path,source) as machine:
        with pytest.raises(WasmTrap,match='undefined_behavior'):
            machine.invoke(0)
        with pytest.raises(WasmTrap,match='uncaught_exception'):
            machine.invoke(1)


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
    with font(tmp_path,source,function='compute',limits=Limits(max_memory_bytes=4)) as machine:
        assert machine.invoke(0) == 11
        with pytest.raises(WasmTrap,match='uncaught_exception'):
            machine.invoke(1)
    with font(tmp_path,source,function='compute',limits=Limits(max_heap_alloc_bytes=1)) as machine:
        assert machine.invoke(0) == 11
        with pytest.raises(ExecutionBoundExceeded,match='heap_alloc_bytes'):
            machine.invoke(1)


@pytest.mark.parametrize('site',['invoke','tail_call','tail_function'])
def test_nounwind_contract_prevents_catching_escape(site,tmp_path):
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
    if site!='invoke':
        function_attr = ' nounwind' if site=='tail_function' else ''
        call_attr = ' nounwind' if site=='tail_call' else ''
        wrapper = f'''define i32 @forward(i1 %throw){function_attr} {{
  %r = musttail call i32 @throw_if(i1 %throw){call_attr}
  ret i32 %r
}}
'''
        source = source.replace('define i32 @compute',wrapper+'define i32 @compute').replace(
            'invoke i32 @throw_if(i1 %throw) nounwind','invoke i32 @forward(i1 %throw)')
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0) == 11
        with pytest.raises(WasmTrap,match='undefined_behavior'):
            machine.invoke(1)
    with font(tmp_path,source.replace(' nounwind',''),function='compute') as machine:
        assert machine.invoke(1) == 17
