# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""SystemZ ELF variadic calls through the GPR/FPR save area and stack."""

import pytest

from test_bits_hints import bitcode
from test_llvm import Limits, font
from test_stack32_variadic_calls import DECLARATIONS, frontend_ir


TARGET = 's390x-unknown-linux-gnu'
TRIPLE = f'target triple = "{TARGET}"\n'

CLANG_SOURCE = '''typedef __builtin_va_list Va;
typedef unsigned long U;
typedef unsigned __int128 Wide;
typedef struct { unsigned short a,b; } Small;
typedef struct { float value; } Single;
typedef struct { U first,second; } Pair;
#ifdef VECTORS
typedef unsigned V2 __attribute__((vector_size(8)));
typedef unsigned V4 __attribute__((vector_size(16)));
#endif

#ifdef SPILL
#define FIXED_ARGS unsigned r1, unsigned r2, unsigned r3, unsigned r4, \\
    double f1, double f2, double f3, double f4,
#define FIXED_VALUES 0, 0, 0, 0, 1., 2., 3., 4.,
#else
#define FIXED_ARGS
#define FIXED_VALUES
#endif

__attribute__((noinline)) Pair read(FIXED_ARGS unsigned named,double fixed, ...) {
    Va ap, copy;
    __builtin_va_start(ap, fixed);
    __builtin_va_copy(copy, ap);
    unsigned scalar = __builtin_va_arg(ap, unsigned);
    Small small = __builtin_va_arg(ap, Small);
    Single single = __builtin_va_arg(ap, Single);
    Wide wide = __builtin_va_arg(ap, Wide);
    Pair pair = __builtin_va_arg(ap, Pair);
    U sum = named + (U)fixed + scalar + small.a + 3 * small.b + (U)single.value
        + (U)wide + 5 * (U)(wide >> 64) + pair.first + 7 * pair.second;
#ifdef VECTORS
    V2 short_vector = __builtin_va_arg(ap, V2);
    V4 long_vector = __builtin_va_arg(ap, V4);
    sum += short_vector[1] + 11 * long_vector[2];
#endif
    unsigned *last = __builtin_va_arg(ap, unsigned *);
    unsigned repeated = __builtin_va_arg(copy, unsigned);
    __builtin_va_end(copy);
    __builtin_va_end(ap);
    return (Pair){sum, *last + repeated};
}

U compute(unsigned x,unsigned y) {
    Pair result = read(FIXED_VALUES 5, 2.5, x, (Small){3,7}, (Single){11.5f},
        ((Wide)x << 64) | y, (Pair){13,17},
#ifdef VECTORS
        (V2){23,29}, (V4){31,37,41,43},
#endif
        &y);
    return result.first + result.second;
}
'''


@pytest.mark.parametrize('soft_float',[False,True],ids=['hard-float-vector','soft-float'])
@pytest.mark.parametrize('spill',[False,True],ids=['registers','spills'])
def test_clang_systemz_variadic_register_banks_and_spills(tmp_path,soft_float,spill):
    flags = ('-msoft-float',) if soft_float else ('-march=z13','-DVECTORS')
    if spill: flags += ('-DSPILL',)
    source = frontend_ir(tmp_path,CLANG_SOURCE,TARGET,'1' if spill else '0',flags=flags)
    # The bundled LLVM 20 reader predates this Clang call-site attribute.
    source = source.replace('ptr dead_on_return ', 'ptr ')
    assert '%struct.__va_list_tag = type { i64, i64, ptr, ptr }' in source
    assert 'sret(' in source
    with font(tmp_path,bitcode(source) if spill else source,function='compute',
              limits=Limits(max_memory_bytes=768,max_steps=72),optimize=True) as machine:
        assert machine.manifest['byte_order']=='big'
        assert machine.manifest['optimization_skipped']['reason']=='variadic-calls'
        constant = 5+2+3+3*7+11+13+7*17+(0 if soft_float else 29+11*41)
        for x,y in ((0,0),(37,52),(0xffffffff,0xfffffffe)):
            assert machine.invoke(x,y)==constant+6*x+y+((x+y)&0xffffffff)


