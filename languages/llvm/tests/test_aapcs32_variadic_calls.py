# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""AAPCS32 variadic calls across the core-register save area and stack."""

import pytest

from test_bits_hints import bitcode
from test_llvm import Limits, font
from test_stack32_variadic_calls import DECLARATIONS, frontend_ir


CLANG_SOURCE = '''typedef __builtin_va_list Va;
typedef unsigned long long U64;
typedef unsigned V4 __attribute__((vector_size(16)));
typedef struct { unsigned first; unsigned *pointer; unsigned third; } Record;
typedef struct { U64 first; unsigned second; } Wide;
typedef struct { unsigned low, high; } Result;
__attribute__((noinline)) Result read_args(unsigned fixed, ...) {
    Va ap, cp;
    __builtin_va_start(ap, fixed);
    Record record = __builtin_va_arg(ap, Record);
    __builtin_va_copy(cp, ap);
    U64 first = __builtin_va_arg(ap, U64);
    double wide = __builtin_va_arg(ap, double);
    Wide aggregate = __builtin_va_arg(ap, Wide);
    V4 vector = __builtin_va_arg(ap, V4);
    unsigned last = *__builtin_va_arg(ap, unsigned *);
    U64 again = __builtin_va_arg(cp, U64);
    double also = __builtin_va_arg(cp, double);
    __builtin_va_end(cp);
    __builtin_va_end(ap);
    return (Result){fixed + record.first + *record.pointer + record.third + first + (unsigned)wide,
                    aggregate.second + vector[2] + last + again + (unsigned)also};
}
unsigned f(unsigned x) {
    unsigned y = 23;
    Result r = read_args(7u, (Record){11, &y, 17}, 19ull, 2.5, (Wide){21, 5}, (V4){1, 2, x, 4}, &y);
    return r.low + r.high;
}
'''


@pytest.mark.parametrize('target,level',[
    ('armv7-unknown-linux-gnueabi','0'),
    ('armv7-unknown-linux-gnueabihf','1'),
    ('thumbv7em-none-eabihf','1'),
    ('armv7-unknown-freebsd','1'),
    ('armv7-pc-windows-msvc','0'),
    ('armv7-pc-windows-msvc','1'),
])
def test_clang_aapcs32_register_stack_split_and_va_copy(tmp_path,target,level):
    source = frontend_ir(tmp_path,CLANG_SOURCE,target,level)
    call = next(line for line in source.splitlines() if 'call ' in line and '@read_args(' in line)
    for carrier in ('sret(', '[3 x i32]', '[2 x i64]', '<4 x i32>'):
        assert carrier in call
    assert 'llvm.va_copy' in source and 'llvm.ptrmask.p0.i32' in source
    if 'windows' in target: assert 'arm_aapcs_vfpcc' in call
    with font(tmp_path,bitcode(source) if level=='1' else source,function='f',
              pointer_model='virtual',optimize=True,limits=Limits(max_memory_bytes=256)) as machine:
        assert machine.manifest['pointer_width']==32
        assert machine.manifest['optimization_skipped']['reason']=='variadic-calls'
        for value in (0,7,0xffffffff):
            assert machine.invoke(value)==((value+128)&0xffffffff)


@pytest.mark.parametrize('convention',['ccc','arm_aapcscc','arm_aapcs_vfpcc'])
def test_aapcs32_inline_byval_copy_through_indirect_and_tail_calls(tmp_path,convention):
    source = '''target triple = "armv7-unknown-linux-gnueabihf"
target datalayout = "e-p:32:32-i64:64-n32-S64"
'''+DECLARATIONS+f'''
declare ptr @llvm.ptrmask.p0.i32(ptr,i32)
%Record = type {{ i64, ptr }}
@target = global i32 31
define {convention} i32 @read(ptr %original, ...) {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %initial = load ptr, ptr %list
  %pad = getelementptr i8, ptr %initial, i32 7
  %copy = call ptr @llvm.ptrmask.p0.i32(ptr %pad, i32 -8)
  store i64 23, ptr %copy, align 8
  %record = va_arg ptr %list, %Record
  %number = extractvalue %Record %record, 0
  %referent = extractvalue %Record %record, 1
  %value = load i32, ptr %referent
  %last = va_arg ptr %list, i32
  %unchanged = load i64, ptr %original
  %a = add i64 %number, %unchanged
  %small = trunc i64 %a to i32
  %b = add i32 %value, %last
  %result = add i32 %small, %b
  ret i32 %result
}}
define {convention} i32 @forward(ptr %original, ...) {{
  %r = musttail call {convention} i32 (ptr, ...) @read(ptr %original, ...)
  ret i32 %r
}}
define i32 @f(i1 %tail, i64 %x) {{
  %record = alloca %Record
  store i64 %x, ptr %record, align 8
  %field = getelementptr %Record, ptr %record, i32 0, i32 1
  store ptr @target, ptr %field
  %callee = select i1 %tail, ptr @forward, ptr @read
  %r = call {convention} i32 (ptr, ...) %callee(ptr %record, ptr byval(%Record) align 8 %record, i32 5)
  ret i32 %r
}}'''
    with font(tmp_path,source,function='f',pointer_model='virtual',
              limits=Limits(max_call_depth=3,max_memory_bytes=128)) as machine:
        assert machine.invoke(0,17)==machine.invoke(1,17)==76


def test_aapcs32_implicit_result_pointer_and_wide_carrier(tmp_path):
    source = 'target triple = "armv7-unknown-linux-gnueabi"\n'+DECLARATIONS+'''
%Reply = type { i32, i32, i32, i32, i32 }
define %Reply @read(i32 %first, i32 %second, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %p = load ptr, ptr %list
  %address = ptrtoint ptr %p to i32
  %phase = and i32 %address, 7
  %wide = va_arg ptr %list, i128
  %high = lshr i128 %wide, 64
  %word = trunc i128 %high to i32
  %last = va_arg ptr %list, i32
  %tag = add i32 %phase, %last
  %a = insertvalue %Reply zeroinitializer, i32 %tag, 0
  %b = insertvalue %Reply %a, i32 %word, 1
  ret %Reply %b
}
define i32 @f(i32 %x) {
  %bits = zext i32 %x to i128
  %wide = shl i128 %bits, 64
  %reply = call %Reply (i32, i32, ...) @read(i32 1, i32 2, i128 %wide, i32 13)
  %tag = extractvalue %Reply %reply, 0
  %word = extractvalue %Reply %reply, 1
  %r = add i32 %tag, %word
  ret i32 %r
}'''
    with font(tmp_path,source,function='f',pointer_model='virtual') as machine:
        assert machine.manifest['pointer_width']==32
        assert machine.invoke(25)==42
