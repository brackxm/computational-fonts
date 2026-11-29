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

NARROW_SOURCE = '''typedef __builtin_va_list Va;
typedef unsigned _BitInt(24) U24;
typedef unsigned _BitInt(40) U40;
typedef unsigned _BitInt(65) U65;
typedef struct { unsigned char first, second, third; } Bytes;
#define noinline __attribute__((noinline))

noinline static unsigned read(Va *list) {
    _Float16 half = __builtin_va_arg(*list, _Float16);
    U24 narrow = __builtin_va_arg(*list, U24);
    Bytes bytes = __builtin_va_arg(*list, Bytes);
    U40 medium = __builtin_va_arg(*list, U40);
    U65 wide = __builtin_va_arg(*list, U65);
    return __builtin_bit_cast(unsigned short, half) + 3u * narrow
        + 5u * bytes.first + 7u * bytes.second + 11u * bytes.third
        + 13u * (unsigned)medium + 17u * (unsigned)(medium >> 32)
        + 19u * (unsigned)wide + 23u * (unsigned)(wide >> 32) + 29u * (unsigned)(wide >> 64);
}

noinline static unsigned registers(unsigned fixed, ...) {
    Va list;
    __builtin_va_start(list, fixed);
    unsigned result = read(&list);
    __builtin_va_end(list);
    return result;
}

noinline static unsigned spills(unsigned first, unsigned second, unsigned third, unsigned fourth, ...) {
    Va list;
    __builtin_va_start(list, fourth);
    unsigned result = read(&list);
    __builtin_va_end(list);
    return result;
}

#define VALUES __builtin_bit_cast(_Float16, (unsigned short)x), (U24)y, (Bytes){2, (unsigned char)x, 11}, \\
    ((U40)(x & 255) << 32) | y, ((U65)(y & 1) << 64) | ((U65)y << 32) | x

unsigned in_registers(unsigned x, unsigned y) { return registers(0, VALUES); }
unsigned on_stack(unsigned x, unsigned y) { return spills(0, 0, 0, 0, VALUES); }
'''


