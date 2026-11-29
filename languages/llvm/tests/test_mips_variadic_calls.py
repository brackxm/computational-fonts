# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Little-endian MIPS O32, N32, and N64 variadic argument layouts."""

import pytest

from test_bits_hints import bitcode
from test_llvm import Limits, WasmTrap, font
from test_stack32_variadic_calls import DECLARATIONS, FRONTEND, frontend_ir


TARGETS = ('mipsel-unknown-linux-gnu', 'mips64el-unknown-linux-gnuabin32', 'mips64el-unknown-linux-gnuabi64')


@pytest.mark.parametrize('target,pointer_width',zip(TARGETS,(32,32,64)))
@pytest.mark.parametrize('level',['0','1'])
def test_clang_mips_copies_cursor_and_reads_aggregate_carriers(tmp_path,target,pointer_width,level):
    source = frontend_ir(tmp_path,FRONTEND,target,level)
    call = next(line for line in source.splitlines() if 'call ' in line and '@read_args(' in line)
    assert 'inreg' in call and 'llvm.va_copy' in source
    with font(tmp_path,bitcode(source) if level=='1' else source,function='f',
              pointer_model='virtual',optimize=True,limits=Limits(max_memory_bytes=224)) as machine:
        assert machine.manifest.get('pointer_width',64)==pointer_width
        assert machine.manifest['optimization_skipped']['reason']=='variadic-calls'
        for value in (0,7,0xffffffff):
            assert machine.invoke(value)==((value+31)&0xffffffff)


@pytest.mark.parametrize('target',TARGETS)
def test_clang_mips_named_inreg_padded_vectors_and_register_boundary(tmp_path,target):
    source = frontend_ir(tmp_path,'''typedef __UINTPTR_TYPE__ PtrBits;
typedef unsigned long long U;
typedef unsigned Vec __attribute__((vector_size(16)));
typedef struct { unsigned a; unsigned b; } Pair;
#ifdef __mips64
typedef unsigned __int128 Wide;
#define PHASE_MASK 15
#else
typedef unsigned long long Wide;
#define PHASE_MASK 7
#endif
__attribute__((noinline)) Pair read_args(double a, Pair fixed, unsigned b, ...) {
    __builtin_va_list ap;
    __builtin_va_start(ap, b);
    PtrBits phase = (PtrBits)ap & PHASE_MASK;
    Vec vector = __builtin_va_arg(ap, Vec);
    Wide wide = __builtin_va_arg(ap, Wide);
    unsigned observed = *__builtin_va_arg(ap, unsigned *);
    unsigned tail = __builtin_va_arg(ap, unsigned);
    __builtin_va_end(ap);
    return (Pair){(unsigned)a + fixed.a + fixed.b + b + (unsigned)wide + vector[2] + observed + tail,
                  (unsigned)phase};
}
unsigned f(unsigned x) {
    unsigned value = 17;
    Pair r = read_args(2.0, (Pair){3, 4}, 5, (Vec){5, 6, 7, 8}, (Wide)x, &value, 11u);
    return r.a ^ (r.b << 24);
}
''',target,'1')
    call = next(line for line in source.splitlines() if 'call ' in line and '@read_args(' in line)
    assert 'inreg' in call and 'llvm.ptrmask' in source
    assert any(padding in call for padding in ('i32 undef','i32 poison','i64 undef','i64 poison'))
    # O32 returns the struct indirectly. Its cursor has four-byte phase
    # after the result pointer, aligned double, record pieces, and final i32.
    with font(tmp_path,bitcode(source),function='f',pointer_model='virtual',
              limits=Limits(max_memory_bytes=256)) as machine:
        phase = 4 if target==TARGETS[0] else 8
        for value in (0,7,0xffffffff):
            assert machine.invoke(value)==(((value+49)&0xffffffff) ^ (phase<<24))


@pytest.mark.parametrize('target,word,skip',zip(TARGETS,(32,64,64),(4,0,0)))
def test_mips_raw_wide_and_promoted_integer_slots(tmp_path,target,word,skip):
    source = f'target triple = "{target}"\n'+DECLARATIONS+f'''define i{word} @read(i32 %fixed, ...) {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %cursor = load ptr, ptr %list
  %wide_slot = getelementptr i8, ptr %cursor, i32 {skip}
  %low = load i{word}, ptr %wide_slot
  %wide = va_arg ptr %list, i128
  %high = lshr i128 %wide, {word}
  %piece = trunc i128 %high to i{word}
  %negative = va_arg ptr %list, i{word}
  %unsigned = va_arg ptr %list, i{word}
  call void @llvm.va_end.p0(ptr %list)
  %parts = add i{word} %low, %piece
  %sum = add i{word} %negative, %unsigned
  %result = add i{word} %parts, %sum
  ret i{word} %result
}}
define i{word} @f(i{word} %x) {{
  %lo = zext i{word} %x to i128
  %wide = or i128 %lo, {7<<word}
  %r = call i{word} (i32, ...) @read(i32 0, i128 %wide, i8 signext -3, i8 zeroext -3)
  ret i{word} %r
}}'''
    with font(tmp_path,source,function='f',limits=Limits(max_memory_bytes=96)) as machine:
        assert machine.invoke(10)==10+7-3+253


