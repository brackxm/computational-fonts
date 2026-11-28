# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Execute Linux RV64 variadic argument lists in HarfBuzz."""

import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_llvm import LLVMError, Limits, compile_ir, font
from test_variadic_calls import LIST_INTRINSICS


TRIPLE = 'riscv64-unknown-linux-gnu'
PROGRAM = r'''
#define noinline __attribute__((noinline))
typedef struct { long first, second; } Pair;
typedef struct { long words[3]; } Large;
typedef long Vector __attribute__((vector_size(16)));

noinline static long registers(long fixed, double d, float f, ...) {
    __builtin_va_list list, copy;
    __builtin_va_start(list, f);
    long initial = (unsigned long)list & 15;
    __builtin_va_copy(copy, list);
    long a = __builtin_va_arg(list, long);
    double b = __builtin_va_arg(list, double);
    long *p = __builtin_va_arg(list, long *);
    long repeated = __builtin_va_arg(copy, long);
    __builtin_va_end(copy);
    __builtin_va_end(list);
    return fixed + a + repeated + *p + (long)(d + b) + (long)f + initial;
}

long compute_registers(long x, long y) {
    return registers(x, 2.25, 4.0f, y, 3.75, &x);
}

noinline static long split(long a, long b, long c, long d, long e, long f, long g, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, g);
    Pair pair = __builtin_va_arg(list, Pair);
    unsigned __int128 wide = __builtin_va_arg(list, unsigned __int128);
    Large large = __builtin_va_arg(list, Large);
    Vector vector = __builtin_va_arg(list, Vector);
    long tail = __builtin_va_arg(list, long);
    __builtin_va_end(list);
    return a+b+c+d+e+f+g+pair.first+2*pair.second+(unsigned int)(wide>>64)
           +(unsigned int)wide+large.words[1]+vector[1]+tail;
}

long compute_split(long x, long y) {
    unsigned __int128 wide = ((unsigned __int128)(unsigned int)x << 64) | (unsigned int)y;
    return split(1, 2, 3, 4, 5, 6, 7, (Pair){x, y}, wide, (Large){{3,y,9}}, (Vector){x,7}, x);
}

noinline static long skip(long a, long b, long c, long d, long e, long f, long g, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, g);
    unsigned __int128 wide = __builtin_va_arg(list, unsigned __int128);
    long tail = __builtin_va_arg(list, long);
    __builtin_va_end(list);
    return a+b+c+d+e+f+g+2*(unsigned int)(wide>>64)+(unsigned int)wide+tail;
}

long compute_skip(long x, long y) {
    unsigned __int128 wide = ((unsigned __int128)(unsigned int)x << 64) | (unsigned int)y;
    return skip(1, 2, 3, 4, 5, 6, 7, wide, y);
}

noinline static long exhausted(long fixed, float a, float b, float c, float d,
                               float e, float f, float g, float h, float i, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, i);
    long initial = (unsigned long)list & 15;
    long first = __builtin_va_arg(list, long);
    unsigned __int128 wide = __builtin_va_arg(list, unsigned __int128);
    __builtin_va_end(list);
    return fixed + (long)(a+b+c+d+e+f+g+h+i) + initial + first + (unsigned int)(wide >> 64);
}

long compute_exhausted(long x, long y) {
    return exhausted(x, 1, 2, 3, 4, 5, 6, 7, 8, 9, y, (unsigned __int128)(unsigned int)x << 64);
}

noinline static Large make_result(long a, long b, long c, long d, long e, long f, Pair pair, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, pair);
    long initial = (unsigned long)list & 15;
    long first = __builtin_va_arg(list, long);
    long second = __builtin_va_arg(list, long);
    __builtin_va_end(list);
    return (Large){{a+b+c+d+e+f+pair.first+pair.second+initial, first, second}};
}

long compute_sret(long x, long y) {
    Large result = make_result(1, 2, 3, 4, 5, 6, (Pair){11, 13}, x, y);
    return result.words[0] + result.words[1] * 3 + result.words[2];
}
'''


@pytest.fixture(scope='module', params=[(0, False), (1, True)])
def clang_riscv_ir(request):
    level,binary = request.param
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    result = {}
    for abi in ('lp64', 'lp64f', 'lp64d'):
        source = subprocess.run(
            [compiler, '-target', TRIPLE, f'-mabi={abi}', f'-O{level}', '-x', 'c', '-', '-S', '-emit-llvm', '-o', '-'],
            input=PROGRAM, text=True, capture_output=True, check=True,
        ).stdout
        assert f'!"target-abi", !"{abi}"' in source
        # LLVM 20 predates this lifetime attribute on caller-owned copies.
        source = source.replace('ptr dead_on_return ', 'ptr ')
        result[abi] = bitcode(source) if binary else source
    return result


