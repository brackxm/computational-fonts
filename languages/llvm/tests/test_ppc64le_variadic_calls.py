# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""PowerPC64 little-endian ELFv2 variadic argument layout."""

import pytest

from test_bits_hints import bitcode
from test_llvm import LLVMError, Limits, WasmTrap, compile_ir, font
from test_stack32_variadic_calls import DECLARATIONS, FRONTEND, frontend_ir


TARGET = 'powerpc64le-unknown-linux-gnu'
TRIPLE = f'target triple = "{TARGET}"\n'


@pytest.mark.parametrize('level',['0','1'])
def test_clang_ppc64le_copies_cursor_and_reads_integer_array(tmp_path,level):
    source = frontend_ir(tmp_path,FRONTEND,TARGET,level)
    call = next(line for line in source.splitlines() if 'call ' in line and '@read_args(' in line)
    assert '[2 x i64]' in call and 'llvm.va_copy' in source
    with font(tmp_path,bitcode(source) if level=='1' else source,function='f',
              pointer_model='virtual',optimize=True,limits=Limits(max_memory_bytes=192)) as machine:
        assert machine.manifest['optimization_skipped']['reason']=='variadic-calls'
        for value in (0,7,0xffffffff):
            assert machine.invoke(value)==((value+31)&0xffffffff)


@pytest.mark.parametrize('level',['0','1'])
def test_clang_ppc64le_packed_arrays_vector_alignment_and_inline_byval(tmp_path,level):
    source = frontend_ir(tmp_path,'''typedef unsigned long U;
typedef unsigned __int128 Wide;
typedef unsigned V4 __attribute__((vector_size(16)));
typedef struct { float a,b,c; } F3;
typedef struct { V4 a,b; } VPair;
typedef struct { U a,b,c,d,e,f,g,h; U *p; } Big;
__attribute__((noinline)) U check(double fixed, F3 named, U guard, ...) {
    __builtin_va_list ap;
    __builtin_va_start(ap, guard);
    U phase = (U)ap & 15;
    VPair vectors = __builtin_va_arg(ap, VPair);
    Wide wide = __builtin_va_arg(ap, Wide);
    F3 floats = __builtin_va_arg(ap, F3);
    Big big = __builtin_va_arg(ap, Big);
    U last = __builtin_va_arg(ap, U);
    __builtin_va_end(ap);
    return (U)fixed + (U)named.c + guard + phase + vectors.a[3] + vectors.b[2]
         + (U)wide + (U)(wide >> 64) + (U)floats.b + big.h + *big.p + last;
}
U f(U value) {
    U local = 9;
    return check(2.0, (F3){1.0f,3.0f,4.0f}, 5, (VPair){{0,1,2,6},{0,1,7,3}},
                 (Wide)value << 64 | 8, (F3){5.0f,11.0f,12.0f}, (Big){1,2,3,4,5,6,7,10,&local}, value);
}
''',TARGET,level)
    call = next(line for line in source.splitlines() if 'call ' in line and '@check(' in line)
    assert '[3 x float]' in call and '[2 x <4 x i32>]' in call and 'byval(%struct.Big)' in call
    with font(tmp_path,bitcode(source) if level=='1' else source,function='f',
              pointer_model='virtual',limits=Limits(max_memory_bytes=640)) as machine:
        for value in (0,7,0xffffffffffffffff):
            assert machine.invoke(value)==((62+2*value)&0xffffffffffffffff)


def test_ppc64le_doubleword_i128_and_extended_scalar_slots(tmp_path):
    source = TRIPLE+DECLARATIONS+'''define i64 @read(double %fixed, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %cursor = load ptr, ptr %list
  %address = ptrtoint ptr %cursor to i64
  %phase = and i64 %address, 15
  %first = load i64, ptr %cursor
  %wide = va_arg ptr %list, i128
  %shift = lshr i128 %wide, 64
  %high = trunc i128 %shift to i64
  %negative = va_arg ptr %list, i64
  %positive = va_arg ptr %list, i64
  %real = va_arg ptr %list, float
  %quantity = fptoui float %real to i64
  call void @llvm.va_end.p0(ptr %list)
  %a = add i64 %first, %high
  %b = add i64 %negative, %positive
  %c = add i64 %phase, %quantity
  %d = add i64 %a, %b
  %result = add i64 %d, %c
  ret i64 %result
}
define i64 @f(i64 %x) {
  %low = zext i64 %x to i128
  %wide = or i128 %low, 18446744073709551616
  %r = call i64 (double, ...) @read(double 2.0, i128 %wide, i8 signext -3, i8 zeroext -3, float 4.0)
  ret i64 %r
}'''
    with font(tmp_path,bitcode(source),function='f',pointer_model='virtual') as machine:
        assert machine.invoke(10)==10+1-3+253+8+4


