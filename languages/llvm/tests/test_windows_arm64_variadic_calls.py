# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Run Clang's Windows ARM64 variadic argument accesses in HarfBuzz."""

import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_llvm import LLVMError, Limits, compile_ir, font
from test_variadic_calls import LIST_INTRINSICS


TRIPLE = 'aarch64-pc-windows-msvc'
PROGRAM = r'''
#define noinline __attribute__((noinline))
typedef long long I;
typedef struct { float a,b,c; } HFA;
typedef struct { I a,b; } Pair;
typedef struct { I words[3]; } Large;
typedef struct { double a,b,c; } LargeF;

noinline static I registers(double d, float f, I fixed, ...) {
    __builtin_va_list list, copy;
    __builtin_va_start(list, fixed);
    I residue = (unsigned long long)list & 15;
    I first = __builtin_va_arg(list, I);
    __builtin_va_copy(copy, list);
    double real = __builtin_va_arg(list, double);
    int third = __builtin_va_arg(list, int);
    I *p = __builtin_va_arg(list, I *);
    double repeated = __builtin_va_arg(copy, double);
    __builtin_va_end(copy);
    __builtin_va_end(list);
    return (I)(d+f+real+repeated)+fixed+first+third+*p+residue;
}

I compute_registers(I x, I y) {
    return registers(1.25, 2.75f, x, y, 4.5, (int)x, &y);
}

noinline static I aggregates(I fixed, double d, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, d);
    HFA hfa = __builtin_va_arg(list, HFA);
    Pair pair = __builtin_va_arg(list, Pair);
    unsigned __int128 wide = __builtin_va_arg(list, unsigned __int128);
    Large large = __builtin_va_arg(list, Large);
    int last = __builtin_va_arg(list, int);
    LargeF floats = __builtin_va_arg(list, LargeF);
    __builtin_va_end(list);
    return fixed+(I)d+(I)hfa.c+pair.a+2*pair.b+(unsigned int)(wide>>64)
           +(unsigned int)wide+large.words[2]+last+(I)floats.b;
}

I compute_aggregates(I x, I y) {
    unsigned __int128 wide = ((unsigned __int128)(unsigned int)x << 64) | (unsigned int)y;
    return aggregates(3, 4., (HFA){1,2,5}, (Pair){x,y}, wide, (Large){{1,2,x}}, 7, (LargeF){1,6,3});
}

noinline static I spills(I a, I b, I c, I d, I e, I f, I g, I h, double named, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, named);
    I residue = (unsigned long long)list & 15;
    I first = __builtin_va_arg(list, I);
    unsigned __int128 wide = __builtin_va_arg(list, unsigned __int128);
    double real = __builtin_va_arg(list, double);
    I *tail = __builtin_va_arg(list, I *);
    __builtin_va_end(list);
    return a+b+c+d+e+f+g+h+(I)(named+real)+residue+first+(unsigned int)(wide>>64)+*tail;
}

I compute_spills(I x, I y) {
    return spills(1,2,3,4,5,6,7,8, 2.25, y, (unsigned __int128)(unsigned int)x << 64, 4.75, &x);
}

noinline static Large make_result(I fixed, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, fixed);
    I residue = (unsigned long long)list & 15;
    I first = __builtin_va_arg(list, I);
    I second = __builtin_va_arg(list, I);
    __builtin_va_end(list);
    return (Large){{fixed+residue, first, second}};
}

I compute_sret(I x, I y) {
    Large result = make_result(5, x, y);
    return result.words[0]+3*result.words[1]+result.words[2];
}
'''

CPP_PROGRAM = r'''
#define noinline __attribute__((noinline))
using I = long long;
struct Large {
    I a, b, c;
    Large(I x, I y, I z) : a(x), b(y), c(z) {}
};
struct Object {
    I field;
    noinline Large method(I fixed, ...);
};

noinline static Large free_function(I fixed, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, fixed);
    I residue = (unsigned long long)list & 15;
    I first = __builtin_va_arg(list, I);
    I second = __builtin_va_arg(list, I);
    __builtin_va_end(list);
    return Large(fixed+residue, first, second);
}

Large Object::method(I fixed, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, fixed);
    I residue = (unsigned long long)list & 15;
    I first = __builtin_va_arg(list, I);
    I second = __builtin_va_arg(list, I);
    __builtin_va_end(list);
    return Large(field+fixed+residue, first, second);
}

extern "C" I compute_cpp_sret(I x, I y) {
    Object object{7};
    Large a = free_function(5, x, y);
    Large b = object.method(3, y, x);
    return a.a+2*a.b+a.c + b.a+4*b.b+b.c;
}
'''


