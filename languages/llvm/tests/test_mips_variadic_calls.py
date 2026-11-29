# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""MIPS O32, N32, and N64 variadic argument layouts in both byte orders."""

import pytest

from test_bits_hints import bitcode
from test_llvm import Limits, WasmTrap, font
from test_stack32_variadic_calls import DECLARATIONS, FRONTEND, frontend_ir


O32 = ('mipsel-unknown-linux-gnu', 'mips-unknown-linux-gnu')
N32 = ('mips64el-unknown-linux-gnuabin32', 'mips64-unknown-linux-gnuabin32')
N64 = ('mips64el-unknown-linux-gnuabi64', 'mips64-unknown-linux-gnuabi64')
TARGETS = O32+N32+N64
BIG_ENDIAN_TARGETS = (O32[1],N32[1],N64[1])


SMALL_AGGREGATES = '''typedef __builtin_va_list Va;
typedef struct { unsigned char first, second, third; } Bytes;
typedef struct { unsigned value; } Word;
typedef struct { unsigned value; unsigned char tag; } Tagged;
#define noinline __attribute__((noinline))

noinline static unsigned read(Va *ap) {
    Bytes bytes = __builtin_va_arg(*ap, Bytes);
    Word word = __builtin_va_arg(*ap, Word);
    Tagged tagged = __builtin_va_arg(*ap, Tagged);
    unsigned scalar = __builtin_va_arg(*ap, unsigned);
    return bytes.first + 3u * bytes.second + 5u * bytes.third
        + 7u * word.value + 11u * tagged.value + 13u * tagged.tag + scalar;
}

noinline static unsigned registers(unsigned fixed, ...) {
    Va ap;
    __builtin_va_start(ap, fixed);
    unsigned result = read(&ap);
    __builtin_va_end(ap);
    return result;
}

#ifdef __mips64
#define EXTRA_PARAMETERS unsigned a4, unsigned a5, unsigned a6, unsigned a7,
#define EXTRA_ARGUMENTS 0, 0, 0, 0,
#else
#define EXTRA_PARAMETERS
#define EXTRA_ARGUMENTS
#endif
noinline static unsigned spills(unsigned a0, unsigned a1, unsigned a2, EXTRA_PARAMETERS unsigned last, ...) {
    Va ap;
    __builtin_va_start(ap, last);
    unsigned result = read(&ap);
    __builtin_va_end(ap);
    return result;
}

#define VALUES (Bytes){2, (unsigned char)x, 7}, (Word){y}, (Tagged){x, (unsigned char)y}, y
unsigned in_registers(unsigned x, unsigned y) { return registers(0, VALUES); }
unsigned on_stack(unsigned x, unsigned y) { return spills(0, 0, 0, EXTRA_ARGUMENTS 0, VALUES); }
'''


@pytest.mark.parametrize('target,pointer_width',zip(TARGETS,(32,32,32,32,64,64)))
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


@pytest.mark.parametrize('target',BIG_ENDIAN_TARGETS)
@pytest.mark.parametrize('entry',['in_registers','on_stack'])
def test_clang_big_endian_mips_small_aggregates(tmp_path,target,entry):
    source = frontend_ir(tmp_path,SMALL_AGGREGATES,target,'1')
    with font(tmp_path,bitcode(source),function=entry,pointer_model='virtual',
              limits=Limits(max_memory_bytes=192)) as machine:
        for x,y in ((0,0),(0x12345678,0x76543210),(0xffffffff,0xfedcba99)):
            expected = 2 + 3*(x&0xff) + 5*7 + 7*y + 11*x + 13*(y&0xff) + y
            assert machine.invoke(x,y)==expected&0xffffffff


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
        phase = 4 if target in O32 else 8
        for value in (0,7,0xffffffff):
            assert machine.invoke(value)==(((value+49)&0xffffffff) ^ (phase<<24))


