# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Execute Clang's Linux AArch64 variadic argument accesses in HarfBuzz."""

import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_llvm import Limits, font
from test_variadic_calls import LIST_INTRINSICS


PROGRAM = r'''
#define noinline __attribute__((noinline))
typedef struct { float first, second, third; } HFA;
typedef struct { float first, second; } FloatPair;
typedef int Vector __attribute__((vector_size(8)));
typedef struct { Vector first, second; } HVA;
typedef struct { long first, second; } Pair;
typedef struct { long words[3]; } Large;

noinline static long registers(long fixed, double named, ...) {
    __builtin_va_list list, copy;
    __builtin_va_start(list, named);
    __builtin_va_copy(copy, list);
    long a = __builtin_va_arg(list, long);
    double b = __builtin_va_arg(list, double);
    long *p = __builtin_va_arg(list, long *);
    long repeated = __builtin_va_arg(copy, long);
    __builtin_va_end(copy);
    __builtin_va_end(list);
    return fixed + a + repeated + *p + (long)(named + b);
}

long compute_registers(long x, long y) {
    return registers(x, 2.25, y, 3.75, &x);
}

noinline static long aggregates(HFA named, long fixed, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, fixed);
    HFA floats = __builtin_va_arg(list, HFA);
    HVA vectors = __builtin_va_arg(list, HVA);
    Pair pair = __builtin_va_arg(list, Pair);
    Large large = __builtin_va_arg(list, Large);
    __builtin_va_end(list);
    return fixed + (long)named.second + (long)floats.second + vectors.second[1] + pair.first + large.words[2];
}

long compute_aggregates(long x, long y) {
    return aggregates((HFA){8.f, 10.f, 11.f}, 4, (HFA){1.25f, 3.75f, 5.5f}, (HVA){{2, 7}, {3, 11}},
                      (Pair){x, y}, (Large){{3, 9, y}});
}

noinline static long spills(long named, long b, long c, long d, long e, long f, long g,
                            double p, double q, double r, double s, double t, double u, double v, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, v);
    FloatPair hfa = __builtin_va_arg(list, FloatPair);
    unsigned __int128 wide = __builtin_va_arg(list, unsigned __int128);
    long tail = __builtin_va_arg(list, long);
    double number = __builtin_va_arg(list, double);
    __builtin_va_end(list);
    return named + (long)hfa.second + (unsigned int)(wide >> 64)
         + (unsigned int)wide + tail + (long)(p + number);
}

long compute_spills(long x, long y) {
    unsigned __int128 wide = ((unsigned __int128)(unsigned int)x << 64) | (unsigned int)y;
    return spills(3, 2, 3, 4, 5, 6, 7, 1.5, 1., 2., 3., 4., 5., 6.,
                  (FloatPair){2.25f, 4.5f}, wide, x, 2.5);
}

noinline static Large make_result(long fixed, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, fixed);
    long first = __builtin_va_arg(list, long);
    long second = __builtin_va_arg(list, long);
    __builtin_va_end(list);
    return (Large){{fixed, first, second}};
}

long compute_sret(long x, long y) {
    Large result = make_result(5, x, y);
    return result.words[0] + result.words[1] * 3 + result.words[2];
}
'''

NARROW_PROGRAM = r'''
#define noinline __attribute__((noinline))
typedef struct { unsigned value; } Word;
typedef struct { unsigned char first, second, third; } Bytes;
typedef struct { float value; } Single;
typedef unsigned _BitInt(24) U24;
typedef unsigned _BitInt(65) U65;

noinline static unsigned long read(__builtin_va_list *list) {
    unsigned scalar = __builtin_va_arg(*list, unsigned);
    Word word = __builtin_va_arg(*list, Word);
    Bytes bytes = __builtin_va_arg(*list, Bytes);
    Single single = __builtin_va_arg(*list, Single);
    _Float16 narrow = __builtin_va_arg(*list, _Float16);
    U24 odd = __builtin_va_arg(*list, U24);
    U65 wide = __builtin_va_arg(*list, U65);
    return scalar + 3ul * word.value + 5ul * bytes.first + 7ul * bytes.second + 11ul * bytes.third
        + 13ul * (unsigned)single.value + 17ul * odd + 19ul * (unsigned long)wide + 23ul * (wide >> 64)
        + 29ul * __builtin_bit_cast(unsigned short, narrow);
}

noinline static unsigned long registers(unsigned fixed, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, fixed);
    unsigned long result = read(&list);
    __builtin_va_end(list);
    return result;
}

noinline static unsigned long spills(unsigned a, unsigned b, unsigned c, unsigned d,
                                     unsigned e, unsigned f, unsigned g, unsigned h,
                                     double i, double j, double k, double l,
                                     double m, double n, double o, double p, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, p);
    unsigned long result = read(&list);
    __builtin_va_end(list);
    return result;
}

#define ARGUMENTS (unsigned)x, (Word){(unsigned)y}, (Bytes){2, (unsigned char)x, 11}, \
    (Single){9.5f}, __builtin_bit_cast(_Float16, (unsigned short)x), (U24)y, ((U65)(x & 1) << 64) | y

unsigned long compute_registers(unsigned long x, unsigned long y) {
    return registers(0, ARGUMENTS);
}

unsigned long compute_spills(unsigned long x, unsigned long y) {
    return spills(0, 0, 0, 0, 0, 0, 0, 0, 0., 0., 0., 0., 0., 0., 0., 0., ARGUMENTS);
}
'''


