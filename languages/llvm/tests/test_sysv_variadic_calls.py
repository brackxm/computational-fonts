# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Execute Clang's x86-64 System V varargs lowering in HarfBuzz."""

import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_llvm import Limits, font
from test_variadic_calls import LIST_INTRINSICS
from test_vectors import native_vector


LINUX = 'x86_64-unknown-linux-gnu'
MACOS = 'x86_64-apple-macosx10.15'
FREEBSD = 'x86_64-unknown-freebsd14.0'
PROGRAM = r'''
#define noinline __attribute__((noinline))
typedef struct { long integer; double number; } Pair;
typedef struct { long words[4]; } Large;
typedef long Vector __attribute__((vector_size(16)));
typedef long Single __attribute__((vector_size(8)));

noinline static long registers(long fixed_integer, double fixed_number, ...) {
    __builtin_va_list list, copy;
    __builtin_va_start(list, fixed_number);
    __builtin_va_copy(copy, list);
    long integer = __builtin_va_arg(list, long);
    double number = __builtin_va_arg(list, double);
    long *pointer = __builtin_va_arg(list, long *);
    long first_copy = __builtin_va_arg(copy, long);
    __builtin_va_end(copy);
    __builtin_va_end(list);
    return fixed_integer + integer + *pointer + first_copy + (long)(fixed_number + number);
}

long compute_registers(long x, long y) {
    return registers(x, 2.25, y, 3.75, &x);
}

noinline static long spills(long first, long b, long c, long d, long e, long f,
                            double g, double h, double i, double j, double k,
                            double l, double m, double n, long fixed_stack, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, fixed_stack);
    __int128 wide = __builtin_va_arg(list, __int128);
    double number = __builtin_va_arg(list, double);
    long *pointer = __builtin_va_arg(list, long *);
    __builtin_va_end(list);
    return first + fixed_stack + (long)(wide >> 64) + (long)wide + (long)number + *pointer;
}

long compute_spills(long x, long y) {
    unsigned __int128 wide = ((unsigned __int128)(unsigned long)x << 64) | (unsigned long)y;
    return spills(17, 2, 3, 4, 5, 6, 0., 1., 2., 3., 4., 5., 6., 7., 23, (__int128)wide, 5.5, &x);
}

noinline static long aggregates(long fixed, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, fixed);
    Pair pair = __builtin_va_arg(list, Pair);
    Large large = __builtin_va_arg(list, Large);
    long tail = __builtin_va_arg(list, long);
    __builtin_va_end(list);
    return fixed + pair.integer + (long)pair.number + large.words[3] + tail;
}

long compute_aggregates(long x, long y) {
    return aggregates(5, (Pair){x, 3.75}, (Large){{7, 8, 9, y}}, x);
}

noinline static long vectors(long fixed, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, fixed);
    Vector vector = __builtin_va_arg(list, Vector);
    long tail = __builtin_va_arg(list, long);
    __builtin_va_end(list);
    return fixed + vector[0] + vector[1] + tail;
}

long compute_vectors(long x, long y) {
    return vectors(5, (Vector){x, y}, x);
}

noinline static long single(Single fixed, double named, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, named);
    Single value = __builtin_va_arg(list, Single);
    double real = __builtin_va_arg(list, double);
    long tail = __builtin_va_arg(list, long);
    __builtin_va_end(list);
    return fixed[0] + value[0] + 2*tail + (long)(named+real);
}

long compute_single(long x, long y) {
    return single((Single){x}, 2.25, (Single){y}, 3.75, x);
}
'''


WIDE_PROGRAM = r'''
typedef long V4 __attribute__((vector_size(32)));
typedef long V8 __attribute__((vector_size(64)));

__attribute__((noinline)) static long wide(V4 named256, V8 named512,
                                           long a, long b, long c, long d, long e, long f,
                                           long named_stack, double named_real, ...) {
    __builtin_va_list list, copy;
    __builtin_va_start(list, named_real);
    V4 first = __builtin_va_arg(list, V4);
    long integer = __builtin_va_arg(list, long);
    __builtin_va_copy(copy, list);
    V8 second = __builtin_va_arg(list, V8);
    double real = __builtin_va_arg(list, double);
    long *pointer = __builtin_va_arg(list, long *);
    V8 second_copy = __builtin_va_arg(copy, V8);
    double real_copy = __builtin_va_arg(copy, double);
    __builtin_va_end(copy);
    __builtin_va_end(list);
    return named256[3]+named512[7]+a+b+c+d+e+f+named_stack+first[0]+first[3]
           +integer+second[0]+second[7]+(long)(named_real+real+real_copy)+*pointer+second_copy[3];
}

long compute_wide(long x, long y) {
    return wide((V4){1,2,3,x}, (V8){1,2,3,4,5,6,7,y}, 1,2,3,4,5,6,7, 1.25,
                (V4){1,2,7,3}, 11L, (V8){5,6,7,9,10,11,12,y}, 3.75, &x);
}
'''


