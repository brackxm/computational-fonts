# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Itanium exception construction from standard-library string layouts."""

import ctypes
import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_exceptions import native_exception_library
from test_llvm import Limits, compile_ir, evaluate, font
from test_relative_vtables import RELATIVE_FLAG


LIMITS = Limits(max_steps=64,max_call_depth=8,max_heap_alloc_bytes=128,max_memory_bytes=1024,max_gates=32000)
PROGRAM = r'''
#include <stdexcept>
#include <string>

extern "C" int embedded_nul(int byte) {
    std::string text("a\0z",3);
    text[0] = static_cast<char>(byte);
    std::runtime_error error(text);
    text[0] = 'X';
    return static_cast<unsigned char>(error.what()[0]) |
           (static_cast<unsigned char>(error.what()[2]) << 8);
}

extern "C" int long_message(int byte) {
    std::string text("012345678901234567890123456789");
    text[23] = static_cast<char>(byte);
    try { throw std::out_of_range(text); }
    catch (const std::logic_error& error) { return static_cast<unsigned char>(error.what()[23]); }
}

extern "C" int shared_before_edit(int byte) {
    std::string text("shared");
    std::logic_error error(text);
    int aliased = text.c_str()==error.what();
    text[0] = static_cast<char>(byte);
    return (aliased << 16) | (static_cast<unsigned char>(error.what()[0]) << 8) |
           static_cast<unsigned char>(text.c_str()[0]);
}

extern "C" int survives_unwind(int byte) {
    try {
        const std::string text("captured");
        throw std::logic_error(text);
    } catch (const std::exception& error) {
        return static_cast<unsigned char>(error.what()[byte & 7]);
    }
}
'''


def compile_gnu_strings(directory,program,level,cow,relative=False):
    clang = shutil.which('clang++')
    if not clang: pytest.skip('Clang C++ unavailable')
    path = directory/'strings.cc'
    path.write_text(program)
    options = [f'-O{level}','-std=c++17','-stdlib=libstdc++',
               f'-D_GLIBCXX_USE_CXX11_ABI={0 if cow else 1}',str(path)]
    flags = [RELATIVE_FLAG] if relative else []
    emitted = subprocess.run([clang,*options,*flags,'-emit-llvm','-c','-o','-'],capture_output=True)
    if emitted.returncode and any(message in emitted.stderr for message in (
            b'unknown argument',b"'stdexcept' file not found",b'invalid library name',
    )):
        pytest.skip('libstdc++ headers or Clang relative vtables unavailable')
    assert emitted.returncode==0,emitted.stderr.decode()
    return emitted.stdout,native_exception_library(directory,options),'virtual' if relative or not level else 'opaque'


@pytest.fixture(scope='module',params=[
    (0,False,False),(1,False,False),(1,False,True),
    (0,True,False),(1,True,False),(1,True,True),
],ids=['gnu_o0','gnu_o1','gnu_relative','cow_o0','cow_o1','cow_relative'])
def clang_strings(request,tmp_path_factory):
    return compile_gnu_strings(tmp_path_factory.mktemp('exception-string-abi'),PROGRAM,*request.param)


@pytest.mark.parametrize('function',['embedded_nul','long_message','shared_before_edit','survives_unwind'])
def test_clang_gnu_string_construction_matches_native(clang_strings,function,tmp_path):
    source,native,pointer_model = clang_strings
    oracle = getattr(native,function)
    oracle.argtypes = [ctypes.c_int32]
    oracle.restype = ctypes.c_int32
    with font(tmp_path,source,function=function,limits=LIMITS,pointer_model=pointer_model,optimize=True) as machine:
        for byte in (0,17,131,255):
            assert machine.invoke(byte)==oracle(byte)


@pytest.mark.parametrize('cow',[False,True],ids=['gnu','cow'])
def test_clang_gnu_static_string_finalizers(cow,tmp_path):
    program = '''
#include <stdexcept>
#include <string>

static const std::string small("persistent");
static const std::string large("0123456789012345678901234567890123456789");

extern "C" int static_messages(unsigned index) {
    const std::runtime_error a(small), b(large);
    return static_cast<unsigned char>(a.what()[index & 7]) |
           (static_cast<unsigned char>(b.what()[23 + (index & 7)]) << 8);
}
'''
    source,native,pointer_model = compile_gnu_strings(tmp_path,program,1,cow)
    native.static_messages.argtypes = [ctypes.c_uint32]
    native.static_messages.restype = ctypes.c_int32
    with font(tmp_path,source,function='static_messages',limits=LIMITS,pointer_model=pointer_model) as machine:
        for index in (0,3,7,0):
            assert machine.invoke(index)==native.static_messages(index)