@pytest.mark.parametrize('level,binary,pointer_model', [(0, False, 'opaque'), (1, True, 'virtual')])
@pytest.mark.parametrize('arch', ['aarch64', 'aarch64_be'])
@pytest.mark.parametrize('family,reference', [
    ('registers', lambda x,y: 2*x+2*y+6),
    ('aggregates', lambda x,y: x+y+28),
    ('spills', lambda x,y: x+(x&0xffffffff)+(y&0xffffffff)+11),
    ('sret', lambda x,y: 5+3*x+y),
])
def test_clang_aapcs64_va_list(level, binary, pointer_model, arch, family, reference, tmp_path):
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    source = subprocess.run(
        [compiler, '-target', f'{arch}-unknown-linux-gnu', f'-O{level}', '-x', 'c', '-', '-S', '-emit-llvm', '-o', '-'],
        input=PROGRAM, text=True, capture_output=True, check=True,
    ).stdout
    # Newer Clang annotates caller-owned temporary copies with this lifetime
    # attribute, which the pinned LLVM 20 reader does not recognize.
    source = source.replace('ptr dead_on_return ', 'ptr ')
    assert '%struct.__va_list = type { ptr, ptr, ptr, i32, i32 }' in source
    assert '[3 x float] alignstack(8)' in source
    if family=='spills': pointer_model = 'virtual'  # Clang's wide-stack alignment uses ptrmask.
    with font(tmp_path, bitcode(source) if binary else source, function=f'compute_{family}',
              pointer_model=pointer_model, limits=Limits(max_steps=48,max_memory_bytes=1024),
              optimize=True) as machine:
        assert machine.manifest['optimization_skipped']['reason'] == 'variadic-calls'
        mask = (1<<64)-1
        for x,y in ((0, 0), (11, 23), (-17, 9), (37, -3)):
            assert machine.invoke(x&mask,y&mask) == reference(x,y)&mask


@pytest.mark.parametrize('level', [0, 1])
@pytest.mark.parametrize('family', ['registers', 'spills'])
def test_clang_big_endian_aapcs64_narrow_carriers(tmp_path, level, family):
    clang = shutil.which('clang')
    if not clang: pytest.skip('Clang unavailable')
    source = subprocess.run(
        [clang, '-target', 'aarch64_be-unknown-linux-gnu', '-march=armv8.2-a+fp16', f'-O{level}', '-x', 'c', '-',
         '-S', '-emit-llvm', '-o', '-'], input=NARROW_PROGRAM, text=True, capture_output=True, check=True,
    ).stdout
    with font(tmp_path, bitcode(source) if level else source, function=f'compute_{family}',
              pointer_model='virtual', limits=Limits(max_steps=48,max_memory_bytes=1024)) as machine:
        for x,y in ((0, 0), (0x12345678, 0xfedcba9876543210), (0xffffffff, 0xffffffff)):
            expected = ((x&0xffffffff) + 3*(y&0xffffffff) + 7*(x&0xff) + 248
                        + 17*(y&0xffffff) + 19*y + 23*(x&1) + 29*(x&0xffff))
            assert machine.invoke(x,y) == expected&((1<<64)-1)


