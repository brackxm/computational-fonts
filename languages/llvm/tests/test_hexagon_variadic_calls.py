# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Closed Hexagon stack and Linux musl register-save variadic calls."""

import pytest

from test_bits_hints import bitcode
from test_llvm import Limits, WasmTrap, font
from test_stack32_variadic_calls import DECLARATIONS, FRONTEND, frontend_ir


STACK_TARGET = 'hexagon-unknown-elf'
MUSL_TARGET = 'hexagon-unknown-linux-musl'
TARGETS = (STACK_TARGET,MUSL_TARGET)


@pytest.mark.parametrize('target',TARGETS)
@pytest.mark.parametrize('level',['0','1'])
def test_clang_hexagon_variadic_arguments_and_cursor_copies(tmp_path,target,level):
    source = frontend_ir(tmp_path,FRONTEND,target,level)
    assert 'llvm.va_copy' in source
    assert ('type { ptr, ptr, ptr }' in source)==(target==MUSL_TARGET)
    with font(tmp_path,bitcode(source) if level=='1' else source,function='f',
              pointer_model='virtual',optimize=True,limits=Limits(max_memory_bytes=208)) as machine:
        assert machine.manifest['pointer_width']==32
        assert machine.manifest['optimization_skipped']['reason']=='variadic-calls'
        for value in (0,7,0xffffffff):
            assert machine.invoke(value)==((value+31)&0xffffffff)


FRONTEND_BOUNDARIES = '''typedef unsigned U;
typedef unsigned long long Wide;
typedef struct { U a,b,c,d; } Large;
typedef struct { U a,b,c; } Named;
typedef __builtin_va_list Va;
#define NOINLINE __attribute__((noinline))

NOINLINE U read_pair_spill(U a, U b, U c, U d, U e, ...) {
    Va ap;
    __builtin_va_start(ap, e);
    Wide pair = __builtin_va_arg(ap, Wide);
    U tail = __builtin_va_arg(ap, U);
    __builtin_va_end(ap);
    return a+b+c+d+e+(U)pair+(U)(pair >> 32)+tail;
}
U pair_spill(U x) { return read_pair_spill(1,2,3,4,5, (Wide)7 << 32 | x, 11u); }

NOINLINE U read_inline(U a, ...) {
    Va ap;
    __builtin_va_start(ap, a);
    U first = __builtin_va_arg(ap, U);
    Large block = __builtin_va_arg(ap, Large);
    Wide pair = __builtin_va_arg(ap, Wide);
    U tail = __builtin_va_arg(ap, U);
    __builtin_va_end(ap);
    return a+first+block.c+(U)pair+(U)(pair >> 32)+tail;
}
U inline_block(U x) { return read_inline(1, x, (Large){2,3,5,7}, (Wide)11 << 32 | 13u, 17u); }

NOINLINE U read_named_spill(U a, U b, U c, U d, U e, U f, U g, ...) {
    Va ap;
    __builtin_va_start(ap, g);
    U phase;
    __builtin_memcpy(&phase,&ap,sizeof(phase));
    phase &= 7;
    Wide pair = __builtin_va_arg(ap, Wide);
    U tail = __builtin_va_arg(ap, U);
    __builtin_va_end(ap);
    return a+b+c+d+e+f+g+(U)pair+(U)(pair >> 32)+tail+phase;
}
U named_spill(U x) { return read_named_spill(1,2,3,4,5,6,7, (Wide)19 << 32 | x, 31u); }

NOINLINE U read_named_byval(Named named, U marker, ...) {
    Va ap;
    __builtin_va_start(ap, marker);
    Large overflow = __builtin_va_arg(ap, Large);
    U first = __builtin_va_arg(ap, U);
    Wide pair = __builtin_va_arg(ap, Wide);
    __builtin_va_end(ap);
    return named.b + marker + overflow.d + first + (U)pair + (U)(pair >> 32);
}
U named_byval(U x) { return read_named_byval((Named){1,2,3}, 7, (Large){4,5,6,11}, x, (Wide)17 << 32 | 13u); }
'''


@pytest.mark.parametrize('target',TARGETS)
@pytest.mark.parametrize('entry,addition',[('pair_spill',33),('inline_block',47),('named_spill',82),('named_byval',50)])
def test_clang_hexagon_register_and_stack_boundaries(tmp_path,target,entry,addition):
    source = frontend_ir(tmp_path,FRONTEND_BOUNDARIES,target,'1')
    assert 'byval(%struct.Large)' in source
    with font(tmp_path,bitcode(source),function=entry,pointer_model='virtual',
              limits=Limits(max_memory_bytes=144)) as machine:
        for value in (0,7,0xffffffff):
            assert machine.invoke(value)==((value+addition)&0xffffffff)


