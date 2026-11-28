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


@pytest.mark.parametrize('level,binary,pointer_model', [(0, False, 'opaque'), (1, True, 'virtual')])
@pytest.mark.parametrize('family,reference', [
    ('registers', lambda x,y: 2*x+2*y+6),
    ('aggregates', lambda x,y: x+y+28),
    ('spills', lambda x,y: x+(x&0xffffffff)+(y&0xffffffff)+11),
    ('sret', lambda x,y: 5+3*x+y),
])
def test_clang_aapcs64_va_list(level, binary, pointer_model, family, reference, tmp_path):
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    source = subprocess.run(
        [compiler, '-target', 'aarch64-unknown-linux-gnu', f'-O{level}', '-x', 'c', '-', '-S', '-emit-llvm', '-o', '-'],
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


def test_aapcs64_va_arg_rounds_gp_cursor_and_preserves_vr_lanes(tmp_path):
    source = 'target triple = "aarch64-unknown-linux-gnu"\n' + LIST_INTRINSICS + '''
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
