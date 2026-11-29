# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Execute standard and embedded RV32 argument lists in HarfBuzz."""

import pytest

from test_bits_hints import bitcode
from test_llvm import LLVMError, Limits, compile_ir, font
from test_stack32_variadic_calls import DECLARATIONS, frontend_ir


PROGRAM = '''
#define noinline __attribute__((noinline))
typedef unsigned U32;
typedef unsigned long long U64;
typedef unsigned _BitInt(128) U128;
typedef struct { U32 low, high; } Pair;
typedef struct { U32 words[3]; } Large;
typedef struct { double d; U32 word; } FPRecord;

noinline static U32 skip(U32 a, U32 b, U32 c, U32 d, U32 e, U32 f, U32 g, ...) {
    __builtin_va_list list, copy;
    __builtin_va_start(list, g);
    __builtin_va_copy(copy, list);
    U64 pair = __builtin_va_arg(list, U64);
    U32 tail = __builtin_va_arg(list, U32);
    U64 again = __builtin_va_arg(copy, U64);
    __builtin_va_end(list);
    __builtin_va_end(copy);
    return a+b+c+d+e+f+g + (U32)pair + (U32)(again>>32) + tail;
}

noinline static U32 embedded(U32 a, U32 b, U32 c, U32 d, U32 e, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, e);
    U64 pair = __builtin_va_arg(list, U64);
    U32 tail = __builtin_va_arg(list, U32);
    __builtin_va_end(list);
    return a+b+c+d+e + (U32)pair + (U32)(pair>>32) + tail;
}

noinline static U32 registers(double d, float f, U32 fixed, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, fixed);
    U32 phase = (unsigned long)list & 15u;
    U32 first = __builtin_va_arg(list, U32);
    U64 pair = __builtin_va_arg(list, U64);
    __builtin_va_end(list);
    return fixed + (U32)d + (U32)f + phase + first + (U32)pair;
}

noinline static U32 shapes(FPRecord fixed, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, fixed);
    Pair pair = __builtin_va_arg(list, Pair);
    Large large = __builtin_va_arg(list, Large);
    U128 huge = __builtin_va_arg(list, U128);
    double tail = __builtin_va_arg(list, double);
    __builtin_va_end(list);
    return (U32)fixed.d + fixed.word + pair.high + large.words[1]
           + (U32)huge + (U32)(huge >> 96) + (U32)tail;
}

U32 compute_skip(U32 v) { return skip(1,2,3,4,5,6,7,(U64)v<<32|9u,3u); }
U32 compute_embedded(U32 v) { return embedded(1,2,3,4,5,(U64)v<<32|9u,3u); }
U32 compute_registers(U32 v) { return registers(2.0, 4.0f, 3u, v, 5ull); }
U32 compute_shapes(U32 v) {
    return shapes((FPRecord){2.0,3u}, (Pair){5u,v}, (Large){{7u,11u,13u}}, (U128)v<<96|17u,19.0);
}
'''


@pytest.mark.parametrize('abi,target,family,slope,constant',[
    ('ilp32','riscv32-unknown-linux-gnu','skip',1,40),
    ('ilp32d','riscv32-unknown-linux-gnu','skip',1,40),
    ('ilp32e','riscv32-unknown-elf','skip',1,40),
    ('ilp32e','riscv32-unknown-elf','embedded',1,27),
    ('ilp32','riscv32-unknown-linux-gnu','registers',1,14),
    ('ilp32f','riscv32-unknown-linux-gnu','registers',1,26),
    ('ilp32d','riscv32-unknown-linux-gnu','registers',1,18),
    ('ilp32','riscv32-unknown-elf','shapes',2,52),
    ('ilp32d','riscv32-unknown-linux-gnu','shapes',2,52),
    ('ilp32e','riscv32-unknown-elf','shapes',2,52),
])
def test_clang_riscv32_va_list(tmp_path,abi,target,family,slope,constant):
    isa = 'rv32em' if abi=='ilp32e' else 'rv32imafd'
    level = '0' if family=='registers' else '1'
    source = frontend_ir(tmp_path,PROGRAM,target,level,flags=(f'-march={isa}',f'-mabi={abi}'))
    assert f'!"target-abi", !"{abi}"' in source
    # The LLVM 20 reader predates this attribute on caller-owned copies.
    source = source.replace('ptr dead_on_return ','ptr ')
    with font(tmp_path,bitcode(source) if level=='1' else source,function=f'compute_{family}',
              pointer_model='virtual',optimize=True,limits=Limits(max_memory_bytes=192)) as machine:
        assert machine.manifest['pointer_width']==32
        assert machine.manifest['optimization_skipped']['reason']=='variadic-calls'
        for value in (0,7,0xffffffff):
            assert machine.invoke(value)==((slope*value+constant)&0xffffffff)