@pytest.mark.parametrize('spill',[False,True],ids=['registers','spills'])
def test_systemz_indirect_wide_integer_and_byval_copy(tmp_path,spill):
    padding = 'i64, i64, i64, i64, ' if spill else ''
    parameters = 'i64 %a, i64 %b, i64 %c, i64 %d, ' if spill else ''
    arguments = 'i64 0, i64 0, i64 0, i64 0, ' if spill else ''
    result = '{ i64, i64, i64, i64 }'
    source = TRIPLE+DECLARATIONS+f'''
%Record = type {{ i64, i64 }}
define {result} @read({parameters}ptr %original, ...) {{
  %list = alloca {{ i64, i64, ptr, ptr }}, align 8
  %copy = alloca {{ i64, i64, ptr, ptr }}, align 8
  call void @llvm.va_start.p0(ptr %list)
  call void @llvm.va_copy.p0(ptr %copy, ptr %list)
  %address = va_arg ptr %copy, ptr
  %carrier = load i128, ptr %address, align 8
  %upper = lshr i128 %carrier, 64
  %high = trunc i128 %upper to i64
  %wide = va_arg ptr %list, i65
  %low = trunc i65 %wide to i64
  %private = va_arg ptr %copy, ptr
  store i64 43, ptr %private, align 8
  %record = va_arg ptr %list, %Record
  %field = extractvalue %Record %record, 0
  %unchanged = load i64, ptr %original, align 8
  %separate = add i64 %field, %unchanged
  %tail = va_arg ptr %list, i64
  %r0 = insertvalue {result} poison, i64 %high, 0
  %r1 = insertvalue {result} %r0, i64 %low, 1
  %r2 = insertvalue {result} %r1, i64 %separate, 2
  %r3 = insertvalue {result} %r2, i64 %tail, 3
  ret {result} %r3
}}
define {result} @compute(i64 %value) {{
  %object = alloca %Record, align 8
  store %Record {{ i64 17, i64 5 }}, ptr %object, align 8
  %low = zext i64 %value to i65
  %wide = or i65 %low, 18446744073709551616
  %r = call {result} ({padding}ptr, ...) @read(
      {arguments}ptr %object, i65 %wide, ptr byval(%Record) align 8 %object, i64 %value)
  ret {result} %r
}}'''
    with font(tmp_path,bitcode(source),function='compute',limits=Limits(max_memory_bytes=240)) as machine:
        assert machine.invoke(31)==(1,31,60,31)


def test_systemz_half_slot_bytes_at_fpr_boundary(tmp_path):
    source = TRIPLE+DECLARATIONS+'''
define i32 @read(i64 %named, double %a, double %b, double %c, ...) #0 {
  %list = alloca { i64, i64, ptr, ptr }, align 8
  call void @llvm.va_start.p0(ptr %list)
  %save_field = getelementptr { i64, i64, ptr, ptr }, ptr %list, i32 0, i32 3
  %stack_field = getelementptr { i64, i64, ptr, ptr }, ptr %list, i32 0, i32 2
  %save = load ptr, ptr %save_field, align 8
  %stack = load ptr, ptr %stack_field, align 8
  %saved_slot = getelementptr i8, ptr %save, i64 152
  %spilled_slot = getelementptr i8, ptr %stack, i64 6
  %hi = load i16, ptr %saved_slot, align 2
  %lo = load i16, ptr %spilled_slot, align 2
  %record = va_arg ptr %list, { half }
  %first = extractvalue { half } %record, 0
  %second = va_arg ptr %list, half
  %first_bits = bitcast half %first to i16
  %second_bits = bitcast half %second to i16
  %match_hi = icmp eq i16 %first_bits, %hi
  %match_lo = icmp eq i16 %second_bits, %lo
  %ok = and i1 %match_hi, %match_lo
  %upper = zext i16 %hi to i32
  %shifted = shl i32 %upper, 16
  %lower = zext i16 %lo to i32
  %joined = or i32 %shifted, %lower
  %result = select i1 %ok, i32 %joined, i32 0
  ret i32 %result
}
define i32 @compute(i16 %a, i16 %b) #0 {
  %x = bitcast i16 %a to half
  %y = bitcast i16 %b to half
  %result = call i32 (i64, double, double, double, ...) @read(i64 0, double 0.0, double 0.0, double 0.0,
                                                            half %x, half %y)
  ret i32 %result
}
attributes #0 = { "target-cpu"="z17" }
'''
    with font(tmp_path,source,function='compute',limits=Limits(max_memory_bytes=256)) as machine:
        assert machine.invoke(0x7c01,0xbc00)==0x7c01bc00


