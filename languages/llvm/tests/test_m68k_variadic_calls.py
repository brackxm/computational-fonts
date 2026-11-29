# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""m68k ELF stack slots and pointer-valued variadic cursors."""

import pytest

from test_bits_hints import bitcode
from test_llvm import Limits, font
from test_stack32_variadic_calls import DECLARATIONS, frontend_ir


TARGET = 'm68k-unknown-linux-gnu'
TRIPLE = f'target triple = "{TARGET}"\n'
CLANG_SOURCE = '''
typedef __builtin_va_list Va;
typedef unsigned U;
typedef unsigned long long W;
typedef struct { U a, b; } Header;
typedef struct { U a; U *p; U b; } Result;

__attribute__((noinline)) Result read(Header header, U fixed, ...) {
    Va ap, clone;
    __builtin_va_start(ap, fixed);
    __builtin_va_copy(clone, ap);
    double d = __builtin_va_arg(ap, double);
    W wide = __builtin_va_arg(ap, W);
    int narrow = __builtin_va_arg(ap, int);
    U *pointer = __builtin_va_arg(ap, U *);
    double again = __builtin_va_arg(clone, double);
    __builtin_va_end(clone);
    __builtin_va_end(ap);
    return (Result){header.a + 3*header.b + fixed + (U)d + (U)wide + narrow, pointer,
                    (U)again + (U)(wide >> 32)};
}

U compute(U x, U y) {
    Result result = read((Header){7, 11}, 13, 17.0, ((W)x << 32) | y, -9, &x);
    return result.a + result.b + *result.p;
}
'''


@pytest.mark.parametrize('level',['0','1'])
def test_clang_m68k_variadic_scalars_and_copy(tmp_path,level):
    source = frontend_ir(tmp_path,CLANG_SOURCE,TARGET,level)
    assert 'sret(' in source and 'byval(' in source and 'va_arg ' in source
    with font(tmp_path,bitcode(source) if level=='1' else source,function='compute',
              limits=Limits(max_memory_bytes=256,max_steps=50),optimize=True) as machine:
        assert machine.manifest['byte_order']=='big'
        assert machine.manifest['optimization_skipped']['reason']=='variadic-calls'
        for x,y in ((0,0),(37,52),(0xffffffff,0xfffffffe)):
            assert machine.invoke(x,y)==((2*x+y+78)&0xffffffff)


def test_m68k_inline_byval_and_wide_carrier(tmp_path):
    source = TRIPLE+DECLARATIONS+'''
%Small = type <{ i8, i16 }>
%Record = type { i32, ptr, i16 }

define i32 @read(ptr %original, ...) {
  %lists = alloca { i16, ptr, ptr }, align 2
  %list = getelementptr { i16, ptr, ptr }, ptr %lists, i32 0, i32 1
  %copy = getelementptr { i16, ptr, ptr }, ptr %lists, i32 0, i32 2
  call void @llvm.va_start.p0(ptr %list)
  call void @llvm.va_copy.p0(ptr %copy, ptr %list)
  %inline_address = load ptr, ptr %copy, align 2
  store i8 5, ptr %inline_address, align 1
  %small = va_arg ptr %list, %Small
  %first = extractvalue %Small %small, 0
  %second = extractvalue %Small %small, 1
  %wide = va_arg ptr %list, i65
  %record = va_arg ptr %list, %Record
  %narrow = va_arg ptr %list, i32
  %a = zext i8 %first to i32
  %b = zext i16 %second to i32
  %upper = lshr i65 %wide, 64
  %from_top = trunc i65 %upper to i32
  %low = trunc i65 %wide to i32
  %count = extractvalue %Record %record, 0
  %reference = extractvalue %Record %record, 1
  %suffix = extractvalue %Record %record, 2
  %read = load i32, ptr %reference, align 2
  %unchanged = load i8, ptr %original, align 1
  %old = zext i8 %unchanged to i32
  %tail = zext i16 %suffix to i32
  %s0 = add i32 %a, %b
  %s1 = add i32 %s0, %from_top
  %s2 = add i32 %s1, %low
  %s3 = add i32 %s2, %count
  %s4 = add i32 %s3, %read
  %s5 = add i32 %s4, %old
  %s6 = add i32 %s5, %tail
  %result = add i32 %s6, %narrow
  ret i32 %result
}

define i32 @compute(i32 %x) {
  %small = alloca %Small, align 1
  %record = alloca %Record, align 2
  %reference = alloca i32, align 2
  store %Small <{ i8 13, i16 17 }>, ptr %small, align 1
  store i32 %x, ptr %reference, align 2
  %value = insertvalue %Record { i32 19, ptr poison, i16 23 }, ptr %reference, 1
  store %Record %value, ptr %record, align 2
  %low = zext i32 %x to i65
  %wide = or i65 %low, 18446744073709551616
  %result = call i32 (ptr, ...) @read(ptr %small, ptr byval(%Small) align 1 %small,
                                    i65 %wide, ptr byval(%Record) align 2 %record, i16 signext -7)
  ret i32 %result
}
'''
    with font(tmp_path,bitcode(source),function='compute',limits=Limits(max_memory_bytes=64)) as machine:
        for value in (0,123,0xffffffff):
            assert machine.invoke(value)==((2*value+71)&0xffffffff)