def clang_ir(program, triple, level, *options):
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    return subprocess.run(
        [compiler, '-target', triple, f'-O{level}', *options, '-S', '-emit-llvm', '-x', 'c', '-', '-o', '-'],
        input=program, text=True, capture_output=True, check=True,
    ).stdout


@pytest.mark.parametrize('level,binary,pointer_model', [(0, False, 'opaque'), (1, True, 'virtual')])
@pytest.mark.parametrize('family', ['registers', 'spills', 'aggregates', 'vectors', 'single'])
def test_clang_sysv_va_list_matches_native(level, binary, pointer_model, family, tmp_path):
    host = llvm.get_default_triple().split('-')
    if host[0]!='x86_64' or 'linux' not in host:
        pytest.skip('Native Linux x86-64 ABI reference unavailable')
    source = clang_ir(PROGRAM,LINUX,level)
    assert 'llvm.va_start.p0' in source
    assert 'byval(%struct.Large)' in source
    entry = f'compute_{family}'
    limits = Limits(max_steps=32, max_memory_bytes=512)
    # Clang uses ptrmask to align wide arguments on the overflow path.
    if family in ('spills', 'vectors'):
        pointer_model = 'virtual'
    with native_vector(tmp_path, source, function=entry) as native, font(
        tmp_path, bitcode(source) if binary else source, function=entry,
        pointer_model=pointer_model, limits=limits, optimize=True,
    ) as machine:
        assert machine.manifest['optimization_skipped']['reason'] == 'variadic-calls'
        for args in ((0, 0), (15, 19), (0xfffffffffffffff1, 4), (4, 0xfffffffffffffff1)):
            assert machine.invoke(*args) == native(*args), (family, args)


@pytest.mark.parametrize('triple', [MACOS, FREEBSD])
@pytest.mark.parametrize('level,binary', [(0, False), (1, True)])
@pytest.mark.parametrize('family,expected', [
    ('registers', lambda x,y: 6+2*x+2*y),
    ('spills', lambda x,y: 45+2*x+y),
    ('aggregates', lambda x,y: 8+2*x+y),
    ('vectors', lambda x,y: 5+2*x+y),
    ('single', lambda x,y: 6+3*x+y),
])
def test_clang_sysv_va_list_on_macos_and_freebsd(triple, level, binary, family, expected, tmp_path):
    source = clang_ir(PROGRAM,triple,level)
    assert '%struct.__va_list_tag = type { i32, i32, ptr, ptr }' in source
    with font(tmp_path, bitcode(source) if binary else source, function=f'compute_{family}',
              pointer_model='virtual', limits=Limits(max_steps=32,max_memory_bytes=512)) as machine:
        mask = (1<<64)-1
        for x,y in ((0,0), (15,19), (-15,4), (4,-15)):
            assert machine.invoke(x&mask,y&mask) == expected(x,y)&mask


@pytest.mark.parametrize('triple', [LINUX, MACOS, FREEBSD])
@pytest.mark.parametrize('level,flag', [(0, '-mno-avx'), (1, '-mavx'), (0, '-mavx512f'), (1, '-mavx512f')])
def test_clang_sysv_va_list_aligns_wide_vectors(triple, level, flag, tmp_path):
    source = clang_ir(WIDE_PROGRAM,triple,level,flag,'-Wno-psabi')
    if flag=='-mno-avx':
        align256,align512 = (16,16) if triple==MACOS else (32,64)
        assert f'byval(<4 x i64>) align {align256}' in source
        assert f'byval(<8 x i64>) align {align512}' in source
    elif flag=='-mavx':
        assert 'byval(<4 x i64>)' not in source and 'byval(<8 x i64>)' in source
    else:
        assert 'byval(<4 x i64>)' not in source and 'byval(<8 x i64>)' not in source
    with font(tmp_path, bitcode(source), function='compute_wide', pointer_model='virtual',
              limits=Limits(max_steps=48,max_memory_bytes=2048)) as machine:
        mask = (1<<64)-1
        for x,y in ((0,0), (15,19), (-15,4), (4,-15)):
            assert machine.invoke(x&mask,y&mask) == (65+2*x+2*y)&mask