@pytest.mark.parametrize('target',TARGETS)
def test_hexagon_raw_va_arg_keeps_the_copy_cursor_independent(tmp_path,target):
    storage = '{ ptr, ptr, ptr }' if target==MUSL_TARGET else 'ptr'
    source = f'target triple = "{target}"\n'+DECLARATIONS+f'''define i64 @consume(ptr %ap) {{
  %small = va_arg ptr %ap, i32
  %wide = va_arg ptr %ap, i64
  %more = va_arg ptr %ap, i32
  %first = sext i32 %small to i64
  %last = zext i32 %more to i64
  %a = add i64 %first, %wide
  %r = add i64 %a, %last
  ret i64 %r
}}
define i64 @read(i32 %named, ...) {{
  %ap = alloca {storage}
  %copy = alloca {storage}
  call void @llvm.va_start.p0(ptr %ap)
  call void @llvm.va_copy.p0(ptr %copy, ptr %ap)
  %a = call i64 @consume(ptr %ap)
  %b = call i64 @consume(ptr %copy)
  call void @llvm.va_end.p0(ptr %copy)
  call void @llvm.va_end.p0(ptr %ap)
  %r = add i64 %a, %b
  ret i64 %r
}}
define i64 @f(i64 %x) {{
  %r = call i64 (i32, ...) @read(i32 0, i8 signext -3, i64 %x, i32 11)
  ret i64 %r
}}'''
    with font(tmp_path,source,function='f',limits=Limits(max_memory_bytes=96)) as machine:
        assert machine.invoke(19)==54


@pytest.mark.parametrize('carrier,value,data',[
    ('i128','18446744073709551637','  %low = trunc i128 %wide to i32\n'
     '  %shift = lshr i128 %wide, 64\n  %high = trunc i128 %shift to i32'),
    ('<4 x i32>','<i32 21, i32 0, i32 1, i32 0>',
     '  %low = extractelement <4 x i32> %wide, i32 0\n  %high = extractelement <4 x i32> %wide, i32 2'),
])
def test_hexagon_stack_raw_split_arguments(tmp_path,carrier,value,data):
    source = f'target triple = "{STACK_TARGET}"\n'+DECLARATIONS+f'''define i32 @read(i32 %named, ...) {{
  %ap = alloca ptr
  call void @llvm.va_start.p0(ptr %ap)
  %head = va_arg ptr %ap, i32
  %wide = va_arg ptr %ap, {carrier}
  %tail = va_arg ptr %ap, i32
{data}
  call void @llvm.va_end.p0(ptr %ap)
  %a = add i32 %head, %low
  %b = add i32 %tail, %high
  %r = add i32 %a, %b
  ret i32 %r
}}
define i32 @f(i32 %x) {{
  %r = call i32 (i32, ...) @read(i32 0, i32 %x, {carrier} {value}, i32 33)
  ret i32 %r
}}'''
    with font(tmp_path,source,function='f') as machine:
        assert machine.invoke(7)==62


@pytest.mark.parametrize('words,phase',[(2,4),(3,0)])
def test_hexagon_musl_hidden_result_pointer_consumes_a_register(tmp_path,words,phase):
    result = f'[{words} x i32]'
    source = f'target triple = "{MUSL_TARGET}"\n'+DECLARATIONS+f'''define {result} @read(i32 %named, ...) {{
  %list = alloca {{ ptr, ptr, ptr }}
  call void @llvm.va_start.p0(ptr %list)
  %cursor = load ptr, ptr %list
  %address = ptrtoint ptr %cursor to i32
  %phase = and i32 %address, 7
  %value = va_arg ptr %list, i32
  %combined = add i32 %value, %phase
  %r = insertvalue {result} zeroinitializer, i32 %combined, 0
  call void @llvm.va_end.p0(ptr %list)
  ret {result} %r
}}
define i32 @f(i32 %x) {{
  %r = call {result} (i32, ...) @read(i32 0, i32 %x)
  %value = extractvalue {result} %r, 0
  ret i32 %value
}}'''
    with font(tmp_path,source,function='f',pointer_model='virtual') as machine:
        assert machine.invoke(17)==17+phase


@pytest.mark.parametrize('target',TARGETS)
def test_hexagon_list_backing_storage_expires_on_return(tmp_path,target):
    storage = '{ ptr, ptr, ptr }' if target==MUSL_TARGET else 'ptr'
    source = f'target triple = "{target}"\n'+DECLARATIONS+f'''define ptr @capture(i32 %named, ...) {{
  %ap = alloca {storage}
  call void @llvm.va_start.p0(ptr %ap)
  %cursor = load ptr, ptr %ap
  call void @llvm.va_end.p0(ptr %ap)
  ret ptr %cursor
}}
define i32 @f(i32 %x) {{
  %cursor = call ptr (i32, ...) @capture(i32 0, i32 %x)
  %value = load i32, ptr %cursor
  ret i32 %value
}}'''
    with font(tmp_path,source,function='f') as machine:
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(23)