def test_systemz_implicit_wide_result_uses_first_gpr(tmp_path):
    source = TRIPLE+DECLARATIONS+'''
define i128 @read(i64 %named, ...) {
  %list = alloca { i64, i64, ptr, ptr }, align 8
  call void @llvm.va_start.p0(ptr %list)
  %count = load i64, ptr %list, align 8
  %count_wide = zext i64 %count to i128
  %high = shl i128 %count_wide, 64
  %value = va_arg ptr %list, i128
  %result = or i128 %value, %high
  ret i128 %result
}
define i128 @compute(i64 %x) {
  %wide = zext i64 %x to i128
  %result = call i128 (i64, ...) @read(i64 0, i128 %wide)
  ret i128 %result
}'''
    with font(tmp_path,bitcode(source),function='compute',limits=Limits(max_memory_bytes=112)) as machine:
        assert machine.invoke(23)==(23,2)


def test_systemz_named_vector_spill_and_unnamed_stack_vectors(tmp_path):
    types = ['i64']*6+['<4 x i32>']*9
    parameters = ', '.join(f'{typ} %fixed{i}' for i,typ in enumerate(types))
    arguments = ', '.join(f'{typ} zeroinitializer' for typ in types)
    source = TRIPLE+DECLARATIONS+f'''
define i64 @read({parameters}, ...) #0 {{
  %list = alloca {{ i64, i64, ptr, ptr }}, align 8
  call void @llvm.va_start.p0(ptr %list)
  %field = getelementptr {{ i64, i64, ptr, ptr }}, ptr %list, i32 0, i32 2
  %stack = load ptr, ptr %field, align 8
  %address = ptrtoint ptr %stack to i64
  %named_stack_bytes = and i64 %address, 31
  %large = va_arg ptr %list, <4 x i32>
  %small = va_arg ptr %list, <2 x i32>
  %tail = va_arg ptr %list, i64
  %first = extractelement <4 x i32> %large, i32 2
  %second = extractelement <2 x i32> %small, i32 1
  %a = zext i32 %first to i64
  %b = zext i32 %second to i64
  %sum = add i64 %a, %b
  %next = add i64 %sum, %tail
  %result = add i64 %next, %named_stack_bytes
  ret i64 %result
}}
define i64 @compute(i32 %x) #0 {{
  %vector = insertelement <4 x i32> <i32 2, i32 3, i32 poison, i32 7>, i32 %x, i32 2
  %result = call i64 ({', '.join(types)}, ...) @read({arguments},
      <4 x i32> %vector, <2 x i32> <i32 13, i32 17>, i64 29)
  ret i64 %result
}}
attributes #0 = {{ "target-cpu"="z13" }}
'''
    with font(tmp_path,bitcode(source),function='compute',pointer_model='virtual',
              limits=Limits(max_memory_bytes=112)) as machine:
        assert machine.invoke(19)==19+17+29+24


def test_systemz_split_named_vector_and_wide_stack_argument(tmp_path):
    types = ['<2 x i64>']*7+['<4 x i64>']
    parameters = ', '.join(f'{typ} %fixed{i}' for i,typ in enumerate(types))
    arguments = ', '.join(f'{typ} zeroinitializer' for typ in types)
    source = TRIPLE+DECLARATIONS+f'''
define <4 x i64> @read({parameters}, ...) #0 {{
  %list = alloca {{ i64, i64, ptr, ptr }}, align 8
  call void @llvm.va_start.p0(ptr %list)
  %gp = load i64, ptr %list, align 8
  %field = getelementptr {{ i64, i64, ptr, ptr }}, ptr %list, i32 0, i32 2
  %stack = load ptr, ptr %field, align 8
  %address = ptrtoint ptr %stack to i64
  %named_stack_bytes = and i64 %address, 31
  %wide = va_arg ptr %list, <4 x i64>
  %stack_tail = va_arg ptr %list, <2 x i64>
  %tail = va_arg ptr %list, i64
  %stack_lane = extractelement <2 x i64> %stack_tail, i32 1
  %tail_sum = add i64 %tail, %stack_lane
  %r0 = insertelement <4 x i64> %wide, i64 %named_stack_bytes, i32 1
  %sum = add i64 %tail_sum, %gp
  %result = insertelement <4 x i64> %r0, i64 %sum, i32 2
  ret <4 x i64> %result
}}
define <4 x i64> @compute(i64 %x) #0 {{
  %vector = insertelement <4 x i64> <i64 poison, i64 3, i64 5, i64 7>, i64 %x, i32 0
  %result = call <4 x i64> ({', '.join(types)}, ...) @read({arguments},
      <4 x i64> %vector, <2 x i64> <i64 11, i64 13>, i64 29)
  ret <4 x i64> %result
}}
attributes #0 = {{ "target-cpu"="z13" }}
'''
    with font(tmp_path,bitcode(source),function='compute',pointer_model='virtual',
              limits=Limits(max_memory_bytes=120)) as machine:
        assert machine.invoke(255)==(255,16,42,7)