@pytest.mark.parametrize('arch', ['aarch64', 'aarch64_be'])
def test_aapcs64_va_arg_rounds_gp_cursor_and_preserves_vr_lanes(tmp_path, arch):
    source = f'target triple = "{arch}-unknown-linux-gnu"\n' + LIST_INTRINSICS + '''
define { i64, i64, i32, i32, i64 } @read(i64 %fixed, ...) {
  %list = alloca { ptr, ptr, ptr, i32, i32 }
  call void @llvm.va_start.p0(ptr %list)
  %wide = va_arg ptr %list, i128
  %vector = va_arg ptr %list, [2 x float]
  %tail = va_arg ptr %list, i64
  call void @llvm.va_end.p0(ptr %list)
  %lo = trunc i128 %wide to i64
  %upper = lshr i128 %wide, 64
  %hi = trunc i128 %upper to i64
  %first = extractvalue [2 x float] %vector, 0
  %second = extractvalue [2 x float] %vector, 1
  %a = bitcast float %first to i32
  %b = bitcast float %second to i32
  %r0 = insertvalue { i64, i64, i32, i32, i64 } poison, i64 %lo, 0
  %r1 = insertvalue { i64, i64, i32, i32, i64 } %r0, i64 %hi, 1
  %r2 = insertvalue { i64, i64, i32, i32, i64 } %r1, i32 %a, 2
  %r3 = insertvalue { i64, i64, i32, i32, i64 } %r2, i32 %b, 3
  %r4 = insertvalue { i64, i64, i32, i32, i64 } %r3, i64 %tail, 4
  ret { i64, i64, i32, i32, i64 } %r4
}
define { i64, i64, i32, i32, i64 } @compute(i64 %lo, i64 %hi, i64 %tail) {
  %low = zext i64 %lo to i128
  %high = zext i64 %hi to i128
  %shifted = shl i128 %high, 64
  %wide = or i128 %shifted, %low
  %r = call { i64, i64, i32, i32, i64 } (i64, ...) @read(
    i64 0, i128 %wide, [2 x float] alignstack(8) [float 1.5, float -0.0], i64 %tail)
  ret { i64, i64, i32, i32, i64 } %r
}'''
    with font(tmp_path, bitcode(source), function='compute', limits=Limits(max_memory_bytes=256)) as machine:
        assert machine.invoke(11, 1 << 63, 29) == (11, 1 << 63, 0x3fc00000, 0x80000000, 29)


@pytest.mark.parametrize('spill', [False, True])
@pytest.mark.parametrize('arch', ['aarch64', 'aarch64_be'])
def test_aapcs64_va_arg_narrow_integer_slot_bytes(tmp_path, arch, spill):
    fixed_count = 8 if spill else 1
    fixed = [f'i64 %fixed{i}' for i in range(fixed_count)]
    fillers = ['i64 0']*fixed_count
    record = '{ ptr, ptr, ptr, i32, i32 }'
    result = '{ i64, i64, i8, i24, i65 }'
    cursor = '%start = load ptr, ptr %list, align 8' if spill else f'''
        %gr_top_field = getelementptr {record}, ptr %list, i32 0, i32 1
        %gr_offs_field = getelementptr {record}, ptr %list, i32 0, i32 3
        %gr_top = load ptr, ptr %gr_top_field, align 8
        %gr_offs = load i32, ptr %gr_offs_field, align 4
        %start = getelementptr i8, ptr %gr_top, i32 %gr_offs
    '''
    source = f'target triple = "{arch}-unknown-linux-gnu"\n' + LIST_INTRINSICS + f'''
    define {result} @read({', '.join(fixed)}, ...) {{
      %list = alloca {record}, align 8
      call void @llvm.va_start.p0(ptr %list)
      {cursor}
      %next = getelementptr i8, ptr %start, i64 8
      %slot0 = load i64, ptr %start, align 8
      %slot1 = load i64, ptr %next, align 8
      %small = va_arg ptr %list, i8
      %odd = va_arg ptr %list, i24
      %wide = va_arg ptr %list, i65
      call void @llvm.va_end.p0(ptr %list)
      %r0 = insertvalue {result} poison, i64 %slot0, 0
      %r1 = insertvalue {result} %r0, i64 %slot1, 1
      %r2 = insertvalue {result} %r1, i8 %small, 2
      %r3 = insertvalue {result} %r2, i24 %odd, 3
      %r4 = insertvalue {result} %r3, i65 %wide, 4
      ret {result} %r4
    }}
    define {result} @compute(i8 %x, i24 %y, i65 %z) {{
      %r = call {result} ({', '.join(['i64']*fixed_count)}, ...) @read(
          {', '.join(fillers)}, i8 signext %x, i24 zeroext %y, i65 %z)
      ret {result} %r
    }}'''
    with font(tmp_path, bitcode(source), function='compute', limits=Limits(max_memory_bytes=128)) as machine:
        assert machine.invoke(0x80, 0x123456, 29, 1) == (0xffffff80, 0x123456, 0x80, 0x123456, 29, 1)