def test_sysv_va_arg_respects_wide_integer_register_rollback(tmp_path):
    source = 'target triple = "x86_64-unknown-linux-gnu"\n' + LIST_INTRINSICS + '''
define { i64, i64, i64 } @read(i64 %a, i64 %b, i64 %c, i64 %d, i64 %e, ...) {
  %list = alloca { i32, i32, ptr, ptr }, align 8
  call void @llvm.va_start.p0(ptr %list)
  %wide = va_arg ptr %list, i128
  %tail = va_arg ptr %list, i64
  call void @llvm.va_end.p0(ptr %list)
  %lo = trunc i128 %wide to i64
  %upper = lshr i128 %wide, 64
  %hi = trunc i128 %upper to i64
  %r0 = insertvalue { i64, i64, i64 } poison, i64 %lo, 0
  %r1 = insertvalue { i64, i64, i64 } %r0, i64 %hi, 1
  %r2 = insertvalue { i64, i64, i64 } %r1, i64 %tail, 2
  ret { i64, i64, i64 } %r2
}
define { i64, i64, i64 } @compute(i64 %lo, i64 %hi, i64 %tail) {
  %low = zext i64 %lo to i128
  %high = zext i64 %hi to i128
  %shifted = shl i128 %high, 64
  %wide = or i128 %shifted, %low
  %r = call { i64, i64, i64 } (i64, i64, i64, i64, i64, ...) @read(
    i64 0, i64 0, i64 0, i64 0, i64 0, i128 %wide, i64 %tail)
  ret { i64, i64, i64 } %r
}'''
    with font(tmp_path, bitcode(source), function='compute', limits=Limits(max_memory_bytes=128)) as machine:
        assert machine.invoke(11, 1 << 63, 29) == (11, 1 << 63, 29)


def test_sysv_raw_va_arg_uses_only_overflow_for_wide_vectors(tmp_path):
    source = f'target triple = "{LINUX}"\n' + LIST_INTRINSICS + '''
%list = type { i32, i32, ptr, ptr }
define { i64, i64 } @take(i64 %fixed, ...) #0 {
  %ap = alloca %list, align 8
  call void @llvm.va_start.p0(ptr %ap)
  %a = va_arg ptr %ap, <4 x i64>
  %integer = va_arg ptr %ap, i64
  %b = va_arg ptr %ap, <8 x i64>
  %number = va_arg ptr %ap, double
  %gp_ptr = getelementptr %list, ptr %ap, i32 0, i32 0
  %fp_ptr = getelementptr %list, ptr %ap, i32 0, i32 1
  %gp = load i32, ptr %gp_ptr
  %fp = load i32, ptr %fp_ptr
  call void @llvm.va_end.p0(ptr %ap)
  %left = extractelement <4 x i64> %a, i32 3
  %right = extractelement <8 x i64> %b, i32 7
  %sum = add i64 %left, %right
  %bits = bitcast double %number to i64
  %values = add i64 %sum, %integer
  %gp64 = zext i32 %gp to i64
  %fp64 = zext i32 %fp to i64
  %gp_shifted = shl i64 %gp64, 32
  %fp_shifted = shl i64 %fp64, 48
  %offsets = or i64 %gp_shifted, %fp_shifted
  %packed = or i64 %values, %offsets
  %r0 = insertvalue { i64, i64 } poison, i64 %packed, 0
  %r1 = insertvalue { i64, i64 } %r0, i64 %bits, 1
  ret { i64, i64 } %r1
}
define { i64, i64 } @compute(i64 %left, i64 %right, i64 %integer) #0 {
  %a = insertelement <4 x i64> zeroinitializer, i64 %left, i32 3
  %b = insertelement <8 x i64> zeroinitializer, i64 %right, i32 7
  %r = call { i64, i64 } (i64, ...) @take(
    i64 0, <4 x i64> %a, i64 %integer, <8 x i64> %b, double -0.0)
  ret { i64, i64 } %r
}
attributes #0 = { "target-features"="+avx,+avx512f" }
'''
    with font(tmp_path, source, function='compute', limits=Limits(max_memory_bytes=256)) as machine:
        assert machine.invoke(91, 33, 47) == (171|(16<<32)|(64<<48), 1<<63)
