# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Exercise Itanium RTTI dynamic casts through compiler-generated vtables."""

import ctypes
import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_exception_ptr import llvm20_lifetime_ir
from test_exceptions import native_exception_library
from test_llvm import Limits, compile_ir, evaluate, font
from test_relative_vtables import RELATIVE_FLAG, relative_ir


LIMITS = Limits(max_steps=48, max_call_depth=8, max_memory_bytes=1536,
                max_heap_alloc_bytes=64, max_gates=32000)

POINTER_CASTS = r'''
struct Base {
    int base;
    explicit Base(int v) : base(v) {}
    virtual int property() const { return base; }
};
struct Derived : Base {
    int value;
    explicit Derived(int v) : Base(v+7), value(v) {}
};
struct Peer {
    int other;
    explicit Peer(int v) : other(v) {}
    virtual int property() const { return other; }
};
struct Both : Peer, Derived { explicit Both(int v) : Peer(v+13), Derived(v+29) {} };
struct Hidden : Peer, private Derived { explicit Hidden(int v) : Peer(v+19), Derived(v+31) {} };

__attribute__((noinline)) static int down(const Base* b) {
    const auto* d = dynamic_cast<const Derived*>(b);
    return d ? d->value : -5;
}
extern "C" int downcast(int which, int value) {
    Base b(value);
    Derived d(value);
    return down(which==0 ? nullptr : which==1 ? &b : &d);
}
__attribute__((noinline)) static int cross(const Peer* p) {
    const auto* d = dynamic_cast<const Derived*>(p);
    return d ? d->value : -6;
}
extern "C" int crosscast(int which, int value) {
    Peer lone(value);
    Both both(value);
    Hidden hidden(value);
    return cross(which==0 ? &lone : which==1 ? static_cast<Peer*>(&both) : &hidden);
}
'''

PROGRAM = POINTER_CASTS + r'''
#include <typeinfo>

__attribute__((noinline)) static int by_ref(const Base& base) {
    return dynamic_cast<const Derived&>(base).value;
}
extern "C" int reference_cast(int which, int value) {
    Base b(value);
    Derived d(value);
    try { return by_ref(which ? d : b); }
    catch (const std::exception& error) { return error.what()[5]; }
}
extern "C" int catch_bad_cast(int which, int value) {
    Base b(value);
    Derived d(value);
    try { return by_ref(which ? d : b); }
    catch (const std::bad_cast&) { return 73; }
}

struct RepeatedLeft : Derived { explicit RepeatedLeft(int v) : Derived(v+11) {} };
struct RepeatedRight : Derived { explicit RepeatedRight(int v) : Derived(v+17) {} };
struct Repeated : RepeatedLeft, RepeatedRight, Peer {
    explicit Repeated(int v) : RepeatedLeft(v), RepeatedRight(v), Peer(v+29) {}
};
extern "C" int repeated_target(int which, int value) {
    Repeated object(value);
    if (which==2) return cross(&object);
    Base* left = static_cast<RepeatedLeft*>(&object);
    Base* right = static_cast<RepeatedRight*>(&object);
    return down(which ? right : left);
}

struct Shared {
    int data;
    explicit Shared(int v) : data(v) {}
    virtual int property() const { return data; }
};
struct VirtualTarget : virtual Shared {
    int target;
    explicit VirtualTarget(int v) : Shared(v+9), target(v+7) {}
};
struct VirtualPeer : virtual Shared {
    explicit VirtualPeer(int v) : Shared(v+11) {}
};
struct Diamond : VirtualTarget, VirtualPeer {
    explicit Diamond(int v) : Shared(v+13), VirtualTarget(v+17), VirtualPeer(v+19) {}
};
struct VirtualLeft : VirtualTarget {
    explicit VirtualLeft(int v) : Shared(v+23), VirtualTarget(v+29) {}
};
struct VirtualRight : VirtualTarget {
    explicit VirtualRight(int v) : Shared(v+31), VirtualTarget(v+37) {}
};
struct Ambiguous : VirtualLeft, VirtualRight {
    explicit Ambiguous(int v) : Shared(v+41), VirtualLeft(v+43), VirtualRight(v+47) {}
};
__attribute__((noinline)) static int from_virtual(const Shared* source) {
    const auto* target = dynamic_cast<const VirtualTarget*>(source);
    return target ? target->target : -8;
}
extern "C" int virtual_target(int which, int value) {
    if (which==0) { Diamond diamond(value); return from_virtual(&diamond); }
    if (which==1) { VirtualTarget target(value); return from_virtual(&target); }
    Ambiguous ambiguous(value);
    return from_virtual(&ambiguous);
}

extern "C" void* __dynamic_cast(const void*, const void*, const void*, long);
extern "C" int selected_rtti(int which, int value) {
    Derived d(value);
    const auto& target = which ? typeid(Derived) : typeid(Peer);
    return __dynamic_cast(&d, &typeid(Base), &target, -1) ? value : -9;
}
'''


@pytest.fixture(scope='module', params=[('classic', '-O1'), ('relative', '-O1')])
def clang_casts(request, tmp_path_factory):
    compiler = shutil.which('clang++') or shutil.which('clang')
    if compiler is None:
        pytest.skip('Clang unavailable')
    layout,level = request.param
    directory = tmp_path_factory.mktemp('itanium-dynamic-cast')
    path = directory / 'casts.cc'
    path.write_text(PROGRAM)
    options = [level, '-std=c++17', str(path)]
    flags = [RELATIVE_FLAG] if layout == 'relative' else []
    result = subprocess.run([compiler, *options, *flags, '-S', '-emit-llvm', '-o', '-'],
                            capture_output=True, text=True)
    if result.returncode and any(reason in result.stderr for reason in ('unknown argument', "'typeinfo' file not found")):
        pytest.skip('Clang relative vtables or C++ headers unavailable')
    assert result.returncode == 0, result.stderr
    assert '@__dynamic_cast(' in result.stdout and '@__cxa_bad_cast(' in result.stdout
    # The host C++ runtime uses the classic ABI for RTTI library entry points.
    native = native_exception_library(directory, options)
    source = llvm20_lifetime_ir(result.stdout)
    return layout, bitcode(source), native