@pytest.mark.parametrize('target',TARGETS)
@pytest.mark.parametrize('width',[65,128])
def test_mips_raw_wide_and_promoted_integer_slots(tmp_path,target,width):
    word,skip = (32,4) if target in O32 else (64,0)
    high = 1 if width-word<3 else 7
    if target in BIG_ENDIAN_TARGETS:
        extent = ((width+word-1)//word)*(word//8)
        skip += extent-word//8
    source = f'target triple = "{target}"\n'+DECLARATIONS+f'''define i{word} @read(i32 %fixed, ...) {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %cursor = load ptr, ptr %list
  %wide_slot = getelementptr i8, ptr %cursor, i32 {skip}
  %low = load i{word}, ptr %wide_slot
  %wide = va_arg ptr %list, i{width}
  %high = lshr i{width} %wide, {word}
  %piece = trunc i{width} %high to i{word}
  %negative = va_arg ptr %list, i{word}
  %unsigned = va_arg ptr %list, i{word}
  call void @llvm.va_end.p0(ptr %list)
  %parts = add i{word} %low, %piece
  %sum = add i{word} %negative, %unsigned
  %result = add i{word} %parts, %sum
  ret i{word} %result
}}
define i{word} @f(i{word} %x) {{
  %lo = zext i{word} %x to i{width}
  %wide = or i{width} %lo, {high<<word}
  %r = call i{word} (i32, ...) @read(i32 0, i{width} %wide, i8 signext -3, i8 zeroext -3)
  ret i{word} %r
}}'''
    with font(tmp_path,source,function='f',limits=Limits(max_memory_bytes=96)) as machine:
        assert machine.invoke(10)==10+high-3+253


@pytest.mark.parametrize('target',BIG_ENDIAN_TARGETS)
def test_big_endian_mips_inreg_uses_upper_bits(tmp_path,target):
    word = 'i32' if target in O32 else 'i64'
    result = f'{{{word}, i13}}'
    source = f'target triple = "{target}"\n'+DECLARATIONS+f'''
define {result} @read(i32 %fixed, ...) {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %upper = va_arg ptr %list, {word}
  %lower = va_arg ptr %list, i13
  %r = insertvalue {result} poison, {word} %upper, 0
  %out = insertvalue {result} %r, i13 %lower, 1
  ret {result} %out
}}
define {result} @f(i13 %bits) {{
  %r = call {result} (i32, ...) @read(i32 0, i13 inreg %bits, i13 zeroext %bits)
  ret {result} %r
}}'''
    with font(tmp_path,bitcode(source),function='f') as machine:
        assert machine.invoke(0x1234)==(0x1234<<(int(word[1:])-13),0x1234)


@pytest.mark.parametrize('target',[N32[1],N64[1]])
def test_big_endian_mips_float_slots_at_register_boundary(tmp_path,target):
    fixed_types = ', '.join(['i32']*7)
    fixed = ', '.join(f'i32 %named{i}' for i in range(7))
    fixed_values = ', '.join(['i32 0']*7)
    result = '{ i64, i64 }'
    source = f'target triple = "{target}"\n'+DECLARATIONS+f'''
define {result} @read({fixed}, ...) {{
  %list = alloca ptr
  %copy = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %saved = va_arg ptr %list, float
  %bits = bitcast float %saved to i32
  call void @llvm.va_copy.p0(ptr %copy, ptr %list)
  %spilled = va_arg ptr %copy, float
  %other = bitcast float %spilled to i32
  %slot = va_arg ptr %list, i64
  %high = zext i32 %bits to i64
  %shift = shl i64 %high, 32
  %low = zext i32 %other to i64
  %both = or i64 %shift, %low
  %r = insertvalue {result} poison, i64 %both, 0
  %out = insertvalue {result} %r, i64 %slot, 1
  ret {result} %out
}}
define {result} @f(i32 %first, i32 %second) {{
  %a = bitcast i32 %first to float
  %b = bitcast i32 %second to float
  %r = call {result} ({fixed_types}, ...) @read({fixed_values}, float %a, float %b)
  ret {result} %r
}}'''
    with font(tmp_path,bitcode(source),function='f') as machine:
        assert machine.invoke(0x3fa00000,0xc0000000)==(0x3fa00000c0000000,0xc000000000000000)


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
}'''.replace('PTRINT','i64' if target in N64 else 'i32')
    with font(tmp_path,bitcode(source),function='f',pointer_model='virtual',
              limits=Limits(max_memory_bytes=112)) as machine:
        assert machine.invoke(17)==50


@pytest.mark.parametrize('target',N32)
def test_mips_n32_pointer_bits_are_extended_in_the_eight_byte_slot(tmp_path,target):
    source = f'target triple = "{target}"\n'+DECLARATIONS+'''define i64 @read(i32 %named, ...) {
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


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_big_endian_mips_n32_pointer_occupies_low_word(tmp_path,pointer_model):
    source = f'target triple = "{N32[1]}"\n'+DECLARATIONS+'''define i32 @read(i32 %named, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %slot = load ptr, ptr %list, align 4
  %low_word = getelementptr i8, ptr %slot, i32 4
  %explicit = load ptr, ptr %low_word, align 4
  %raw = va_arg ptr %list, ptr
  %a = load i32, ptr %explicit, align 4
  %b = load i32, ptr %raw, align 4
  %sum = add i32 %a, %b
  ret i32 %sum
}
define i32 @f(i32 %input) {
  %local = alloca i32, align 4
  store i32 %input, ptr %local, align 4
  %result = call i32 (i32, ...) @read(i32 0, ptr %local)
  ret i32 %result
}'''
    with font(tmp_path,source,function='f',pointer_model=pointer_model) as machine:
        assert machine.invoke(23)==46


@pytest.mark.parametrize('targets,element,members,phase',[
    (O32,32,4,4), (O32,32,5,0),
    (N32,32,3,8), (N32,64,3,0),
    (N64,64,2,8), (N64,64,3,0),
])
@pytest.mark.parametrize('byte_order',[0,1],ids=['little','big'])
def test_mips_implicit_return_pointer_changes_cursor_phase(tmp_path,targets,element,members,phase,byte_order):
    target = targets[byte_order]
    pointer_width = 64 if target in N64 else 32
    mask = 7 if target in O32 else 15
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
