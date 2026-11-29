# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""LLVM Swift error slots, explicit contexts, and async frame records."""

import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode, native
from test_llvm import font
from fontcircuit.runtime import WasmTrap
from llvmfont import LLVMError, Limits, compile_ir


SWIFT_ERROR = '''define swiftcc i32 @worker(i1 %fail, ptr swiftself %self, ptr swifterror %error) {
  br i1 %fail, label %bad, label %good
bad:
  store ptr %self, ptr %error
  ret i32 0
good:
  store ptr null, ptr %error
  %value = load i32, ptr %self
  %sum = add i32 %value, 7
  ret i32 %sum
}
define swiftcc i32 @forward(i1 %fail, ptr swiftself %self, ptr swifterror %error) {
  %value = call swiftcc i32 @worker(i1 %fail, ptr swiftself %self, ptr swifterror %error)
  ret i32 %value
}
define i32 @f(i32 %fail, i32 %x) {
  %self = alloca i32
  %error = alloca swifterror ptr
  %other = alloca swifterror ptr
  store i32 %x, ptr %self
  store ptr null, ptr %error
  store ptr %self, ptr %other
  %will_fail = icmp ne i32 %fail, 0
  %value = call swiftcc i32 @forward(i1 %will_fail, ptr swiftself %self, ptr swifterror %error)
  %error_value = load ptr, ptr %error
  %other_value = load ptr, ptr %other
  %separate = icmp eq ptr %other_value, %self
  %failed = icmp ne ptr %error_value, null
  br i1 %failed, label %bad, label %good
bad:
  %error_number = load i32, ptr %error_value
  br label %done
good:
  br label %done
done:
  %selected = phi i32 [ %error_number, %bad ], [ %value, %good ]
  %result = select i1 %separate, i32 %selected, i32 0
  ret i32 %result
}'''


@pytest.mark.parametrize('optimize',[False,True])
def test_swiftself_and_swifterror_through_nested_calls(tmp_path,optimize):
    source = bitcode(SWIFT_ERROR) if optimize else SWIFT_ERROR
    with font(tmp_path,source,function='f',optimize=optimize) as machine:
        for fail in (0,1,5):
            for value in (0,17,0xffffffff):
                assert machine.invoke(fail,value)==((value+(7 if fail==0 else 0))&0xffffffff)


@pytest.mark.skipif(llvm.get_default_triple().split('-')[0]!='x86_64',reason='x86-64 native Swift ABI')
def test_swift_error_slot_matches_native_llvm(tmp_path):
    with native(SWIFT_ERROR,32,(32,32)) as reference, font(tmp_path,SWIFT_ERROR,function='f') as machine:
        for args in ((0,51),(1,51),(0,0xffffffff),(5,91)):
            assert machine.invoke(*args)==reference(*args)


@pytest.mark.parametrize('level',['0','1'])
def test_clang_swiftcall_frontend(tmp_path,level):
    clang = shutil.which('clang')
    if not clang: pytest.skip('Clang unavailable')
    source = tmp_path/'swiftcall.c'
    source.write_text('''static __attribute__((swiftcall, noinline))
unsigned handler(unsigned fail, unsigned *self __attribute__((swift_context)),
                 void **error __attribute__((swift_error_result))) {
    if (fail) {
        *error = self;
        return 0;
    }
    return *self + 7;
}
unsigned f(unsigned fail, unsigned value) {
    void *error = (void *)0;
    unsigned result = handler(fail, &value, &error);
    return error ? *(unsigned *)error : result;
}
''')
    frontend = subprocess.run([clang,'-O'+level,'-emit-llvm','-S',str(source),'-o','-'],
                              check=True,capture_output=True,text=True)
    assert all(spelling in frontend.stdout for spelling in ('swiftcc','swiftself','alloca swifterror'))
    with font(tmp_path,frontend.stdout,function='f') as machine:
        assert machine.invoke(0,37)==44
        assert machine.invoke(1,37)==37


def test_musttail_forwards_the_swift_error_slot(tmp_path):
    source = SWIFT_ERROR.replace('%value = call swiftcc i32 @worker','%value = musttail call swiftcc i32 @worker')
    with font(tmp_path,source,function='f',limits=Limits(max_call_depth=2)) as machine:
        assert machine.invoke(0,11)==18
        assert machine.invoke(1,11)==11


@pytest.mark.parametrize('optimize',[False,True])
def test_swift_error_result_is_written_back_on_the_normal_edge(tmp_path,optimize):
    source = '''@marker = global i32 32
@original = global i32 19
@_ZTIi = external constant ptr
declare i32 @__gxx_personality_v0(...)
declare ptr @__cxa_allocate_exception(i64)
declare void @__cxa_throw(ptr, ptr, ptr)
declare ptr @__cxa_begin_catch(ptr)
declare void @__cxa_end_catch()
define swiftcc void @worker(i1 %throw, ptr swifterror %error) {
  store ptr @marker, ptr %error
  br i1 %throw, label %bad, label %good
good:
  ret void
bad:
  %exception = call ptr @__cxa_allocate_exception(i64 4)
  store i32 9, ptr %exception
  call void @__cxa_throw(ptr %exception, ptr @_ZTIi, ptr null)
  unreachable
}
define swiftcc void @forward(i1 %throw, ptr swifterror %error) {
  call swiftcc void @worker(i1 %throw, ptr swifterror %error)
  ret void
}
define i32 @f(i1 %throw) personality ptr @__gxx_personality_v0 {
  %error = alloca swifterror ptr
  store ptr @original, ptr %error
  invoke swiftcc void @forward(i1 %throw, ptr swifterror %error) to label %ok unwind label %catch
ok:
  br label %done
catch:
  %landing = landingpad { ptr, i32 } catch ptr @_ZTIi
  %token = extractvalue { ptr, i32 } %landing, 0
  %caught = call ptr @__cxa_begin_catch(ptr %token)
  call void @__cxa_end_catch()
  br label %done
done:
  %payload = load ptr, ptr %error
  %value = load i32, ptr %payload
  ret i32 %value
}'''
    with font(tmp_path,source,function='f',optimize=optimize) as machine:
        assert machine.invoke(0)==32
        assert machine.invoke(1)==19