def test_dynamic_downcast_including_null_through_font(clang_casts, tmp_path):
    layout,source,native = clang_casts
    reference = native.downcast
    reference.argtypes = (ctypes.c_int32, ctypes.c_int32)
    reference.restype = ctypes.c_uint32
    pointer_model = 'opaque' if layout == 'classic' else 'virtual'
    with font(tmp_path, source, function='downcast', limits=LIMITS, pointer_model=pointer_model,
              optimize=True) as machine:
        assert machine.manifest['dynamic_cast'] == 'itanium-cxx'
        for which in range(3):
            for value in (31, -47):
                assert machine.invoke(which, value & 0xffffffff) == reference(which, value)


@pytest.mark.parametrize('entry,choices', [
    ('crosscast', (0,1,2)), ('repeated_target', (0,1,2)), ('virtual_target', (0,1,2)),
    ('reference_cast', (0,1)), ('catch_bad_cast', (0,1)), ('selected_rtti', (0,1)),
])
def test_dynamic_cast_hierarchies_and_bad_cast_match_native(clang_casts, entry, choices):
    _,source,native = clang_casts
    reference = getattr(native,entry)
    reference.argtypes = (ctypes.c_int32, ctypes.c_int32)
    reference.restype = ctypes.c_uint32
    program = compile_ir(source, function=entry, limits=LIMITS, pointer_model='virtual', optimize=True)
    for which in choices:
        for value in (31, -47):
            assert evaluate(program,(which,value & 0xffffffff)) == ((reference(which,value),),set())


def test_dynamic_cast_reads_a_mutable_vtable_header(tmp_path):
    source = r'''
@_ZTVN10__cxxabiv117__class_type_infoE = external global [0 x ptr]
@_ZTVN10__cxxabiv120__si_class_type_infoE = external global [0 x ptr]
@_ZTS4Base = constant [6 x i8] c"4Base\00"
@_ZTS7Derived = constant [9 x i8] c"7Derived\00"
@_ZTI4Base = constant { ptr, ptr } {
    ptr getelementptr (i8, ptr @_ZTVN10__cxxabiv117__class_type_infoE, i64 16), ptr @_ZTS4Base }
@_ZTI7Derived = constant { ptr, ptr, ptr } {
    ptr getelementptr (i8, ptr @_ZTVN10__cxxabiv120__si_class_type_infoE, i64 16),
    ptr @_ZTS7Derived, ptr @_ZTI4Base }
@table = global [3 x ptr] [ptr null, ptr @_ZTI4Base, ptr null]
declare ptr @__dynamic_cast(ptr, ptr, ptr, i64)
define i1 @compute(i1 %derived) {
    %object = alloca ptr, align 8
    %type = select i1 %derived, ptr @_ZTI7Derived, ptr @_ZTI4Base
    store ptr %type, ptr getelementptr ([3 x ptr], ptr @table, i64 0, i64 1), align 8
    store ptr getelementptr ([3 x ptr], ptr @table, i64 0, i64 2), ptr %object, align 8
    %cast = call ptr @__dynamic_cast(ptr %object, ptr @_ZTI4Base, ptr @_ZTI7Derived, i64 -1)
    %ok = icmp ne ptr %cast, null
    ret i1 %ok
}
'''
    with font(tmp_path, source, limits=LIMITS) as machine:
        assert machine.invoke(0) == 0
        assert machine.invoke(1) == 1


def test_riscv_dynamic_cast_with_llvm_optimization(tmp_path):
    compiler = shutil.which('clang++') or shutil.which('clang')
    if compiler is None:
        pytest.skip('Clang unavailable')
    path = tmp_path / 'casts.cc'
    path.write_text(POINTER_CASTS)
    emitted = subprocess.run([compiler, '--target=riscv64-linux-gnu', '-O1', '-std=c++17', '-S', '-emit-llvm',
                              str(path), '-o', '-'], capture_output=True, text=True)
    if emitted.returncode and 'unknown target triple' in emitted.stderr:
        pytest.skip('Clang RISC-V target unavailable')
    assert emitted.returncode == 0, emitted.stderr
    program = compile_ir(llvm20_lifetime_ir(emitted.stdout), function='crosscast', limits=LIMITS,
                         pointer_model='virtual', optimize=True)
    assert program.metadata['optimized']
    assert [evaluate(program, (which, 31)) for which in range(3)] == [
        ((0xfffffffa,), set()), ((60,), set()), ((0xfffffffa,), set()),
    ]


def test_bad_cast_relative_runtime_without_local_vtables(tmp_path):
    source = relative_ir(tmp_path / 'bad_cast.cc', r'''
#include <typeinfo>
extern "C" [[noreturn]] void __cxa_bad_cast();
extern "C" int compute() {
    try { __cxa_bad_cast(); }
    catch (const std::exception& error) { return error.what()[5]; }
}
''', '-O1', '-std=c++17')
    assert 'llvm.load.relative' in source
    program = compile_ir(source, function='compute', limits=LIMITS, pointer_model='virtual')
    assert evaluate(program, ()) == ((ord('b'),), set())