@pytest.mark.parametrize('cow',[False,True],ids=['gnu','cow'])
def test_gnu_string_finalizers_release_heap_storage(cow):
    destructor = '_ZNSsD2Ev' if cow else '_ZNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEED2Ev'
    source = f'''
@dso = global i8 0
@string = global [32 x i8] zeroinitializer,align 8
declare ptr @_Znwm(i64)
declare void @{destructor}(ptr)
declare i32 @__cxa_atexit(ptr,ptr,ptr)
declare void @__cxa_finalize(ptr)
define i8 @compute(i1 %early) {{
    %storage = call ptr @_Znwm(i64 {32 if cow else 8})
    %data = getelementptr i8,ptr %storage,i64 {24 if cow else 0}
    %capacity = getelementptr i8,ptr {'%storage' if cow else '@string'},i64 {8 if cow else 16}
    store i64 7,ptr %capacity,align 8
    store i8 42,ptr %data
    store ptr %data,ptr @string,align 8
    %registered = call i32 @__cxa_atexit(ptr @{destructor},ptr @string,ptr @dso)
    br i1 %early,label %finalize,label %read
finalize:
    call void @__cxa_finalize(ptr @dso)
    br label %read
read:
    %result = load i8,ptr %data
    ret i8 %result
}}
'''
    program = compile_ir(bitcode(source),limits=LIMITS)
    assert evaluate(program,[0])==((42,),set())
    assert evaluate(program,[1])[1]=={'trap.invalid_memory'}


@pytest.mark.parametrize('triple,version,alternate',[
    ('x86_64-unknown-linux-gnu',1,False),
    ('x86_64-unknown-linux-gnu',2,True),
    ('arm64-apple-macosx14.0.0',1,True),
])
def test_libcpp_message_uses_short_and_long_c_str(triple,version,alternate):
    constructor = f'_ZNSt13runtime_errorC1ERKNSt3__{version}12basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEEE'
    result = 'ptr' if triple.startswith('arm64-apple') else 'void'
    call = '%this = ' if result=='ptr' else ''
    representation = 0 if alternate else 16
    tag = 16 if alternate else 0
    short_text = 0 if alternate else 1
    short_tag = 23 if alternate else 0
    long_capacity = 32-(1<<63) if alternate else 33
    source = f'''
target triple = "{triple}"
@data = private constant [32 x i8] c"Long message with over 22 bytes\\00"
declare {result} @{constructor}(ptr,ptr)
declare ptr @_ZNKSt13runtime_error4whatEv(ptr)
define i8 @compute(i1 %long,i1 %after_nul) {{
    %object = alloca [16 x i8],align 8
    %string = alloca [24 x i8],align 8
    br i1 %long,label %large,label %small
large:
    %tag = getelementptr i8,ptr %string,i64 {tag}
    store i64 {long_capacity},ptr %tag,align 8
    %len = getelementptr i8,ptr %string,i64 8
    store i64 31,ptr %len,align 8
    %data = getelementptr i8,ptr %string,i64 {representation}
    store ptr @data,ptr %data,align 8
    br label %construct
small:
    %short_tag = getelementptr i8,ptr %string,i64 {short_tag}
    store i8 {3 if alternate else 6},ptr %short_tag
    %short = getelementptr i8,ptr %string,i64 {short_text}
    store [4 x i8] c"A\\00Z\\00",ptr %short
    br label %construct
construct:
    {call}call {result} @{constructor}(ptr %object,ptr %string)
    %text = call ptr @_ZNKSt13runtime_error4whatEv(ptr {'%this' if call else '%object'})
    %index = select i1 %after_nul,i64 2,i64 0
    %byte = getelementptr i8,ptr %text,i64 %index
    %read = load i8,ptr %byte
    ret i8 %read
}}
'''
    program = compile_ir(bitcode(source),limits=LIMITS)
    assert evaluate(program,[0,0])==((ord('A'),),set())
    assert evaluate(program,[1,0])==((ord('L'),),set())
    assert evaluate(program,[0,1])[1]=={'trap.invalid_memory'}


def test_gnu_string_growth_and_length_error_are_separate_from_heap_budget():
    source = '''
declare ptr @_ZNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEE9_M_createERmm(ptr,ptr,i64)
declare void @_ZdlPvm(ptr,i64)
declare i32 @__gxx_personality_v0(...)
declare ptr @__cxa_begin_catch(ptr)
declare void @__cxa_end_catch()
@_ZTISt12length_error = external constant ptr
define i64 @compute(i64 %wanted,i64 %old) personality ptr @__gxx_personality_v0 {
    %object = alloca [32 x i8],align 8
    %capacity = alloca i64,align 8
    store i64 %wanted,ptr %capacity,align 8
    %storage = invoke ptr @_ZNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEE9_M_createERmm(
        ptr %object,ptr %capacity,i64 %old) to label %done unwind label %catch
done:
    %length = load i64,ptr %capacity,align 8
    %size = add i64 %length,1
    call void @_ZdlPvm(ptr %storage,i64 %size)
    ret i64 %length
catch:
    %pad = landingpad {ptr,i32} catch ptr @_ZTISt12length_error
    %handle = extractvalue {ptr,i32} %pad,0
    %caught = call ptr @__cxa_begin_catch(ptr %handle)
    call void @__cxa_end_catch()
    ret i64 99
}
'''
    program = compile_ir(bitcode(source),limits=Limits(max_memory_bytes=256,max_heap_alloc_bytes=16))
    assert evaluate(program,[5,4])==((8,),set())
    assert evaluate(program,[5,5])==((5,),set())
    assert evaluate(program,[15,3])==((15,),set())
    assert evaluate(program,[16,3])[1]=={'limit.heap_alloc_bytes'}
    assert evaluate(program,[(1<<63)-1,0])==((99,),set())
