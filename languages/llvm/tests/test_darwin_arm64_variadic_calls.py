# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Execute Clang's Apple arm64 variadic argument lists in HarfBuzz."""

import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_llvm import Limits, font
from test_variadic_calls import LIST_INTRINSICS


TRIPLE = 'arm64-apple-macosx11.0'
PROGRAM = r'''
#define noinline __attribute__((noinline))
typedef long Vector __attribute__((vector_size(16)));
typedef struct { float a,b,c; } HFA;
typedef struct { Vector a,b; } HVA;
typedef struct { long a,b; } Pair;
typedef struct { long words[3]; } Large;

noinline static long scalars(long fixed, double named, ...) {
    __builtin_va_list list, copy;
    __builtin_va_start(list, named);
    int small = __builtin_va_arg(list, int);
    __builtin_va_copy(copy, list);
    _Float16 half = __builtin_va_arg(list, _Float16);
    double real = __builtin_va_arg(list, double);
    long *p = __builtin_va_arg(list, long *);
    _Float16 repeated = __builtin_va_arg(copy, _Float16);
    __builtin_va_end(copy);
    __builtin_va_end(list);
    return fixed+small+(long)half+(long)repeated+(long)(named+real)+*p;
}

long compute_scalars(long x, long y) {
    return scalars(x, 1.25, (int)y, (_Float16)x, 2.75, &y);
}

noinline static long aggregates(HFA named, long fixed, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, fixed);
    HFA hfa = __builtin_va_arg(list, HFA);
    HVA hva = __builtin_va_arg(list, HVA);
    Pair pair = __builtin_va_arg(list, Pair);
    Large large = __builtin_va_arg(list, Large);
    unsigned __int128 wide = __builtin_va_arg(list, unsigned __int128);
    Vector vector = __builtin_va_arg(list, Vector);
    long tail = __builtin_va_arg(list, long);
    __builtin_va_end(list);
    return fixed+(long)named.c+(long)hfa.b+hva.b[0]+pair.a+2*pair.b
           +large.words[2]+(unsigned int)(wide>>64)+(unsigned int)wide+vector[1]+tail;
}

long compute_aggregates(long x, long y) {
    unsigned __int128 wide = ((unsigned __int128)(unsigned int)x << 64) | (unsigned int)y;
    return aggregates((HFA){1,2,3}, 4, (HFA){1,2,3}, (HVA){{1,2},{3,4}},
                      (Pair){x,y}, (Large){{1,x,y}}, wide, (Vector){1,7}, x);
}

noinline static long packed(long n0, long n1, long n2, long n3, long n4, long n5, long n6, long n7,
                            signed char a, signed char b, signed char c, signed char d, signed char e,
                            double f0, double f1, double f2, double f3, double f4, double f5, double f6,
                            HFA hfa, float spill, double end, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, end);
    long residue = (unsigned long)list & 15;
    long first = __builtin_va_arg(list, long);
    unsigned __int128 wide = __builtin_va_arg(list, unsigned __int128);
    __builtin_va_end(list);
    return n0+n1+n2+n3+n4+n5+n6+n7+a+b+c+d+e+(long)(f0+f1+f2+f3+f4+f5+f6+hfa.c+spill+end)
           +residue+first+(unsigned int)(wide>>64);
}

long compute_packed(long x, long y) {
    return packed(1,2,3,4,5,6,7,8, 1,2,3,4,5, 1,2,3,4,5,6,7, (HFA){1,2,3}, 4, 5,
                  y, (unsigned __int128)(unsigned int)x << 64);
}

noinline static Large result(long a, __int128 wide, long b, long c, long d,
                             long e, long f, signed char g, int h, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, h);
    long residue = (unsigned long)list & 15;
    long first = __builtin_va_arg(list, long);
    long second = __builtin_va_arg(list, long);
    __builtin_va_end(list);
    return (Large){{a+(long)wide+b+c+d+e+f+g+h+residue, first, second}};
}

long compute_sret(long x, long y) {
    Large result_value = result(1, 2, 3, 4, 5, 6, 7, 8, 9, x, y);
    return result_value.words[0] + 3*result_value.words[1] + result_value.words[2];
}
'''


@pytest.fixture(scope='module', params=[(TRIPLE, 0, False), (TRIPLE, 1, True),
                                       ('arm64-apple-ios15.0', 1, False)])
def darwin_ir(request):
    triple,level,binary = request.param
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    source = subprocess.run(
        [compiler, '-target', triple, f'-O{level}', '-x', 'c', '-', '-S', '-emit-llvm', '-o', '-'],
        input=PROGRAM, text=True, capture_output=True, check=True,
    ).stdout
    assert 'va_arg ptr ' in source and ', half' in source
    # LLVM 20 predates this lifetime attribute on caller-owned copies.
    source = source.replace('ptr dead_on_return ', 'ptr ')
    return bitcode(source) if binary else source