def test_m68k_raw_narrow_va_arg_uses_native_cursor_width(tmp_path):
    source = TRIPLE+DECLARATIONS+'''
define i32 @read(i32 %fixed, ...) {
  %list = alloca ptr, align 2
  call void @llvm.va_start.p0(ptr %list)
  %a = va_arg ptr %list, i8
  %b = va_arg ptr %list, i8
  %c = va_arg ptr %list, i16
  %tail = va_arg ptr %list, i32
  %hi = zext i8 %a to i32
  %mid = zext i8 %b to i32
  %lo = zext i16 %c to i32
  %upper = shl i32 %hi, 24
  %middle = shl i32 %mid, 16
  %ab = or i32 %upper, %middle
  %packed = or i32 %ab, %lo
  %result = xor i32 %packed, %tail
  ret i32 %result
}

define i32 @compute(i32 %x) {
  %result = call i32 (i32, ...) @read(i32 0, i32 %x, i32 287454020)
  ret i32 %result
}
'''
    with font(tmp_path,source,function='compute',limits=Limits(max_memory_bytes=16)) as machine:
        assert machine.invoke(0x12345678)==0x12345678^0x11223344


@pytest.mark.parametrize('words',[2,3],ids=['register-result','hidden-result-pointer'])
def test_m68k_double_read_aligns_past_the_named_slots(tmp_path,words):
    result = f'[{words} x i32]'
    padding = ', i32 -1' if words==2 else ''
    source = TRIPLE+DECLARATIONS+f'''
define {result} @read(i32 %fixed, ...) {{
  %list = alloca ptr, align 2
  call void @llvm.va_start.p0(ptr %list)
  %before = load ptr, ptr %list, align 2
  %value = va_arg ptr %list, double
  %end = load ptr, ptr %list, align 2
  %address = ptrtoint ptr %before to i32
  %after = ptrtoint ptr %end to i32
  %distance = sub i32 %after, %address
  %bits = bitcast double %value to i64
  %upper = lshr i64 %bits, 32
  %high = trunc i64 %upper to i32
  %r0 = insertvalue {result} zeroinitializer, i32 %high, 0
  %result = insertvalue {result} %r0, i32 %distance, 1
  ret {result} %result
}}

define {{ i32, i32 }} @compute(i32 %x) {{
  %wide = zext i32 %x to i64
  %bits = shl i64 %wide, 32
  %input = bitcast i64 %bits to double
  %values = call {result} (i32, ...) @read(i32 0{padding}, double %input)
  %high = extractvalue {result} %values, 0
  %distance = extractvalue {result} %values, 1
  %r0 = insertvalue {{ i32, i32 }} poison, i32 %high, 0
  %result = insertvalue {{ i32, i32 }} %r0, i32 %distance, 1
  ret {{ i32, i32 }} %result
}}
'''
    with font(tmp_path,source,function='compute',pointer_model='virtual',
              limits=Limits(max_memory_bytes=24)) as machine:
        assert machine.invoke(0x3fe00000)==(0x3fe00000,12 if words==2 else 8)
