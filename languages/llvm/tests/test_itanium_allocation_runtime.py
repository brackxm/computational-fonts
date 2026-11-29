# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Check Itanium allocation failures and virtual dispatch stubs."""

import ctypes
import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_exception_ptr import llvm20_lifetime_ir
from test_exceptions import native_exception_library
from test_llvm import Limits, WasmTrap, compile_ir, evaluate, font
from test_relative_vtables import RELATIVE_FLAG


LIMITS = Limits(max_steps=40, max_call_depth=7, max_memory_bytes=512,
                max_heap_alloc_bytes=64, max_gates=32000)
PROGRAM = r'''
#include <new>
#include <typeinfo>

extern "C" [[noreturn]] void __cxa_throw_bad_array_new_length();

struct Element { unsigned long first, second; };
Element* escaped;
__attribute__((noinline,optnone)) void escape(Element* p) { escaped = p; }

extern "C" int allocate(long count) {
    try {
        auto* p = new Element[count];
        escape(p);
        delete[] p;
        return count ? 17 : 11;
    } catch (const std::bad_array_new_length&) {
        return 23;
    } catch (const std::exception& e) {
        return e.what()[5] + typeid(e).name()[2];
    }
}

extern "C" int bad_length(int fail) {
    if (!fail) return 11;
    try {
        __cxa_throw_bad_array_new_length();
    } catch (const std::bad_alloc& e) {
        return e.what()[5] + typeid(e).name()[3];
    }
}

struct Abstract {
    Abstract();
    virtual int value(int x) const = 0;
    virtual void deleted() = delete;
};
Abstract::Abstract() {}

struct Concrete : Abstract {
    int value(int x) const override { return x + 37; }
};

__attribute__((noinline,optnone)) int call_method(const Abstract* object, int value) {
    return object->value(value);
}

extern "C" int dispatch(int value) {
    Concrete object;
    return call_method(&object, value);
}
'''


@pytest.fixture(scope='module', params=[('-O0', False), ('-O1', False), ('-O1', True)])
def clang_allocation(request, tmp_path_factory):
    clang = shutil.which('clang++')
    if not clang:
        pytest.skip('Clang C++ unavailable')
    level, relative = request.param
    directory = tmp_path_factory.mktemp('itanium-allocation')
    path = directory / 'allocation.cc'
    path.write_text(PROGRAM)
    options = [level, '-std=c++17', str(path)]
    flags = [RELATIVE_FLAG] if relative else []
    emitted = subprocess.run([clang, *options, *flags, '-S', '-emit-llvm', '-o', '-'],
                             capture_output=True, text=True)
    if emitted.returncode and any(reason in emitted.stderr for reason in ('unknown argument', "'new' file not found")):
        pytest.skip('Clang relative vtables or C++ headers unavailable')
    assert emitted.returncode == 0, emitted.stderr
    return llvm20_lifetime_ir(emitted.stdout), native_exception_library(directory, options), relative


@pytest.mark.parametrize('entry,ctype,values', [
    ('allocate', ctypes.c_int64, (0, 1, 2, -1, 1 << 62)),
    ('bad_length', ctypes.c_int32, (0, 1)),
])
def test_clang_allocation_failure_matches_native(clang_allocation, entry, ctype, values, tmp_path):
    source, native, relative = clang_allocation
    assert '@_Znam(i64' in source and 'i64 -1' in source
    assert '@__cxa_throw_bad_array_new_length(' in source
    oracle = getattr(native, entry)
    oracle.argtypes = [ctype]
    oracle.restype = ctypes.c_int32
    pointer_model = 'virtual' if relative else 'opaque'
    if entry == 'allocate':
        assert all(oracle(value) not in (11, 17) for value in values if value < 0 or value > 2)
    with font(tmp_path, bitcode(source), function=entry, limits=LIMITS, pointer_model=pointer_model,
              optimize=True) as machine:
        for value in values:
            assert machine.invoke(value & ((1 << (ctypes.sizeof(ctype) * 8)) - 1)) == oracle(value)