@pytest.mark.parametrize('words,phase',[(4,8),(5,0)])
def test_ppc64le_implicit_result_pointer_consumes_a_slot(tmp_path,words,phase):
    result = f'[{words} x i64]'
    source = TRIPLE+DECLARATIONS+f'''define {result} @read(i64 %named, ...) {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %cursor = load ptr, ptr %list
  %address = ptrtoint ptr %cursor to i64
  %phase = and i64 %address, 15
  %value = va_arg ptr %list, i64
  %total = add i64 %value, %phase
  %r = insertvalue {result} zeroinitializer, i64 %total, 0
  call void @llvm.va_end.p0(ptr %list)
  ret {result} %r
}}
define i64 @f(i64 %x) {{
  %r = call {result} (i64, ...) @read(i64 11, i64 %x)
  %value = extractvalue {result} %r, 0
  ret i64 %value
}}'''
    with font(tmp_path,source,function='f',pointer_model='virtual') as machine:
        assert machine.invoke(17)==17+phase


@pytest.mark.parametrize('attributes,phase', [('',8), ('"use-soft-float"="true"',0)])
def test_ppc64le_float_result_register_bank_controls_cursor(tmp_path,attributes,phase):
    source = TRIPLE+DECLARATIONS+f'''define [5 x float] @read(i64 %named, ...) {attributes} {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %cursor = load ptr, ptr %list
  %address = ptrtoint ptr %cursor to i64
  %phase = and i64 %address, 15
  %lo = trunc i64 %phase to i32
  %value = bitcast i32 %lo to float
  %result = insertvalue [5 x float] zeroinitializer, float %value, 0
  call void @llvm.va_end.p0(ptr %list)
  ret [5 x float] %result
}}
define i32 @f() {attributes} {{
  %r = call [5 x float] (i64, ...) @read(i64 0)
  %item = extractvalue [5 x float] %r, 0
  %bits = bitcast float %item to i32
  ret i32 %bits
}}'''
    with font(tmp_path,source,function='f',pointer_model='virtual') as machine:
        assert machine.invoke()==phase


@pytest.mark.parametrize('carrier,attributes,error',[
    ('<4 x i32>','"target-features"="-altivec,-vsx"','require Altivec'),
    ('<2 x double>','"target-features"="-vsx"','require VSX'),
    ('[3 x float]','"use-soft-float"="true"','require hard float'),
])
def test_ppc64le_carrier_shapes_require_the_matching_target_features(carrier,attributes,error):
    source = TRIPLE+DECLARATIONS+f'''define i64 @read(i64 %named, ...) {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %cursor = load ptr, ptr %list
  %first = load i64, ptr %cursor
  call void @llvm.va_end.p0(ptr %list)
  ret i64 %first
}}
define i64 @f(i64 %x) {attributes} {{
  %r = call i64 (i64, ...) @read(i64 %x, {carrier} zeroinitializer)
  ret i64 %r
}}'''
    with pytest.raises(LLVMError,match=error):
        compile_ir(source,function='f')


def test_ppc64le_empty_cursor_does_not_supply_a_slot(tmp_path):
    source = TRIPLE+DECLARATIONS+'''define i64 @read(i1 %take, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  br i1 %take, label %consume, label %check
consume:
  %arg = va_arg ptr %list, i64
  ret i64 %arg
check:
  %cursor = load ptr, ptr %list
  %nonnull = icmp ne ptr %cursor, null
  %result = zext i1 %nonnull to i64
  call void @llvm.va_end.p0(ptr %list)
  ret i64 %result
}
define i64 @f(i1 %take) {
  %r = call i64 (i1, ...) @read(i1 %take)
  ret i64 %r
}'''
    with font(tmp_path,source,function='f') as machine:
        assert machine.invoke(0)==1
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(1)