@pytest.mark.parametrize('features,advance',[('+i',12),('+e',8)])
def test_riscv32_raw_pair_slot_alignment_without_an_abi_flag(tmp_path,features,advance):
    source = 'target triple = "riscv32-unknown-elf"\n'+DECLARATIONS+f'''
define i32 @read(i32 %fixed, ...) "target-features"="{features}" {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %before = load ptr, ptr %list
  %wide = va_arg ptr %list, i64
  %after = load ptr, ptr %list
  %start = ptrtoint ptr %before to i32
  %end = ptrtoint ptr %after to i32
  %advance = sub i32 %end, %start
  %high = lshr i64 %wide, 32
  %word = trunc i64 %high to i32
  %value = add i32 %advance, %word
  ret i32 %value
}}
define i32 @f(i32 %x) "target-features"="{features}" {{
  %word = zext i32 %x to i64
  %wide = shl i64 %word, 32
  %r = call i32 (i32, ...) @read(i32 0, i64 %wide)
  ret i32 %r
}}'''
    with font(tmp_path,source,function='f',pointer_model='virtual') as machine:
        assert machine.invoke(23)==23+advance
    invalid = source+'\n!llvm.module.flags = !{!0}\n!0 = !{i32 1, !"target-abi", !"lp64"}\n'
    with pytest.raises(LLVMError,match='unsupported RV32 variadic ABI: lp64'):
        compile_ir(invalid,function='f',pointer_model='virtual')


@pytest.mark.parametrize('abi,features,phase',[('ilp32','+m',8),('ilp32d','+m,+f,+d',4)])
def test_riscv32_mixed_return_uses_a_hidden_pointer_only_when_demoted(tmp_path,abi,features,phase):
    source = 'target triple = "riscv32-unknown-linux-gnu"\n'+DECLARATIONS+f'''
define {{ double, i32 }} @read(i32 %fixed, ...) "target-features"="{features}" {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %cursor = load ptr, ptr %list
  %address = ptrtoint ptr %cursor to i32
  %phase = and i32 %address, 15
  %argument = va_arg ptr %list, i32
  %value = add i32 %argument, %phase
  %r = insertvalue {{ double, i32 }} {{ double 0.0, i32 0 }}, i32 %value, 1
  ret {{ double, i32 }} %r
}}
define i32 @f(i32 %x) "target-features"="{features}" {{
  %r = call {{ double, i32 }} (i32, ...) @read(i32 0, i32 %x)
  %value = extractvalue {{ double, i32 }} %r, 1
  ret i32 %value
}}
!llvm.module.flags = !{{!0}}
!0 = !{{i32 1, !"target-abi", !"{abi}"}}
'''
    with font(tmp_path,source,function='f',pointer_model='virtual') as machine:
        assert machine.invoke(19)==19+phase


def test_riscv32_indirect_carriers_and_byval_across_a_tail_call(tmp_path):
    source = 'target triple = "riscv32-unknown-linux-gnu"\n'+DECLARATIONS+'''
define i32 @read(i32 %fixed, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %integer = va_arg ptr %list, i128
  %copy = va_arg ptr %list, ptr
  %before = load i32, ptr %copy
  store i32 97, ptr %copy
  %tail = va_arg ptr %list, i32
  %upper = lshr i128 %integer, 96
  %word = trunc i128 %upper to i32
  %a = add i32 %before, %word
  %result = add i32 %a, %tail
  ret i32 %result
}
define i32 @forward(i32 %fixed, ...) {
  %r = musttail call i32 (i32, ...) @read(i32 %fixed, ...)
  ret i32 %r
}
define { i32, i32 } @f(i32 %x, i1 %tail) {
  %original = alloca i32
  store i32 %x, ptr %original
  %word = zext i32 %x to i128
  %wide = shl i128 %word, 96
  %target = select i1 %tail, ptr @forward, ptr @read
  %r = call i32 (i32, ...) %target(i32 0, i128 %wide, ptr byval(i32) %original, i32 13)
  %intact = load i32, ptr %original
  %a = insertvalue { i32, i32 } poison, i32 %r, 0
  %out = insertvalue { i32, i32 } %a, i32 %intact, 1
  ret { i32, i32 } %out
}'''
    with font(tmp_path,bitcode(source),function='f',limits=Limits(max_call_depth=3,max_memory_bytes=128)) as machine:
        assert machine.invoke(31,0)==machine.invoke(31,1)==(75,31)
