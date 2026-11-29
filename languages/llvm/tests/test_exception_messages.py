# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Check message ownership for standard Itanium exception objects."""

import ctypes
import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_exceptions import native_exception_library
from test_llvm import Limits, compile_ir, evaluate, font
from test_relative_vtables import RELATIVE_FLAG


LIMITS = Limits(max_steps=40,max_call_depth=8,max_memory_bytes=1024,max_heap_alloc_bytes=32,max_gates=32000)
PROGRAM = r'''
#include <exception>
#include <stdexcept>
#include <typeinfo>
#include <utility>

extern "C" int throw_message(int kind, int byte) {
    char text[4] = {'x',static_cast<char>(byte),'z',0};
    try {
        if (kind==0) throw std::runtime_error(text);
        if (kind==1) throw std::out_of_range("range");
        throw std::invalid_argument("arg");
    } catch (const std::exception& e) {
        return static_cast<unsigned char>(e.what()[1]) + !!dynamic_cast<const std::logic_error*>(&e);
    }
}

extern "C" int copy_message(int byte, int assign) {
    char text[2] = {static_cast<char>(byte),0};
    std::runtime_error original(text);
    text[0] = 'z';
    std::runtime_error copy(original);
    std::runtime_error assigned("other");
    assigned = copy;
    original = std::runtime_error("replaced");
    return static_cast<unsigned char>((assign ? assigned : copy).what()[0]);
}

extern "C" int move_message(int byte, int unused) {
    char text[2] = {static_cast<char>(byte),0};
    std::runtime_error first(text);
    std::runtime_error second(std::move(first));
    std::runtime_error third("T");
    third = std::move(second);
    return (static_cast<unsigned char>(first.what()[0]) << 16) |
           (static_cast<unsigned char>(second.what()[0]) << 8) |
            static_cast<unsigned char>(third.what()[0]);
}

extern "C" int rethrow_message(int byte, int unused) {
    char text[2] = {static_cast<char>(byte),0};
    std::exception_ptr saved;
    try {
        throw std::domain_error(text);
    } catch (...) {
        saved = std::current_exception();
    }
    text[0] = 'z';
    try {
        std::rethrow_exception(saved);
    } catch (const std::logic_error& last) {
        return static_cast<unsigned char>(last.what()[0]);
    }
}
'''


@pytest.fixture(scope='module', params=[(0,False),(1,False),(1,True),(0,True)],
                ids=['classic_o0','classic_o1','relative_o1','relative_o0'])
def clang_messages(request, tmp_path_factory):
    clang = shutil.which('clang++')
    if not clang:
        pytest.skip('Clang C++ unavailable')
    level,relative = request.param
    directory = tmp_path_factory.mktemp('exception-messages')
    path = directory/'messages.cc'
    path.write_text(PROGRAM)
    options = [f'-O{level}','-std=c++17',str(path)]
    flags = [RELATIVE_FLAG] if relative else []
    suffix = ['-c'] if relative else ['-S']
    emitted = subprocess.run([clang,*options,*flags,*suffix,'-emit-llvm','-o','-'],capture_output=True)
    if emitted.returncode and any(reason in emitted.stderr for reason in (
            b'unknown argument', b"'stdexcept' file not found")):
        pytest.skip('Clang relative vtables or standard C++ headers unavailable')
    assert emitted.returncode == 0, emitted.stderr.decode()
    return emitted.stdout,native_exception_library(directory,options),relative


@pytest.mark.parametrize('entry,inputs', [
    ('throw_message',[(0,0),(0,255),(0,65),(1,5),(2,9)]),
    ('copy_message',[(0,0),(5,0),(255,1)]),
    ('move_message',[(0,0),(131,0)]),
    ('rethrow_message',[(0,0),(42,0),(255,0)]),
])
def test_clang_exception_messages_match_native(clang_messages, entry, inputs, tmp_path):
    source,native,relative = clang_messages
    oracle = getattr(native,entry)
    oracle.argtypes = [ctypes.c_int32,ctypes.c_int32]
    oracle.restype = ctypes.c_int32
    with font(tmp_path,source,function=entry,pointer_model='virtual' if relative else 'opaque',
              limits=LIMITS,optimize=True) as machine:
        for args in inputs:
            assert machine.invoke(*args)==oracle(*args)


LIFETIME = '''
declare void @_ZNSt13runtime_errorC1EPKc(ptr, ptr)
declare void @_ZNSt13runtime_errorC1ERKS_(ptr, ptr)
declare void @_ZNSt13runtime_errorD1Ev(ptr)
declare ptr @_ZNKSt13runtime_error4whatEv(ptr)
@text = private constant [5 x i8] c"word\\00"
define i8 @compute(i1 %after_release) {
    %first = alloca [16 x i8],align 8
    %copy = alloca [16 x i8],align 8
    call void @_ZNSt13runtime_errorC1EPKc(ptr %first,ptr @text)
    call void @_ZNSt13runtime_errorC1ERKS_(ptr %copy,ptr %first)
    %message = call ptr @_ZNKSt13runtime_error4whatEv(ptr %first)
    call void @_ZNSt13runtime_errorD1Ev(ptr %first)
    %word = load i8,ptr %message
    call void @_ZNSt13runtime_errorD1Ev(ptr %copy)
    br i1 %after_release,label %dead,label %done
dead:
    %stale = load i8,ptr %message
    ret i8 %stale
done:
    ret i8 %word
}
'''


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('deleting',[False,True])
def test_copy_keeps_message_alive_until_final_destruction(pointer_model,deleting):
    source = LIFETIME
    if deleting:
        source = 'declare ptr @_Znwm(i64)\n'+source.replace('%copy = alloca [16 x i8],align 8',
                                                            '%copy = call ptr @_Znwm(i64 16)')
        source = source.replace('call void @_ZNSt13runtime_errorD1Ev(ptr %copy)', '''
    %table = load ptr,ptr %copy,align 8
    %slot = getelementptr ptr,ptr %table,i64 1
    %delete = load ptr,ptr %slot,align 8
    call void %delete(ptr %copy)
''')
    program = compile_ir(bitcode(source),limits=LIMITS,pointer_model=pointer_model)
    assert evaluate(program,[0])==((ord('w'),),set())
    assert evaluate(program,[1])[1]=={'trap.invalid_memory'}


