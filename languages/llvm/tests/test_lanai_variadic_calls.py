# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Lanai ELF stack slots and pointer-valued variadic cursors."""

import pytest

from test_bits_hints import bitcode
from test_llvm import Limits, font
from test_stack32_variadic_calls import DECLARATIONS, frontend_ir


TARGET = 'lanai-unknown-unknown-elf'
TRIPLE = f'target triple = "{TARGET}"\n'
CLANG_SOURCE = '''
typedef __builtin_va_list Va;
typedef unsigned U;
typedef unsigned long long W;
typedef struct { U a, b; } Header;
typedef struct { U a, b, c, d, e; } Payload;
typedef struct { U a; U *p; U b; } Result;

__attribute__((noinline)) Result read(Header header, U fixed, ...) {
    Va ap, clone;
    __builtin_va_start(ap, fixed);
    __builtin_va_copy(clone, ap);
    double d = __builtin_va_arg(ap, double);
    W wide = __builtin_va_arg(ap, W);
    int narrow = __builtin_va_arg(ap, int);
    U *pointer = __builtin_va_arg(ap, U *);
    Payload payload = __builtin_va_arg(ap, Payload);
    double again = __builtin_va_arg(clone, double);
    __builtin_va_end(clone);
    __builtin_va_end(ap);
    return (Result){header.a + 3*header.b + fixed + (U)d + (U)wide + narrow + payload.c,
                    pointer, (U)again + (U)(wide >> 32)};
}

U compute(U x, U y) {
    Result result = read((Header){7, 11}, 13, 17.0, ((W)x << 32) | y, -9, &x,
                         (Payload){23, 25, 29, 31, 37});
    return result.a + result.b + *result.p;
}
'''


@pytest.mark.parametrize('level',['0','1'])
def test_clang_lanai_variadic_arguments_and_copy(tmp_path,level):
    source = frontend_ir(tmp_path,CLANG_SOURCE,TARGET,level)
    assert all(attribute in source for attribute in ('sret(', 'byval(', ' inreg ', 'va_arg '))
    with font(tmp_path,bitcode(source) if level=='1' else source,function='compute',
              limits=Limits(max_memory_bytes=256,max_steps=50),optimize=True) as machine:
        assert machine.manifest['byte_order']=='big'
        assert machine.manifest['optimization_skipped']['reason']=='variadic-calls'
        for x,y in ((0,0),(37,52),(0xffffffff,0xfffffffe)):
            assert machine.invoke(x,y)==((2*x+y+107)&0xffffffff)


def test_lanai_narrow_slots_and_indirect_byval(tmp_path):
    source = TRIPLE+DECLARATIONS+'''
%Record = type { i32, ptr, i32 }

define i32 @read(ptr inreg %original, ...) {
  %cursor = alloca ptr
  call void @llvm.va_start.p0(ptr %cursor)
  %small = va_arg ptr %cursor, i8
  %medium = va_arg ptr %cursor, i16
  %record = va_arg ptr %cursor, ptr
  %last = va_arg ptr %cursor, i32
  %referent_slot = getelementptr %Record, ptr %record, i32 0, i32 1
  %referent = load ptr, ptr %referent_slot, align 4
  %value = load i32, ptr %referent
  store i32 99, ptr %record
  %untouched = load i32, ptr %original
  %a = sext i8 %small to i32
  %b = zext i16 %medium to i32
  %s0 = add i32 %a, %b
  %s1 = add i32 %s0, %last
  %s2 = add i32 %s1, %value
  %result = add i32 %s2, %untouched
  ret i32 %result
}

define i32 @compute(i32 inreg %x) {
  %record = alloca %Record
  %referent = alloca i32
  store i32 %x, ptr %referent
  %payload = insertvalue %Record { i32 23, ptr poison, i32 99 }, ptr %referent, 1
  store %Record %payload, ptr %record
  %value = call i32 (ptr, ...) @read(ptr inreg %record, i8 signext -7, i16 zeroext 5678,
                                   ptr byval(%Record) align 4 %record, i32 31)
  ret i32 %value
}
'''
    with font(tmp_path,bitcode(source),function='compute',limits=Limits(max_memory_bytes=64)) as machine:
        for value in (0,123,0xffffffff):
            assert machine.invoke(value)==((value+5725)&0xffffffff)


@pytest.mark.parametrize('needs_sret',[False,True],ids=['register-result','hidden-result-pointer'])
def test_lanai_wide_read_preserves_stack_phase(tmp_path,needs_sret):
    result = '{ i32, i32, ptr }' if needs_sret else '{ i32, i32 }'
    padding = '' if needs_sret else ', i32 -1'
    source = TRIPLE+DECLARATIONS+f'''
define {result} @read(i32 inreg %fixed, ...) {{
  %cursor = alloca ptr
  call void @llvm.va_start.p0(ptr %cursor)
  %start = load ptr, ptr %cursor
  %wide = va_arg ptr %cursor, i128
  %end = load ptr, ptr %cursor
  %tail = va_arg ptr %cursor, i32
  %before = ptrtoint ptr %start to i32
  %after = ptrtoint ptr %end to i32
  %distance = sub i32 %after, %before
  %shifted = lshr i128 %wide, 96
  %head = trunc i128 %shifted to i32
  %low = trunc i128 %wide to i32
  %mixed = xor i32 %head, %low
  %value = xor i32 %mixed, %tail
  %r0 = insertvalue {result} zeroinitializer, i32 %value, 0
  %r1 = insertvalue {result} %r0, i32 %distance, 1
  ret {result} %r1
}}

define {{ i32, i32 }} @compute(i32 inreg %x) {{
  %wide = zext i32 %x to i128
  %high = shl i128 %wide, 96
  %argument = or i128 %high, 2309737967
  %r = call {result} (i32, ...) @read(i32 inreg 0{padding}, i128 %argument, i32 987)
  %value = extractvalue {result} %r, 0
  %distance = extractvalue {result} %r, 1
  %r0 = insertvalue {{ i32, i32 }} poison, i32 %value, 0
  %r1 = insertvalue {{ i32, i32 }} %r0, i32 %distance, 1
  ret {{ i32, i32 }} %r1
}}
'''
    with font(tmp_path,source,function='compute',pointer_model='virtual',
              limits=Limits(max_memory_bytes=32)) as machine:
        for value in (0x01234567,0xffffffff):
            assert machine.invoke(value)==(value^0x89abcdef^987,16 if needs_sret else 20)
