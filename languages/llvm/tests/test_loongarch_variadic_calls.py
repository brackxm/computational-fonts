# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Variadic argument layout on LoongArch32 and LoongArch64 ELF."""

import pytest

from test_bits_hints import bitcode
from test_llvm import LLVMError, Limits, compile_ir, font
from test_stack32_variadic_calls import DECLARATIONS, frontend_ir


PROGRAM = '''
#if __SIZEOF_LONG__ == 8
typedef unsigned __int128 Wide;
#else
typedef unsigned long long Wide;
#endif
typedef unsigned long U;
typedef unsigned Vec __attribute__((vector_size(16)));
typedef struct { U a, b; } Pair;
typedef struct { U words[3]; } Large;
#define WIDE(lo,hi) ((Wide)(hi) << (sizeof(U)*8) | (lo))
#define HIGH(wide) ((U)((wide) >> (sizeof(U)*8)))
#define noinline __attribute__((noinline))

noinline U read_mixed(double fixed64, float fixed32, U named, ...) {
    __builtin_va_list ap, copy;
    __builtin_va_start(ap, named);
    U phase = (U)ap & 15;
    __builtin_va_copy(copy, ap);
    Pair pair = __builtin_va_arg(ap, Pair);
    Wide wide = __builtin_va_arg(ap, Wide);
    Large large = __builtin_va_arg(ap, Large);
    Vec vector = __builtin_va_arg(ap, Vec);
    double tail = __builtin_va_arg(ap, double);
    Pair again = __builtin_va_arg(copy, Pair);
    __builtin_va_end(copy);
    __builtin_va_end(ap);
    return (U)fixed64 + (U)fixed32 + named + phase + pair.b + (U)wide + HIGH(wide)
           + large.words[1] + vector[2] + (U)tail + again.a;
}

U compute_mixed(U x) {
    return read_mixed(3.0, 4.0f, 5, (Pair){7,x}, WIDE(13,x),
                      (Large){{9,17,21}}, (Vec){2,3,29,4}, 23.0);
}

noinline U read_split(U a, U b, U c, U d, U e, U f, U g, ...) {
    __builtin_va_list ap;
    __builtin_va_start(ap, g);
    Pair pair = __builtin_va_arg(ap, Pair);
    Wide wide = __builtin_va_arg(ap, Wide);
    U tail = __builtin_va_arg(ap, U);
    __builtin_va_end(ap);
    return a+b+c+d+e+f+g+pair.a+pair.b+(U)wide+HIGH(wide)+tail;
}

noinline U read_skip(U a, U b, U c, U d, U e, U f, U g, ...) {
    __builtin_va_list ap;
    __builtin_va_start(ap, g);
    Wide wide = __builtin_va_arg(ap, Wide);
    U tail = __builtin_va_arg(ap, U);
    __builtin_va_end(ap);
    return a+b+c+d+e+f+g+(U)wide+HIGH(wide)+tail;
}

U compute_boundary(U x) {
    return read_split(1,2,3,4,5,6,7,(Pair){7,x},WIDE(13,x),3ul)
           + read_skip(1,2,3,4,5,6,7,WIDE(9,x),5ul);
}
'''


@pytest.mark.parametrize('bits,fpu,environment,phase',[
    (32,'none','gnu',0), (32,'32','gnu',12), (32,'64','gnu',4),
    (64,'none','gnu',8), (64,'32','gnu',0), (64,'64','gnu',8),
    (64,'64','gnusf',8), (64,'64','gnuf32',8),
])
def test_clang_loongarch_variadic_arguments(tmp_path,bits,fpu,environment,phase):
    target = f'loongarch{bits}-unknown-linux-{environment}'
    level = '0' if fpu=='32' else '1'
    source = frontend_ir(tmp_path,PROGRAM,target,level,flags=(f'-mfpu={fpu}',))
    call = next(line for line in source.splitlines() if 'call ' in line and '@read_mixed(' in line)
    carrier = f'[2 x i{bits}]'
    assert carrier in call and 'llvm.va_copy' in source
    source = source.replace('ptr dead_on_return ','ptr ')
    with font(tmp_path,bitcode(source) if level=='1' else source,function='compute_mixed',
              pointer_model='virtual',optimize=True,limits=Limits(max_memory_bytes=384)) as machine:
        assert machine.manifest.get('pointer_width',64)==bits
        assert machine.manifest['optimization_skipped']['reason']=='variadic-calls'
        mask = (1<<bits)-1
        for value in (0,7,mask):
            assert machine.invoke(value)==((101 + 2*value + phase)&mask)