def test_message_length_limit_includes_the_nul():
    limits = Limits(max_memory_bytes=256,max_heap_alloc_bytes=4)
    limited = compile_ir(LIFETIME,limits=limits)
    assert evaluate(limited,[0])[1]=={'limit.heap_alloc_bytes'}
    unterminated = LIFETIME.replace('[5 x i8] c"word\\00"','[4 x i8] c"word"')
    assert evaluate(compile_ir(unterminated,limits=limits),[0])[1]=={'trap.invalid_memory'}
    exact = compile_ir(LIFETIME,limits=Limits(max_memory_bytes=256,max_heap_alloc_bytes=5))
    assert evaluate(exact,[0])==((ord('w'),),set())


def test_strlen_checks_owned_message_liveness_with_hashing_enabled():
    source = '''
declare i64 @strlen(ptr)
declare i64 @_ZSt11_Hash_bytesPKvmm(ptr,i64,i64)
'''+LIFETIME.replace('%word = load i8,ptr %message', '''
    %unused = call i64 @_ZSt11_Hash_bytesPKvmm(ptr %message,i64 0,i64 0)
    %size = call i64 @strlen(ptr %message)
    %word = trunc i64 %size to i8
''').replace('%stale = load i8,ptr %message', '''
    %released = call i64 @strlen(ptr %message)
    %stale = trunc i64 %released to i8
''')
    program = compile_ir(bitcode(source),limits=LIMITS)
    assert evaluate(program,[0])==((4,),set())
    assert evaluate(program,[1])[1]=={'trap.invalid_memory'}


def test_relative_message_pointer_decodes_partial_byte_write():
    source = '''
@_ZTVSt13runtime_error = external constant { [5 x i32] }
@text = private constant [5 x i8] c"word\\00"
declare void @_ZNSt13runtime_errorC1EPKc(ptr, ptr)
declare ptr @_ZNKSt13runtime_error4whatEv(ptr)
define i8 @compute(i1 %edit) {
    %object = alloca [16 x i8],align 8
    call void @_ZNSt13runtime_errorC1EPKc(ptr %object,ptr @text)
    %slot = getelementptr i8,ptr %object,i64 8
    %offset = zext i1 %edit to i8
    store i8 %offset,ptr %slot
    %message = call ptr @_ZNKSt13runtime_error4whatEv(ptr %object)
    %byte = load i8,ptr %message
    ret i8 %byte
}
'''
    program = compile_ir(bitcode(source),limits=LIMITS,pointer_model='virtual')
    assert evaluate(program,[0])==((ord('w'),),set())
    assert evaluate(program,[1])==((ord('o'),),set())


@pytest.mark.parametrize('suffix', [
    '11logic_error','13runtime_error','12domain_error','16invalid_argument',
    '12length_error','12out_of_range','11range_error','14overflow_error','15underflow_error',
])
def test_throw_helpers_preserve_message_and_release_it(suffix):
    typename = suffix.lstrip('0123456789')
    helper = '__throw_'+typename
    logic_family = ('11logic_error','12domain_error','16invalid_argument','12length_error','12out_of_range')
    base = '11logic_error' if suffix in logic_family else '13runtime_error'
    source = f'''
declare i32 @__gxx_personality_v0(...)
declare void @_ZSt{len(helper)}{helper}PKc(ptr)
declare ptr @__cxa_begin_catch(ptr)
declare void @__cxa_end_catch()
declare ptr @_ZNKSt{base}4whatEv(ptr)
@_ZTISt{suffix} = external constant ptr
@text = private constant [6 x i8] c"error\\00"
define i8 @compute(i1 %stale) personality ptr @__gxx_personality_v0 {{
    invoke void @_ZSt{len(helper)}{helper}PKc(ptr @text) to label %impossible unwind label %catch
impossible:
    unreachable
catch:
    %pad = landingpad {{ptr,i32}} catch ptr @_ZTISt{suffix}
    %handle = extractvalue {{ptr,i32}} %pad,0
    %object = call ptr @__cxa_begin_catch(ptr %handle)
    %table = load ptr,ptr %object,align 8
    %slot = getelementptr ptr,ptr %table,i64 2
    %what = load ptr,ptr %slot,align 8
    %message = call ptr %what(ptr %object)
    %byte = load i8,ptr %message
    call void @__cxa_end_catch()
    br i1 %stale,label %dead,label %done
dead:
    %released = load i8,ptr %message
    ret i8 %released
done:
    ret i8 %byte
}}
'''
    program = compile_ir(bitcode(source),limits=LIMITS)
    assert evaluate(program,[0])==((ord('e'),),set())
    assert evaluate(program,[1])[1]=={'trap.invalid_memory'}