def clang_ir(source, level, triple, language='c'):
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    ir = subprocess.run(
        [compiler, '-target', triple, f'-O{level}', '-x', language, '-', '-S', '-emit-llvm', '-o', '-'],
        input=source, text=True, capture_output=True, check=True,
    ).stdout
    # LLVM 20 predates this lifetime attribute on caller-owned copies.
    return ir.replace('ptr dead_on_return ', 'ptr ')


@pytest.fixture(scope='module', params=[(TRIPLE, 0, False), (TRIPLE, 1, True),
                                       ('aarch64-w64-windows-gnu', 1, False)])
def windows_ir(request):
    triple,level,binary = request.param
    source = clang_ir(PROGRAM,level,triple)
    return bitcode(source) if binary else source


@pytest.mark.parametrize('family,expected', [
    ('registers', lambda x,y: 21+2*x+2*y),
    ('aggregates', lambda x,y: 25+2*x+2*y+(x&0xffffffff)+(y&0xffffffff)),
    ('spills', lambda x,y: 51+x+y+(x&0xffffffff)),
    ('sret', lambda x,y: 13+3*x+y),
])
def test_clang_windows_arm64_va_list(windows_ir, family, expected, tmp_path):
    with font(tmp_path, windows_ir, function=f'compute_{family}', pointer_model='virtual',
              limits=Limits(max_steps=48,max_memory_bytes=512), optimize=True) as machine:
        assert machine.manifest['optimization_skipped']['reason'] == 'variadic-calls'
        mask = (1<<64)-1
        for x,y in ((0,0), (11,23), (-17,9), (37,-3)):
            assert machine.invoke(x&mask,y&mask) == expected(x,y)&mask


@pytest.mark.parametrize('level', [0, 1])
def test_msvc_cpp_sret_uses_integer_slots(level, tmp_path):
    source = clang_ir(CPP_PROGRAM,level,TRIPLE,'c++')
    assert 'inreg ' in source and 'sret(%struct.Large)' in source
    with font(tmp_path, bitcode(source), function='compute_cpp_sret', pointer_model='virtual',
              limits=Limits(max_steps=48,max_memory_bytes=512)) as machine:
        assert machine.invoke(11,23) == 23+3*11+5*23


def test_windows_arm64_raw_va_arg_preserves_payloads_and_aligns_wide_values(tmp_path):
    source = f'target triple = "{TRIPLE}"\n' + LIST_INTRINSICS + '''
define { i64, i64, i16, i32 } @take(i64 %a, i64 %b, i64 %c, i64 %d, i64 %e, i64 %f, i64 %g, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %wide = va_arg ptr %list, i128
  %h = va_arg ptr %list, half
  %f32 = va_arg ptr %list, float
  call void @llvm.va_end.p0(ptr %list)
  %lo = trunc i128 %wide to i64
  %shift = lshr i128 %wide, 64
  %hi = trunc i128 %shift to i64
  %hb = bitcast half %h to i16
  %fb = bitcast float %f32 to i32
  %r0 = insertvalue { i64, i64, i16, i32 } poison, i64 %lo, 0
  %r1 = insertvalue { i64, i64, i16, i32 } %r0, i64 %hi, 1
  %r2 = insertvalue { i64, i64, i16, i32 } %r1, i16 %hb, 2
  %r3 = insertvalue { i64, i64, i16, i32 } %r2, i32 %fb, 3
  ret { i64, i64, i16, i32 } %r3
}
define { i64, i64, i16, i32 } @compute(i64 %lo, i64 %hi, i16 %hb, i32 %fb) {
  %low = zext i64 %lo to i128
  %high = zext i64 %hi to i128
  %shift = shl i128 %high, 64
  %wide = or i128 %shift, %low
  %h = bitcast i16 %hb to half
  %f = bitcast i32 %fb to float
  %r = call { i64, i64, i16, i32 } (i64, i64, i64, i64, i64, i64, i64, ...) @take(
    i64 0, i64 1, i64 2, i64 3, i64 4, i64 5, i64 6, i128 %wide, half %h, float %f)
  ret { i64, i64, i16, i32 } %r
}'''
    with font(tmp_path, source, function='compute') as machine:
        assert machine.invoke(11, 1<<63, 0x7c01, 0x80000000) == (11, 1<<63, 0x7c01, 0x80000000)

    with pytest.raises(LLVMError, match='target-specific va_list'):
        compile_ir(source.replace(TRIPLE, 'arm64ec-pc-windows-msvc'), function='compute')