@pytest.mark.parametrize('bits',[32,64])
def test_clang_loongarch_split_and_skipped_registers(tmp_path,bits):
    target = f'loongarch{bits}-unknown-elf'
    source = frontend_ir(tmp_path,PROGRAM,target,'1',flags=('-mfpu=64',)).replace('ptr dead_on_return ','ptr ')
    with font(tmp_path,source,function='compute_boundary',pointer_model='virtual',
              limits=Limits(max_memory_bytes=384)) as machine:
        mask = (1<<bits)-1
        for value in (7,mask):
            assert machine.invoke(value)==((93 + 3*value)&mask)


@pytest.mark.parametrize('bits,environment,features,phase',[
    (32,'gnu','',12),
    (32,'gnu','+f,+d',4),
    (64,'gnu','',8),
    (64,'gnusf','+f,+d',0),
    (64,'gnuf32','+f,+d',8),
])
def test_loongarch_named_double_cursor_phase(tmp_path,bits,environment,features,phase):
    word = f'i{bits}'
    source = f'target triple = "loongarch{bits}-unknown-linux-{environment}"\n'+DECLARATIONS+f'''
define {word} @read(double %double, {word} %fixed, ...) "target-features"="{features}" {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %cursor = load ptr, ptr %list
  %address = ptrtoint ptr %cursor to {word}
  %phase = and {word} %address, 15
  %value = va_arg ptr %list, {word}
  %r = add {word} %value, %phase
  ret {word} %r
}}
define {word} @f({word} %value) "target-features"="{features}" {{
  %r = call {word} (double, {word}, ...) @read(double 2.0, {word} 0, {word} %value)
  ret {word} %r
}}'''
    with font(tmp_path,source,function='f',pointer_model='virtual') as machine:
        assert machine.invoke(31)==31+phase


def test_loongarch64_variadic_byval_and_sign_extended_carrier(tmp_path):
    source = 'target triple = "loongarch64-unknown-elf"\n'+DECLARATIONS+'''
define ptr @read(i32 %fixed, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %copy = va_arg ptr %list, ptr
  %extended = va_arg ptr %list, i64
  store i64 %extended, ptr %copy
  ret ptr %copy
}
define { i64, i64 } @f(i32 %value) {
  %original = alloca i64
  store i64 19, ptr %original
  %copied = call ptr (i32, ...) @read(i32 0, ptr byval(i64) align 8 %original, i32 signext %value)
  %a = load i64, ptr %original
  %b = load i64, ptr %copied
  %pair = insertvalue { i64, i64 } poison, i64 %a, 0
  %result = insertvalue { i64, i64 } %pair, i64 %b, 1
  ret { i64, i64 } %result
}'''
    with font(tmp_path,source,function='f') as machine:
        assert machine.invoke(0x80000000)==(19,0xffffffff80000000)
        assert machine.invoke(7)==(19,7)
    invalid = source+'\n!llvm.module.flags = !{!0}\n!0 = !{i32 1, !"target-abi", !"ilp32s"}\n'
    with pytest.raises(LLVMError,match='unsupported LoongArch64 variadic ABI: ilp32s'):
        compile_ir(invalid,function='f')


def test_loongarch32_raw_indirect_i128_through_musttail(tmp_path):
    source = 'target triple = "loongarch32-unknown-elf"\n'+DECLARATIONS+'''
define i32 @read(i32 %fixed, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %big = va_arg ptr %list, i128
  %next = va_arg ptr %list, i32
  %high = lshr i128 %big, 96
  %hi = trunc i128 %high to i32
  %r = add i32 %hi, %next
  ret i32 %r
}
define i32 @forward(i32 %fixed, ...) {
  %r = musttail call i32 (i32, ...) @read(i32 %fixed, ...)
  ret i32 %r
}
define i32 @f(i32 %value, i1 %tail) {
  %bits = zext i32 %value to i128
  %wide = shl i128 %bits, 96
  %target = select i1 %tail, ptr @forward, ptr @read
  %r = call i32 (i32, ...) %target(i32 0, i128 %wide, i32 19)
  ret i32 %r
}'''
    with font(tmp_path,bitcode(source),function='f',limits=Limits(max_memory_bytes=128)) as machine:
        assert machine.invoke(23,0)==machine.invoke(23,1)==42