@pytest.mark.parametrize('target,level',[
    ('armv7-unknown-linux-gnueabi','0'),
    ('armv7-unknown-linux-gnueabihf','1'),
    ('thumbv7em-none-eabihf','1'),
    ('armv7-unknown-freebsd','1'),
    ('armv7-pc-windows-msvc','0'),
    ('armv7-pc-windows-msvc','1'),
    ('armebv7-unknown-linux-gnueabi','0'),
    ('armebv7-unknown-linux-gnueabihf','1'),
    ('thumbebv7em-none-eabihf','1'),
    ('armebv7-unknown-freebsd','1'),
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


@pytest.mark.parametrize('level',['0','1'])
@pytest.mark.parametrize('entry',['in_registers','on_stack'])
def test_clang_big_endian_aapcs32_narrow_slots(tmp_path,level,entry):
    source = frontend_ir(tmp_path,NARROW_SOURCE,'armebv8-unknown-linux-gnueabi',level,
                         flags=('-march=armv8.2-a+fp16',))
    with font(tmp_path,bitcode(source) if level=='1' else source,function=entry,
              pointer_model='virtual',limits=Limits(max_memory_bytes=384)) as machine:
        for x,y in ((0,0),(0x12345678,0x76543210),(0xffffffff,0xfedcba99)):
            expected = ((x&0xffff) + 3*(y&0xffffff) + 5*2 + 7*(x&0xff) + 11*11
                        + 13*y + 17*(x&0xff) + 19*x + 23*y + 29*(y&1))
            assert machine.invoke(x,y)==expected&0xffffffff


@pytest.mark.parametrize('convention',['ccc','arm_aapcscc','arm_aapcs_vfpcc'])
@pytest.mark.parametrize('arch,byte_order',[('armv7','e'),('armebv7','E')])
def test_aapcs32_inline_byval_copy_through_indirect_and_tail_calls(tmp_path,convention,arch,byte_order):
    source = f'''target triple = "{arch}-unknown-linux-gnueabihf"
target datalayout = "{byte_order}-p:32:32-i64:64-n32-S64"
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


@pytest.mark.parametrize('arch',['armv7','armebv7'])
def test_aapcs32_implicit_result_pointer_and_wide_carrier(tmp_path,arch):
    source = f'target triple = "{arch}-unknown-linux-gnueabi"\n'+DECLARATIONS+'''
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


@pytest.mark.parametrize('fixed_count',[1,4],ids=['registers','spill'])
def test_aapcs32_big_endian_raw_subword_arguments(tmp_path,fixed_count):
    fixed = ', '.join(f'i32 %named{i}' for i in range(fixed_count))
    fixed_types = ', '.join(['i32']*fixed_count)
    fixed_values = ', '.join(['i32 0']*fixed_count)
    result = '{i32, i32, i32, i8, i16, i24}'
    source = 'target triple = "armebv7-unknown-linux-gnueabi"\n'+DECLARATIONS+f'''
define {result} @read({fixed}, ...) {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %slots = load ptr, ptr %list
  %half_slot = getelementptr i32, ptr %slots, i32 1
  %odd_slot = getelementptr i32, ptr %slots, i32 2
  %word0 = load i32, ptr %slots, align 4
  %word1 = load i32, ptr %half_slot, align 4
  %word2 = load i32, ptr %odd_slot, align 4
  %small = va_arg ptr %list, i8
  %half = va_arg ptr %list, half
  %bits = bitcast half %half to i16
  %odd = va_arg ptr %list, i24
  %r0 = insertvalue {result} poison, i32 %word0, 0
  %r1 = insertvalue {result} %r0, i32 %word1, 1
  %r2 = insertvalue {result} %r1, i32 %word2, 2
  %r3 = insertvalue {result} %r2, i8 %small, 3
  %r4 = insertvalue {result} %r3, i16 %bits, 4
  %r5 = insertvalue {result} %r4, i24 %odd, 5
  ret {result} %r5
}}
define {result} @f(i8 %small, i16 %bits, i24 %odd) {{
  %half = bitcast i16 %bits to half
  %r = call {result} ({fixed_types}, ...) @read({fixed_values}, i8 signext %small, half %half, i24 zeroext %odd)
  ret {result} %r
}}'''
    with font(tmp_path,bitcode(source),function='f') as machine:
        assert machine.invoke(0x83,0x7c01,0x123456)==(0xffffff83,0x7c01,0x123456,0x83,0x7c01,0x123456)


@pytest.mark.parametrize('arch',['armv7','armebv7'])
@pytest.mark.parametrize('width,extent',[(40,8),(65,12),(97,16)])
def test_aapcs32_raw_multiword_integer_slots(tmp_path,arch,width,extent):
    expected = (1<<(width-1))|0xaabbccdd
    carrier = f'i{extent*8}'
    source = f'target triple = "{arch}-unknown-linux-gnueabi"\n'+DECLARATIONS+f'''
define {{i1, i32, i32}} @read(i32 %fixed, ...) {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %initial = load ptr, ptr %list
  ; The fixed argument uses r0 and the aligned integer carrier starts at r2.
  %slots = getelementptr i8, ptr %initial, i32 4
  %physical = load {carrier}, ptr %slots, align 8
  %expected_bytes = icmp eq {carrier} %physical, {expected}
  %after = getelementptr i8, ptr %slots, i32 {extent}
  %marker = load i32, ptr %after, align 4
  %wide = va_arg ptr %list, i{width}
  %expected_raw = icmp eq i{width} %wide, {expected}
  %correct = and i1 %expected_bytes, %expected_raw
  %following = va_arg ptr %list, i32
  %r0 = insertvalue {{i1, i32, i32}} poison, i1 %correct, 0
  %r1 = insertvalue {{i1, i32, i32}} %r0, i32 %marker, 1
  %r2 = insertvalue {{i1, i32, i32}} %r1, i32 %following, 2
  ret {{i1, i32, i32}} %r2
}}
define {{i1, i32, i32}} @f(i32 %marker) {{
  %r = call {{i1, i32, i32}} (i32, ...) @read(i32 0, i{width} zeroext {expected}, i32 %marker)
  ret {{i1, i32, i32}} %r
}}'''
    with font(tmp_path,bitcode(source),function='f') as machine:
        assert machine.invoke(0x12345678)==(1,0x12345678,0x12345678)
