# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Variadic cursors for 32-bit SPARC and SPARC V9 ELF."""

import pytest

from test_bits_hints import bitcode
from test_llvm import LLVMError, Limits, compile_ir, font
from test_stack32_variadic_calls import DECLARATIONS, frontend_ir


SPARC32 = 'sparc-unknown-linux-gnu'
SPARCV9 = 'sparcv9-unknown-linux-gnu'
SOLARIS = 'sparcv9-sun-solaris2.11'

CLANG_SOURCE = '''
typedef __builtin_va_list Va;
typedef unsigned U;
typedef struct { U a, b; } Small;
typedef struct { float f; U b; } Mixed;
typedef struct { unsigned long long a, b, c; } Large;
typedef struct { unsigned char a, b, c; } Odd;

__attribute__((noinline)) Large read(Mixed fixed, unsigned long long index, ...) {
    Va ap, copy;
    __builtin_va_start(ap, index);
    __builtin_va_copy(copy, ap);
    int s = __builtin_va_arg(ap, int);
    double d = __builtin_va_arg(ap, double);
    Small small = __builtin_va_arg(ap, Small);
    Mixed mixed = __builtin_va_arg(ap, Mixed);
    Large large = __builtin_va_arg(ap, Large);
    Odd odd = __builtin_va_arg(ap, Odd);
    int repeated = __builtin_va_arg(copy, int);
    __builtin_va_end(ap);
    __builtin_va_end(copy);
    return (Large){large.a + large.b + large.c + index,
                   (unsigned long long)(fixed.f + d + mixed.f) + fixed.b + mixed.b,
                   s + small.a + 3 * small.b + odd.a + 5 * odd.b + 7 * odd.c + repeated};
}

unsigned long long compute(U x, U y) {
    Large result = read((Mixed){3.0f, x}, y, (int)x, 12.0, (Small){y, 19},
                        (Mixed){3.0f, 29}, (Large){31, 37, 39}, (Odd){43, 47, 53});
    return result.a + result.b + result.c;
}
'''


@pytest.mark.parametrize('target',[SPARC32,SPARCV9,SOLARIS])
@pytest.mark.parametrize('level',['0','1'])
def test_clang_sparc_variadic_copies_and_aggregate_slots(tmp_path,target,level):
    source = frontend_ir(tmp_path,CLANG_SOURCE,target,level)
    # LLVM 20 predates this attribute in newer Clang IR.
    source = source.replace('ptr dead_on_return ', 'ptr ')
    assert 'llvm.va_start' in source and 'llvm.va_copy' in source
    if target==SPARC32:
        assert 'sret(' in source and 'byval(' in source
    else:
        assert 'inreg' in source
    with font(tmp_path,bitcode(source) if level=='1' else source,function='compute',
              limits=Limits(max_memory_bytes=768,max_steps=75),optimize=True) as machine:
        assert machine.manifest['byte_order']=='big'
        assert machine.manifest['optimization_skipped']['reason']=='variadic-calls'
        for x,y in ((0,0),(37,52),(0xffffffff,0xfffffffe)):
            assert machine.invoke(x,y)==154+x+y+((2*x+y+706)&0xffffffff)


@pytest.mark.parametrize('target',[SPARC32,SPARCV9])
def test_sparc_va_arg_wide_alignment_and_signed_narrow_slot(tmp_path,target):
    word = 32 if target==SPARC32 else 64
    source = f'target triple = "{target}"\n'+DECLARATIONS+f'''
define {{ i64, i64, i{word}, i{word} }} @read(i32 %named, ...) {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %start = load ptr, ptr %list
  %wide = va_arg ptr %list, i128
  %after = load ptr, ptr %list
  %start_bits = ptrtoint ptr %start to i{word}
  %after_bits = ptrtoint ptr %after to i{word}
  %advance = sub i{word} %after_bits, %start_bits
  %slot = load i{word}, ptr %after, align {word//8}
  %narrow = va_arg ptr %list, i16
  %low_slot_bits = trunc i{word} %slot to i16
  %right_justified = icmp eq i16 %low_slot_bits, %narrow
  %check = select i1 %right_justified, i{word} %slot, i{word} 0
  %high = lshr i128 %wide, 64
  %hi = trunc i128 %high to i64
  %lo = trunc i128 %wide to i64
  %a = insertvalue {{ i64, i64, i{word}, i{word} }} poison, i64 %hi, 0
  %b = insertvalue {{ i64, i64, i{word}, i{word} }} %a, i64 %lo, 1
  %c = insertvalue {{ i64, i64, i{word}, i{word} }} %b, i{word} %advance, 2
  %result = insertvalue {{ i64, i64, i{word}, i{word} }} %c, i{word} %check, 3
  ret {{ i64, i64, i{word}, i{word} }} %result
}}
define {{ i64, i64, i{word}, i{word} }} @compute(i64 %x) {{
  %low = zext i64 %x to i128
  %wide = or i128 %low, 36893488147419103232
  %result = call {{ i64, i64, i{word}, i{word} }} (i32, ...) @read(i32 0, i128 %wide, i16 signext -7)
  ret {{ i64, i64, i{word}, i{word} }} %result
}}
'''
    with font(tmp_path,bitcode(source),function='compute',pointer_model='virtual',
              limits=Limits(max_memory_bytes=64)) as machine:
        advance = 16 if target==SPARC32 else 24
        assert machine.invoke(41)==(2,41,advance,(1<<word)-7)