def test_windows_arm64_variadic_byval_occupies_inline_stack_storage(tmp_path):
    source = f'target triple = "{TRIPLE}"\n' + LIST_INTRINSICS + '''
%record = type { i64, i64, i64 }
define i64 @take(i64 %a, i64 %b, i64 %c, i64 %d, i64 %e, i64 %f, i64 %g, i64 %h, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %cursor = load ptr, ptr %list
  %third = getelementptr inbounds %record, ptr %cursor, i32 0, i32 2
  %value = load i64, ptr %third
  %next = getelementptr inbounds i8, ptr %cursor, i64 24
  %tail = load i64, ptr %next
  call void @llvm.va_end.p0(ptr %list)
  %r = add i64 %value, %tail
  ret i64 %r
}
define i64 @compute(i64 %value, i64 %tail) {
  %copy = alloca %record
  %data = insertvalue %record { i64 2, i64 3, i64 5 }, i64 %value, 2
  store %record %data, ptr %copy
  %r = call i64 (i64, i64, i64, i64, i64, i64, i64, i64, ...) @take(
    i64 0, i64 1, i64 2, i64 3, i64 4, i64 5, i64 6, i64 7,
    ptr byval(%record) align 8 %copy, i64 %tail)
  ret i64 %r
}'''
    with font(tmp_path, bitcode(source), function='compute') as machine:
        assert machine.invoke(41, 19) == 60


def test_windows_arm64_integer_carrier_spills_as_a_group(tmp_path):
    source = f'target triple = "{TRIPLE}"\n' + LIST_INTRINSICS + '''
define i64 @take(i64 %a, i64 %b, i64 %c, i64 %d, i64 %e, i64 %f, i64 %g, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %cursor = load ptr, ptr %list
  %stack = getelementptr inbounds i8, ptr %cursor, i64 8
  %low = load i64, ptr %stack
  %next = getelementptr inbounds i64, ptr %stack, i64 1
  %high = load i64, ptr %next
  %end = getelementptr inbounds i64, ptr %stack, i64 2
  %tail = load i64, ptr %end
  call void @llvm.va_end.p0(ptr %list)
  %sum = add i64 %low, %high
  %result = add i64 %sum, %tail
  ret i64 %result
}
define i64 @compute(i64 %x, i64 %y) {
  %first = insertvalue [2 x i64] poison, i64 %x, 0
  %pair = insertvalue [2 x i64] %first, i64 %y, 1
  %r = call i64 (i64, i64, i64, i64, i64, i64, i64, ...) @take(
    i64 0, i64 1, i64 2, i64 3, i64 4, i64 5, i64 6, [2 x i64] %pair, i64 11)
  ret i64 %r
}'''
    with font(tmp_path, source, function='compute') as machine:
        assert machine.invoke(7, 29) == 47


def test_windows_arm64_call_must_match_sret_register(tmp_path):
    source = f'target triple = "{TRIPLE}"\n' + '''
define void @result(ptr inreg sret(i64) %out) {
  store i64 73, ptr %out
  ret void
}
define i64 @compute() {
  %out = alloca i64
  call void @result(ptr sret(i64) %out)
  %r = load i64, ptr %out
  ret i64 %r
}'''
    with pytest.raises(LLVMError, match='call/definition signature mismatch'):
        compile_ir(source, function='compute')
    with font(tmp_path, source.replace('call void @result(ptr sret', 'call void @result(ptr inreg sret'),
              function='compute') as machine:
        assert machine.invoke() == 73