@pytest.mark.parametrize('family,pointer_model,expected', [
    ('scalars', 'opaque', lambda x,y: 3*x+2*y+4),
    ('aggregates', 'virtual', lambda x,y: 19+2*x+3*y+(x&0xffffffff)+(y&0xffffffff)),
    ('packed', 'virtual', lambda x,y: 91+y+(x&0xffffffff)),
    ('sret', 'virtual', lambda x,y: 53+3*x+y),
])
def test_clang_darwin_arm64_va_list(darwin_ir, family, pointer_model, expected, tmp_path):
    with font(tmp_path, darwin_ir, function=f'compute_{family}', pointer_model=pointer_model,
              limits=Limits(max_steps=48,max_memory_bytes=512), optimize=True) as machine:
        assert machine.manifest['optimization_skipped']['reason'] == 'variadic-calls'
        mask = (1<<64)-1
        for x,y in ((0,0), (11,23), (-17,9), (37,-3)):
            assert machine.invoke(x&mask,y&mask) == expected(x,y)&mask


def test_darwin_raw_float_uses_double_slot(tmp_path):
    source = f'target triple = "{TRIPLE}"\n' + LIST_INTRINSICS + '''
define { i64, i32, i64 } @take(i64 %named, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %cursor = load ptr, ptr %list
  %wide = load i64, ptr %cursor
  %narrow = va_arg ptr %list, float
  %bits = bitcast float %narrow to i32
  %last = va_arg ptr %list, i64
  call void @llvm.va_end.p0(ptr %list)
  %r0 = insertvalue { i64, i32, i64 } poison, i64 %wide, 0
  %r1 = insertvalue { i64, i32, i64 } %r0, i32 %bits, 1
  %r2 = insertvalue { i64, i32, i64 } %r1, i64 %last, 2
  ret { i64, i32, i64 } %r2
}
define { i64, i32, i64 } @compute(i32 %bits, i64 %last) {
  %narrow = bitcast i32 %bits to float
  %r = call { i64, i32, i64 } (i64, ...) @take(i64 0, float %narrow, i64 %last)
  ret { i64, i32, i64 } %r
}'''
    with font(tmp_path, source, function='compute') as machine:
        assert machine.invoke(0x3fc00000, 41) == (0x3ff8000000000000, 0x3fc00000, 41)
        assert machine.invoke(0x80000000, 29) == (1<<63, 1<<31, 29)
        assert machine.invoke(1, 43) == (0x36a0000000000000, 1, 43)


def test_darwin_fixed_byval_consumes_stack_but_no_gpr(tmp_path):
    source = f'target triple = "{TRIPLE}"\n' + LIST_INTRINSICS + '''
%pair = type { i64, i64, i64 }
define i64 @take(ptr byval(%pair) align 8 %p, i64 %a, i64 %b, i64 %c, i64 %d,
                 i64 %e, i64 %f, i64 %g, i64 %h, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %cursor = load ptr, ptr %list
  %address = ptrtoint ptr %cursor to i64
  %residue = and i64 %address, 15
  %last = va_arg ptr %list, i64
  %r = add i64 %last, %residue
  ret i64 %r
}
define i64 @compute(i64 %last) {
  %p = alloca %pair
  store %pair zeroinitializer, ptr %p
  %r = call i64 (ptr, i64, i64, i64, i64, i64, i64, i64, i64, ...) @take(
    ptr byval(%pair) align 8 %p, i64 0, i64 1, i64 2, i64 3, i64 4, i64 5, i64 6, i64 7, i64 %last)
  ret i64 %r
}'''
    with font(tmp_path, bitcode(source), function='compute', pointer_model='virtual',
              limits=Limits(max_memory_bytes=128)) as machine:
        assert machine.invoke(39) == 47


def test_darwin_vector_array_uses_contiguous_eight_byte_slots(tmp_path):
    source = f'target triple = "{TRIPLE}"\n' + LIST_INTRINSICS + '''
define i64 @take(i64 %named, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %first = va_arg ptr %list, i64
  %cursor = load ptr, ptr %list
  %block = load [2 x <2 x i64>], ptr %cursor, align 8
  %next = getelementptr inbounds i8, ptr %cursor, i64 32
  store ptr %next, ptr %list
  %last = va_arg ptr %list, i64
  call void @llvm.va_end.p0(ptr %list)
  %a = extractvalue [2 x <2 x i64>] %block, 0
  %b = extractvalue [2 x <2 x i64>] %block, 1
  %lo = extractelement <2 x i64> %a, i32 0
  %hi = extractelement <2 x i64> %b, i32 1
  %sum = add i64 %lo, %hi
  %head = add i64 %sum, %first
  %r = add i64 %head, %last
  ret i64 %r
}
define i64 @compute(i64 %first, i64 %last) {
  %r = call i64 (i64, ...) @take(i64 0, i64 %first,
    [2 x <2 x i64>] [<2 x i64> <i64 2, i64 3>, <2 x i64> <i64 5, i64 7>], i64 %last)
  ret i64 %r
}'''
    with font(tmp_path, source, function='compute') as machine:
        assert machine.invoke(11, 17) == 37