@pytest.mark.parametrize('target',[SPARC32,SPARCV9])
def test_sparc_byval_copy_is_shared_by_va_copy(tmp_path,target):
    source = f'target triple = "{target}"\n'+DECLARATIONS+'''
%Large = type { i64, i64, i64 }

define i64 @read(ptr %original, ...) {
  %list = alloca ptr
  %copy = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  call void @llvm.va_copy.p0(ptr %copy, ptr %list)
  %argument = va_arg ptr %copy, ptr
  store i64 13, ptr %argument, align 8
  %record = va_arg ptr %list, %Large
  %field = extractvalue %Large %record, 0
  %last = va_arg ptr %list, i32
  %last_wide = zext i32 %last to i64
  %unchanged = load i64, ptr %original, align 8
  %sum = add i64 %field, %unchanged
  %result = add i64 %sum, %last_wide
  ret i64 %result
}

define i64 @compute(i64 %x) {
  %object = alloca %Large, align 8
  %data = insertvalue %Large zeroinitializer, i64 %x, 0
  store %Large %data, ptr %object, align 8
  %result = call i64 (ptr, ...) @read(ptr %object, ptr byval(%Large) align 8 %object, i32 17)
  ret i64 %result
}
'''
    with font(tmp_path,source,function='compute',limits=Limits(max_memory_bytes=96)) as machine:
        assert machine.invoke(41)==71


@pytest.mark.parametrize('fields',[6,7],ids=['register-result','hidden-result'])
def test_sparcv9_hidden_result_changes_wide_vararg_alignment(tmp_path,fields):
    result = f'[{fields} x i64]'
    source = f'target triple = "{SPARCV9}"\n'+DECLARATIONS+f'''
define {result} @read(i32 inreg %a, float inreg %b, ...) {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %before = load ptr, ptr %list
  %wide = va_arg ptr %list, i128
  %after = load ptr, ptr %list
  %before_bits = ptrtoint ptr %before to i64
  %after_bits = ptrtoint ptr %after to i64
  %advance = sub i64 %after_bits, %before_bits
  %lo = trunc i128 %wide to i64
  %sum = add i64 %lo, %advance
  %result = insertvalue {result} zeroinitializer, i64 %sum, 0
  ret {result} %result
}}

define i64 @compute(i64 %x) {{
  %wide = zext i64 %x to i128
  %values = call {result} (i32, float, ...) @read(i32 inreg 0, float inreg 0.0, i128 %wide)
  %result = extractvalue {result} %values, 0
  ret i64 %result
}}
'''
    with font(tmp_path,source,function='compute',pointer_model='virtual',
              limits=Limits(max_memory_bytes=48)) as machine:
        assert machine.invoke(41)==41+(24 if fields==6 else 16)


@pytest.mark.parametrize('target',[SPARC32,SPARCV9])
def test_sparc_contiguous_vector_slot(tmp_path,target):
    word = 32 if target==SPARC32 else 64
    typ = f'<2 x i{word}>'
    source = f'target triple = "{target}"\n'+DECLARATIONS+f'''
define i{word} @read(i32 %leading, ...) {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %value = va_arg ptr %list, {typ}
  %tail = va_arg ptr %list, i{word}
  %first = extractelement {typ} %value, i32 0
  %second = extractelement {typ} %value, i32 1
  %weighted = mul i{word} %second, 3
  %joined = add i{word} %first, %weighted
  %result = add i{word} %joined, %tail
  ret i{word} %result
}}
define i{word} @compute(i{word} %x) {{
  %vector = insertelement {typ} <i{word} 31, i{word} poison>, i{word} %x, i32 1
  %result = call i{word} (i32, ...) @read(i32 0, {typ} %vector, i{word} 11)
  ret i{word} %result
}}
'''
    with font(tmp_path,source,function='compute',limits=Limits(max_memory_bytes=56)) as machine:
        assert machine.invoke(17)==93


def test_sparcv9_inreg_must_match_fixed_signature():
    source = f'target triple = "{SPARCV9}"\n'+DECLARATIONS+'''
define i32 @read(i32 inreg %a, float inreg %b, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %value = va_arg ptr %list, i32
  ret i32 %value
}
define i32 @compute(i32 %x) {
  %result = call i32 (i32, float, ...) @read(i32 inreg 0, float 0.0, i32 %x)
  ret i32 %result
}
'''
    with pytest.raises(LLVMError,match='call/definition signature mismatch'):
        compile_ir(source,function='compute')