SWIFT_ASYNC = '''declare ptr @llvm.swift.async.context.addr()
@replacement = global i32 5
define i32 @without_context() noinline {
  %slot = call ptr @llvm.swift.async.context.addr()
  %initial = load ptr, ptr %slot
  %empty = icmp eq ptr %initial, null
  store ptr @replacement, ptr %slot
  %result = select i1 %empty, i32 13, i32 0
  ret i32 %result
}
define swiftcc i32 @body(ptr swiftasync %ctx) noinline {
  %first = call ptr @llvm.swift.async.context.addr()
  %context = load ptr, ptr %first
  %value = load i32, ptr %context
  %nested = call i32 @without_context()
  %second = call ptr @llvm.swift.async.context.addr()
  %kept = load ptr, ptr %second
  %same_context = icmp eq ptr %kept, %context
  store ptr @replacement, ptr %first
  %replaced = load ptr, ptr %second
  %next = load i32, ptr %replaced
  %sum = add i32 %value, %nested
  %total = add i32 %sum, %next
  %result = select i1 %same_context, i32 %total, i32 0
  ret i32 %result
}
define i32 @f(i32 %x) {
  %context = alloca i32
  store i32 %x, ptr %context
  %result = call swiftcc i32 @body(ptr swiftasync %context)
  ret i32 %result
}'''


@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_swift_async_slot_is_writable_and_frame_local(tmp_path,optimize,pointer_model):
    source = bitcode(SWIFT_ASYNC) if optimize else SWIFT_ASYNC
    with font(tmp_path,source,function='f',optimize=optimize,pointer_model=pointer_model) as machine:
        for value in (0,31,0xffffffff):
            assert machine.invoke(value)==((value+18)&0xffffffff)


@pytest.mark.skipif(llvm.get_default_triple().split('-')[0]!='x86_64',reason='x86-64 native Swift ABI')
def test_swift_async_context_matches_native_llvm(tmp_path):
    with native(SWIFT_ASYNC,32,(32,)) as reference, font(tmp_path,SWIFT_ASYNC,function='f') as machine:
        for value in (0,31,0xffffffff):
            assert machine.invoke(value)==reference(value)


def test_swifttailcc_recreates_the_async_slot_from_the_forwarded_context(tmp_path):
    source = SWIFT_ASYNC.replace('swiftcc','swifttailcc')
    source = source.replace('define i32 @f(','''define swifttailcc i32 @forward(ptr swiftself %self, ptr swiftasync %ctx) {
  %before = call ptr @llvm.swift.async.context.addr()
  store ptr @replacement, ptr %before
  %result = musttail call swifttailcc i32 @body(ptr swiftasync %ctx)
  ret i32 %result
}
define i32 @f(''')
    source = source.replace('call swifttailcc i32 @body(ptr swiftasync %context)',
                            'call swifttailcc i32 @forward(ptr swiftself %context, ptr swiftasync %context)')
    with font(tmp_path,source,function='f',limits=Limits(max_call_depth=3)) as machine:
        assert machine.invoke(31)==49


@pytest.mark.parametrize('attribute',['swiftself','swiftasync','swifterror','byref(i32) swiftself'])
def test_swift_parameter_attributes_match_at_direct_and_indirect_calls(tmp_path,attribute):
    source = '''define swiftcc i32 @marked(ptr ATTR %p) { ret i32 41 }
define swiftcc i32 @ordinary(ptr BASE %p) { ret i32 0 }
define i32 @f(i1 %matched) {
  %p = ALLOCA
  %target = select i1 %matched, ptr @marked, ptr @ordinary
  %result = call swiftcc i32 %target(ptr ATTR %p)
  ret i32 %result
}'''.replace('ATTR',attribute).replace('BASE','byref(i32)' if 'byref' in attribute else '')
    source = source.replace('ALLOCA','alloca swifterror ptr' if attribute=='swifterror' else 'alloca i32')
    with font(tmp_path,source,function='f') as machine:
        assert machine.manifest['indirect_calls'][0]['targets']==['marked']
        assert machine.invoke(1)==41
        with pytest.raises(WasmTrap,match='invalid_indirect_call'): machine.invoke(0)
    with pytest.raises(LLVMError,match='signature mismatch'):
        compile_ir(source.replace('i32 %target(ptr','i32 @ordinary(ptr'),function='f')


def test_swift_async_context_slot_dies_with_its_frame(tmp_path):
    source = '''declare ptr @llvm.swift.async.context.addr()
define ptr @escape() {
  %slot = call ptr @llvm.swift.async.context.addr()
  ret ptr %slot
}
define i1 @f() {
  %slot = call ptr @escape()
  %ctx = load ptr, ptr %slot
  %empty = icmp eq ptr %ctx, null
  ret i1 %empty
}'''
    with font(tmp_path,source,function='f') as machine:
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke()