def test_clang_abstract_class_tables_allow_concrete_dispatch(clang_allocation, tmp_path):
    source, native, relative = clang_allocation
    if not relative and '@_ZTV8Abstract' in source:
        assert 'ptr @__cxa_pure_virtual' in source and 'ptr @__cxa_deleted_virtual' in source
    oracle = native.dispatch
    oracle.argtypes = [ctypes.c_int32]
    oracle.restype = ctypes.c_int32
    with font(tmp_path, bitcode(source), function='dispatch', limits=LIMITS,
              pointer_model='virtual' if relative else 'opaque') as machine:
        for value in (0, 5, 101):
            assert machine.invoke(value) == oracle(value)


@pytest.mark.parametrize('symbol,params', [('_Znwm', ''), ('_ZnamSt11align_val_t', ', i64')])
@pytest.mark.parametrize('nounwind', ['', 'nounwind'])
def test_throwing_new_preserves_resource_limit_and_unwind_diagnostic(symbol, params, nounwind):
    source = f'''
declare nonnull ptr @{symbol}(i64{params})
define i1 @compute(i64 %size) {nounwind} {{
    %memory = call ptr @{symbol}(i64 %size{', i64 32' if params else ''})
    %allocated = icmp ne ptr %memory, null
    ret i1 %allocated
}}
'''
    program = compile_ir(source, limits=Limits(max_memory_bytes=16))
    assert evaluate(program, [16]) == ((1,), set())
    assert 'limit.heap_alloc_bytes' in evaluate(program, [17])[1]
    failure = 'undefined_behavior' if nounwind else 'uncaught_exception'
    assert evaluate(program, [(1 << 64) - 1])[1] == {'trap.' + failure}


VIRTUAL_SLOTS = '''
declare void @__cxa_pure_virtual() noreturn nounwind
declare void @__cxa_deleted_virtual() noreturn nounwind
@slots = constant [3 x ptr] [ptr @method, ptr @__cxa_pure_virtual, ptr @__cxa_deleted_virtual]

define i32 @method(ptr %this, i32 %value) {
    %result = add i32 %value, 19
    ret i32 %result
}

define i32 @compute(i32 %index, i32 %value) {
    %slot = getelementptr inbounds [3 x ptr], ptr @slots, i32 0, i32 %index
    %method = load ptr, ptr %slot
    %result = call i32 %method(ptr null, i32 %value)
    ret i32 %result
}

define i32 @pure() {
    call void @__cxa_pure_virtual()
    unreachable
}
'''


@pytest.mark.parametrize('pointer_model', ['opaque', 'virtual'])
def test_itanium_virtual_stubs_in_typed_slots(pointer_model, tmp_path):
    with font(tmp_path, bitcode(VIRTUAL_SLOTS), function='compute',
              pointer_model=pointer_model) as machine:
        assert machine.invoke(0, 23) == 42
        for index, diagnostic in [(1, 'pure_virtual'), (2, 'deleted_virtual')]:
            with pytest.raises(WasmTrap, match=diagnostic):
                machine.invoke(index, 23)
    assert evaluate(compile_ir(VIRTUAL_SLOTS, function='pure'), [])[1] == {'trap.pure_virtual'}


@pytest.mark.parametrize('helper,rtti', [
    ('_ZSt17__throw_bad_allocv', '_ZTISt9bad_alloc'),
    ('_ZSt28__throw_bad_array_new_lengthv', '_ZTISt20bad_array_new_length'),
    ('_ZSt16__throw_bad_castv', '_ZTISt8bad_cast'),
    ('_ZSt18__throw_bad_typeidv', '_ZTISt10bad_typeid'),
    ('_ZSt21__throw_bad_exceptionv', '_ZTISt13bad_exception'),
])
def test_libstdcxx_throw_helpers_match_typed_handlers(helper, rtti):
    source = f'''
@{rtti} = external constant ptr
declare void @{helper}()
declare ptr @__cxa_begin_catch(ptr)
declare void @__cxa_end_catch()
declare i32 @__gxx_personality_v0(...)
define i32 @compute() personality ptr @__gxx_personality_v0 {{
    invoke void @{helper}() to label %unexpected unwind label %catch
unexpected:
    unreachable
catch:
    %landing = landingpad {{ptr, i32}} catch ptr @{rtti}
    %handle = extractvalue {{ptr, i32}} %landing, 0
    %caught = call ptr @__cxa_begin_catch(ptr %handle)
    call void @__cxa_end_catch()
    ret i32 42
}}
'''
    program = compile_ir(source, limits=Limits(max_memory_bytes=128, max_heap_alloc_bytes=4))
    assert evaluate(program, []) == ((42,), set())