@pytest.mark.parametrize('family,abi,expected', [
    ('registers', 'lp64', lambda x,y: 2*x+2*y+18),
    ('registers', 'lp64f', lambda x,y: 2*x+2*y+10),
    ('registers', 'lp64d', lambda x,y: 2*x+2*y+18),
    ('split', 'lp64d', lambda x,y: 35+2*x+3*y+(x&0xffffffff)+(y&0xffffffff)),
    ('skip', 'lp64d', lambda x,y: 28+((2*x)&0xffffffff)+(y&0xffffffff)+y),
    ('exhausted', 'lp64', lambda x,y: 45+x+y+(x&0xffffffff)),
    ('exhausted', 'lp64f', lambda x,y: 45+x+y+(x&0xffffffff)),
    ('exhausted', 'lp64d', lambda x,y: 45+x+y+(x&0xffffffff)),
    ('sret', 'lp64d', lambda x,y: 53+3*x+y),
])
def test_clang_riscv64_va_list(clang_riscv_ir, family, abi, expected, tmp_path):
    with font(tmp_path, clang_riscv_ir[abi], function=f'compute_{family}', pointer_model='virtual',
              limits=Limits(max_steps=48,max_memory_bytes=512), optimize=True) as machine:
        assert machine.manifest['optimization_skipped']['reason'] == 'variadic-calls'
        mask = (1<<64)-1
        for x,y in ((0, 0), (11, 23), (-17, 9), (37, -3)):
            assert machine.invoke(x&mask,y&mask) == expected(x,y)&mask


def test_riscv64_raw_va_arg_aligns_two_slot_values(tmp_path):
    source = f'target triple = "{TRIPLE}"\n' + LIST_INTRINSICS + '''
define { i64, i64, i64, i64 } @read(i64 %fixed, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %cursor = load ptr, ptr %list
  %address = ptrtoint ptr %cursor to i64
  %residue = and i64 %address, 15
  %wide = va_arg ptr %list, i128
  %pair = va_arg ptr %list, [2 x i64]
  %last = va_arg ptr %list, double
  call void @llvm.va_end.p0(ptr %list)
  %lo = trunc i128 %wide to i64
  %high = lshr i128 %wide, 64
  %hi = trunc i128 %high to i64
  %first = extractvalue [2 x i64] %pair, 0
  %second = extractvalue [2 x i64] %pair, 1
  %sum = add i64 %first, %second
  %checked = add i64 %sum, %residue
  %bits = bitcast double %last to i64
  %r0 = insertvalue { i64, i64, i64, i64 } poison, i64 %lo, 0
  %r1 = insertvalue { i64, i64, i64, i64 } %r0, i64 %hi, 1
  %r2 = insertvalue { i64, i64, i64, i64 } %r1, i64 %checked, 2
  %r3 = insertvalue { i64, i64, i64, i64 } %r2, i64 %bits, 3
  ret { i64, i64, i64, i64 } %r3
}
define { i64, i64, i64, i64 } @compute(i64 %lo, i64 %hi) {
  %low = zext i64 %lo to i128
  %high = zext i64 %hi to i128
  %shifted = shl i128 %high, 64
  %wide = or i128 %shifted, %low
  %r = call { i64, i64, i64, i64 } (i64, ...) @read(
    i64 0, i128 %wide, [2 x i64] [i64 3, i64 11], double -0.0)
  ret { i64, i64, i64, i64 } %r
}'''
    with font(tmp_path, bitcode(source), function='compute', pointer_model='virtual') as machine:
        # The hidden sret address and the named i64 occupy two registers.
        assert machine.invoke(11, 1 << 63) == (11, 1 << 63, 14, 1 << 63)

    other_abi = source + '\n!llvm.module.flags = !{!0}\n!0 = !{i32 1, !"target-abi", !"lp64e"}\n'
    with pytest.raises(LLVMError, match='unsupported Linux RISC-V variadic ABI: lp64e'):
        compile_ir(other_abi, function='compute', pointer_model='virtual')


@pytest.mark.parametrize('features,residue', [('', 8), ('+f', 8), ('+f,+d', 0)])
def test_riscv64_uses_callee_features_without_an_abi_flag(features, residue, tmp_path):
    source = f'target triple = "{TRIPLE}"\n' + LIST_INTRINSICS + f'''
define i64 @take(double %fixed, ...) "target-features"="{features}" {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %cursor = load ptr, ptr %list
  %address = ptrtoint ptr %cursor to i64
  %offset = and i64 %address, 15
  %value = va_arg ptr %list, i64
  call void @llvm.va_end.p0(ptr %list)
  %result = add i64 %offset, %value
  ret i64 %result
}}
define i64 @compute(i64 %value) {{
  %result = call i64 (double, ...) @take(double 1.0, i64 %value)
  ret i64 %result
}}'''
    with font(tmp_path, source, function='compute', pointer_model='virtual') as machine:
        assert machine.invoke(35) == 35+residue


def test_riscv64_byval_arguments_use_independent_caller_owned_copies(tmp_path):
    source = f'target triple = "{TRIPLE}"\n' + LIST_INTRINSICS + '''
define ptr @take(ptr byval(i64) align 8 %fixed, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %unnamed = va_arg ptr %list, ptr
  call void @llvm.va_end.p0(ptr %list)
  store i64 11, ptr %fixed
  %v = load i64, ptr %unnamed
  %changed = add i64 %v, 5
  store i64 %changed, ptr %unnamed
  ret ptr %unnamed
}
define { i64, i64 } @compute(i64 %v) {
  %original = alloca i64
  store i64 %v, ptr %original
  %copy = call ptr (ptr, ...) @take(ptr byval(i64) align 8 %original,
                                 ptr byval(i64) align 8 %original)
  %a = load i64, ptr %original
  %b = load i64, ptr %copy
  %r0 = insertvalue { i64, i64 } poison, i64 %a, 0
  %r1 = insertvalue { i64, i64 } %r0, i64 %b, 1
  ret { i64, i64 } %r1
}'''
    with font(tmp_path, bitcode(source), function='compute') as machine:
        assert machine.invoke(42) == (42, 47)