@pytest.mark.parametrize('target',TARGETS)
def test_mips_raw_byval_carrier_is_an_inline_copy(tmp_path,target):
    source = f'target triple = "{target}"\n'+DECLARATIONS+'''%Record = type { i64, ptr }
@referent = global i64 19
define i64 @read(ptr %original, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %cursor = load ptr, ptr %list
  %prior = getelementptr i8, ptr %cursor, i32 7
  %addr = ptrtoint ptr %prior to PTRINT
  %aligned = and PTRINT %addr, -8
  %copy = inttoptr PTRINT %aligned to ptr
  store i64 11, ptr %copy
  %record = va_arg ptr %list, %Record
  %copied = extractvalue %Record %record, 0
  %pointer = extractvalue %Record %record, 1
  %value = load i64, ptr %pointer
  %tail = va_arg ptr %list, i32
  %extended = zext i32 %tail to i64
  %uncopied = load i64, ptr %original
  %a = add i64 %copied, %value
  %b = add i64 %uncopied, %extended
  %r = add i64 %a, %b
  ret i64 %r
}
define i64 @f(i64 %x) {
  %record = alloca %Record
  store i64 %x, ptr %record
  %field = getelementptr %Record, ptr %record, i32 0, i32 1
  store ptr @referent, ptr %field
  %r = call i64 (ptr, ...) @read(ptr %record, ptr byval(%Record) align 8 %record, i32 3)
  ret i64 %r
}'''.replace('PTRINT','i64' if target==TARGETS[2] else 'i32')
    with font(tmp_path,bitcode(source),function='f',pointer_model='virtual',
              limits=Limits(max_memory_bytes=112)) as machine:
        assert machine.invoke(17)==50


def test_mips_n32_pointer_bits_are_extended_in_the_eight_byte_slot(tmp_path):
    source = f'target triple = "{TARGETS[1]}"\n'+DECLARATIONS+'''define i64 @read(i32 %named, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %bits = va_arg ptr %list, i64
  call void @llvm.va_end.p0(ptr %list)
  ret i64 %bits
}
define i64 @f(i32 %bits) {
  %pointer = inttoptr i32 %bits to ptr
  %r = call i64 (i32, ...) @read(i32 0, ptr %pointer)
  ret i64 %r
}'''
    with font(tmp_path,source,function='f',pointer_model='virtual') as machine:
        assert machine.invoke(0x70000000)==0x70000000
        assert machine.invoke(0x90000000)==0xffffffff90000000


@pytest.mark.parametrize('target,element,members,phase',[
    (TARGETS[0],32,4,4), (TARGETS[0],32,5,0),
    (TARGETS[1],32,3,8), (TARGETS[1],64,3,0),
    (TARGETS[2],64,2,8), (TARGETS[2],64,3,0),
])
def test_mips_implicit_return_pointer_changes_cursor_phase(tmp_path,target,element,members,phase):
    pointer_width = 64 if target==TARGETS[2] else 32
    mask = 7 if target==TARGETS[0] else 15
    result = f'[{members} x i{element}]'
    cursor_cast = '' if pointer_width==element else '  %wide = zext i32 %phase to i64\n'
    phase_value = '%wide' if cursor_cast else '%phase'
    source = f'target triple = "{target}"\n'+DECLARATIONS+f'''define {result} @read(i32 %named, ...) {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %cursor = load ptr, ptr %list
  %address = ptrtoint ptr %cursor to i{pointer_width}
  %phase = and i{pointer_width} %address, {mask}
{cursor_cast}  %value = va_arg ptr %list, i{element}
  %combined = add i{element} %value, {phase_value}
  %result = insertvalue {result} zeroinitializer, i{element} %combined, 0
  call void @llvm.va_end.p0(ptr %list)
  ret {result} %result
}}
define i{element} @f(i{element} %x) {{
  %r = call {result} (i32, ...) @read(i32 0, i{element} %x)
  %value = extractvalue {result} %r, 0
  ret i{element} %value
}}'''
    with font(tmp_path,source,function='f',pointer_model='virtual') as machine:
        assert machine.invoke(25)==25+phase
