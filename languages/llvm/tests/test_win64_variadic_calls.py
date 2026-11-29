# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Windows x64 variadic lists and Clang's ABI-lowered argument accesses."""

import ctypes
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_llvm import Limits, WasmTrap, font
from test_variadic_calls import LIST_INTRINSICS


PROGRAM = r'''
#if defined(_WIN32)
#define ABI
#define LIST __builtin_va_list
#define START __builtin_va_start
#define COPY __builtin_va_copy
#define END __builtin_va_end
#else
#define ABI __attribute__((ms_abi))
#define LIST __builtin_ms_va_list
#define START __builtin_ms_va_start
#define COPY __builtin_ms_va_copy
#define END __builtin_ms_va_end
#endif

typedef struct { int first, second; } Pair;
typedef struct { long long words[3]; } Large;
typedef float Vector __attribute__((vector_size(16)));
typedef long long Word __attribute__((vector_size(8)));

static ABI __attribute__((noinline)) long long collect(int fixed, ...) {
    LIST list, copy;
    START(list, fixed);
    int integer = __builtin_va_arg(list, int);
    double number = __builtin_va_arg(list, double);
    COPY(copy, list);
    Pair pair = __builtin_va_arg(list, Pair);
    Large large = __builtin_va_arg(list, Large);
    const int *address = __builtin_va_arg(list, const int *);
    Vector vector = __builtin_va_arg(list, Vector);
    unsigned __int128 wide = __builtin_va_arg(list, unsigned __int128);
    Word word = __builtin_va_arg(list, Word);
    Pair repeated = __builtin_va_arg(copy, Pair);
    END(copy);
    END(list);
    return (long long)fixed + integer + (int)number + pair.first + repeated.second
        + large.words[2] + *address + (int)vector[3]
        + (unsigned int)(wide >> 64) + (unsigned int)wide + word[0];
}

long long compute(int x, int y) {
    const int stored = x ^ y;
    unsigned __int128 wide = ((unsigned __int128)(unsigned int)x << 64) | (unsigned int)y;
    return collect(5, x, 2.75, (Pair){x, y}, (Large){{1, 9, y}}, &stored,
                   (Vector){1, 2, 3, 7}, wide, (Word){13});
}
'''


@pytest.mark.parametrize('target,level,binary,pointer_model', [
    ('x86_64-pc-windows-msvc', 0, False, 'opaque'),
    ('x86_64-pc-windows-msvc', 1, True, 'virtual'),
    ('x86_64-w64-windows-gnu', 1, True, 'opaque'),
    ('x86_64-unknown-linux-gnu', 1, True, 'opaque'),
])
def test_clang_win64_va_list_matches_native_ms_abi(target, level, binary, pointer_model, tmp_path):
    host = llvm.get_default_triple().split('-')
    if host[0]!='x86_64' or 'linux' not in host:
        pytest.skip('Native Microsoft x64 ABI reference requires Linux x86-64 Clang')
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    command = [compiler, f'-O{level}', '-x', 'c', '-']
    source = subprocess.run(
        [*command, '-target', target, '-S', '-emit-llvm', '-o', '-'], input=PROGRAM, text=True,
        capture_output=True, check=True,
    ).stdout
    # Newer Clang marks the caller's temporary copies with a lifetime attribute
    # unknown to the pinned LLVM 20 reader. The calling convention is unchanged.
    source = source.replace('ptr dead_on_return ', 'ptr ')
    assert 'llvm.va_start.p0' in source
    if '-linux-' in target:
        assert 'win64cc' in source
    else:
        assert 'llvm.va_copy.p0' in source
    library = tmp_path/'reference.so'
    subprocess.run([*command, '-target', 'x86_64-unknown-linux-gnu', '-shared', '-fPIC', '-o', str(library)],
                   input=PROGRAM, text=True, capture_output=True, check=True)
    native = ctypes.CDLL(str(library)).compute
    native.argtypes = (ctypes.c_int,ctypes.c_int)
    native.restype = ctypes.c_uint64
    with font(
        tmp_path, bitcode(source) if binary else source, function='compute', optimize=True,
        pointer_model=pointer_model, limits=Limits(max_steps=32,max_memory_bytes=512),
    ) as machine:
        assert machine.manifest['optimization_skipped']['reason'] == 'variadic-calls'
        for args in ((0, 0), (13, 19), (0xfffffffc, 21), (37, 0xffffffff), (0x80000000, 0x7fffffff)):
            assert machine.invoke(*args) == native(*args), args


def test_win64_va_arg_consumes_slots_including_a_split_wide_integer(tmp_path):
    source = 'target triple = "x86_64-pc-windows-msvc"\n' + LIST_INTRINSICS + '''
define { i64, i64, i32, <4 x i32> } @read(i32 %a, i32 %b, i32 %c, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %wide = va_arg ptr %list, i128
  %tail = va_arg ptr %list, i32
  %vector = va_arg ptr %list, <4 x i32>
  call void @llvm.va_end.p0(ptr %list)
  %lo = trunc i128 %wide to i64
  %upper = lshr i128 %wide, 64
  %hi = trunc i128 %upper to i64
  %r0 = insertvalue { i64, i64, i32, <4 x i32> } poison, i64 %lo, 0
  %r1 = insertvalue { i64, i64, i32, <4 x i32> } %r0, i64 %hi, 1
  %r2 = insertvalue { i64, i64, i32, <4 x i32> } %r1, i32 %tail, 2
  %r3 = insertvalue { i64, i64, i32, <4 x i32> } %r2, <4 x i32> %vector, 3
  ret { i64, i64, i32, <4 x i32> } %r3
}
define { i64, i64, i32, <4 x i32> } @compute(i64 %lo, i64 %hi, i32 %tail) {
  %low = zext i64 %lo to i128
  %high = zext i64 %hi to i128
  %shifted = shl i128 %high, 64
  %wide = or i128 %shifted, %low
  %r = call { i64, i64, i32, <4 x i32> } (i32, i32, i32, ...) @read(
    i32 0, i32 0, i32 0, i128 %wide, i32 %tail, <4 x i32> <i32 2, i32 4, i32 8, i32 16>)
  ret { i64, i64, i32, <4 x i32> } %r
}'''
    with font(tmp_path, bitcode(source), function='compute') as machine:
        assert machine.invoke(11, 1 << 63, 29) == (11, 1 << 63, 29, 2, 4, 8, 16)


def test_win64_exhausted_list_does_not_read_another_allocation(tmp_path):
    source = 'target triple = "x86_64-pc-windows-msvc"\n' + LIST_INTRINSICS + '''
define i32 @read(...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %first = va_arg ptr %list, i32
  %missing = va_arg ptr %list, i32
  ret i32 %missing
}
define i32 @compute() {
  %r = call i32 (...) @read(i32 11)
  ret i32 %r
}'''
    with font(tmp_path, source, function='compute') as machine:
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke()
