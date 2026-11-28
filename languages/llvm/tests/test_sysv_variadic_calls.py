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


PROGRAM = r'''
#define noinline __attribute__((noinline))
typedef struct { long integer; double number; } Pair;
typedef struct { long words[4]; } Large;
typedef long Vector __attribute__((vector_size(16)));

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
'''


@pytest.mark.parametrize('level,binary,pointer_model', [(0, False, 'opaque'), (1, True, 'virtual')])
@pytest.mark.parametrize('family', ['registers', 'spills', 'aggregates', 'vectors'])
def test_clang_sysv_va_list_matches_native(level, binary, pointer_model, family, tmp_path):
    host = llvm.get_default_triple().split('-')
    if host[0]!='x86_64' or 'linux' not in host:
        pytest.skip('Native Linux x86-64 ABI reference unavailable')
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    source = subprocess.run(
        [compiler, '-target', 'x86_64-unknown-linux-gnu', f'-O{level}', '-S', '-emit-llvm', '-x', 'c', '-', '-o', '-'],
        input=PROGRAM, text=True, capture_output=True, check=True,
    ).stdout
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
