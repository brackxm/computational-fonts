# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""PowerPC32 SVR4 variadic register-save banks and overflow arguments."""

import pytest

from test_bits_hints import bitcode
from test_llvm import Limits, font
from test_stack32_variadic_calls import DECLARATIONS, frontend_ir


TARGETS = ('powerpc-unknown-linux-gnu','powerpcle-unknown-linux-gnu')
CLANG_SOURCE = '''
typedef __builtin_va_list Va;
typedef unsigned U;
typedef unsigned long long W;
typedef struct { U first, second; } Pair;

#ifdef SPILL
#define FIXED_ARGS U a1, U a2, U a3, U a4, U a5, U a6, \\
    double d1, double d2, double d3, double d4, double d5, double d6, double d7,
#define FIXED_VALUES 0, 0, 0, 0, 0, 0, 1., 2., 3., 4., 5., 6., 7.,
#else
#define FIXED_ARGS
#define FIXED_VALUES
#endif

__attribute__((noinline)) W read(FIXED_ARGS U tag, double fixed, ...) {
    Va ap, copy;
    __builtin_va_start(ap, fixed);
    __builtin_va_copy(copy, ap);
    U a = __builtin_va_arg(ap, U);
    W b = __builtin_va_arg(ap, W);
    double c = __builtin_va_arg(ap, double);
    Pair d = __builtin_va_arg(ap, Pair);
    U *e = __builtin_va_arg(ap, U *);
    U repeated = __builtin_va_arg(copy, U);
    __builtin_va_end(copy);
    __builtin_va_end(ap);
    return tag + (W)fixed + a + b + (W)c + d.first + 3 * d.second + *e + repeated;
}

W compute(U a, U b) {
    return read(FIXED_VALUES 5, 3.0, a, ((W)a << 32) | b, 12.0, (Pair){37, 47}, &b);
}
'''


@pytest.mark.parametrize('target,float_abi',[
    (target,mode) for target in TARGETS for mode in ('hard','soft')
]+[(TARGETS[0],'spe')])
@pytest.mark.parametrize('spill',[False,True],ids=['registers','overflow'])
def test_clang_ppc32_variadic_banks_and_stack(tmp_path,target,float_abi,spill):
    flags = ('-mcpu=e500','-mspe') if float_abi=='spe' else (f'-m{float_abi}-float',)
    if spill: flags += ('-DSPILL',)
    source = frontend_ir(tmp_path,CLANG_SOURCE,target,'1' if spill else '0',flags=flags)
    assert '%struct.__va_list_tag = type { i8, i8, i16, ptr, ptr }' in source
    assert 'byval(' in source and 'llvm.va_copy' in source
    with font(tmp_path,bitcode(source) if spill else source,function='compute',pointer_model='virtual',
              limits=Limits(max_memory_bytes=640,max_steps=88),optimize=True) as machine:
        assert machine.manifest.get('byte_order','little')==('big' if target==TARGETS[0] else 'little')
        assert machine.manifest['optimization_skipped']['reason']=='variadic-calls'
        for x,y in ((0,0),(37,52),(0xffffffff,0xfffffffe)):
            assert machine.invoke(x,y)==(((x<<32)+2*x+2*y+198)&((1<<64)-1))


@pytest.mark.parametrize('target',TARGETS)
@pytest.mark.parametrize('width',[65,128])
@pytest.mark.parametrize('named',[6,7],ids=['split-between-banks','entirely-on-stack'])
def test_ppc32_wide_argument_with_misaligned_overflow(tmp_path,target,width,named):
    types = ['i32']*named+['double']*8+['float']
    parameters = ', '.join(f'{typ} %fixed{i}' for i,typ in enumerate(types))
    arguments = ', '.join(f'{typ} zeroinitializer' for typ in types)
    source = f'target triple = "{target}"\n'+DECLARATIONS+f'''
define {{ i64, i64, i32, i32 }} @read({parameters}, ...) {{
  %list = alloca {{ i8, i8, i16, ptr, ptr }}, align 4
  call void @llvm.va_start.p0(ptr %list)
  %field = getelementptr {{ i8, i8, i16, ptr, ptr }}, ptr %list, i32 0, i32 3
  %before = load ptr, ptr %field, align 4
  %wide = va_arg ptr %list, i{width}
  %after = load ptr, ptr %field, align 4
  %previous_address = ptrtoint ptr %before to i32
  %next_address = ptrtoint ptr %after to i32
  %advance = sub i32 %next_address, %previous_address
  %slot = load i32, ptr %after, align 4
  %narrow = va_arg ptr %list, i16
  %extended = sext i16 %narrow to i32
  %valid = icmp eq i32 %extended, %slot
  %checked = select i1 %valid, i32 %extended, i32 0
  %high = lshr i{width} %wide, 64
  %hi = trunc i{width} %high to i64
  %lo = trunc i{width} %wide to i64
  %r0 = insertvalue {{ i64, i64, i32, i32 }} poison, i64 %lo, 0
  %r1 = insertvalue {{ i64, i64, i32, i32 }} %r0, i64 %hi, 1
  %r2 = insertvalue {{ i64, i64, i32, i32 }} %r1, i32 %advance, 2
  %result = insertvalue {{ i64, i64, i32, i32 }} %r2, i32 %checked, 3
  ret {{ i64, i64, i32, i32 }} %result
}}
define {{ i64, i64, i32, i32 }} @compute(i64 %x) {{
  %low = zext i64 %x to i{width}
  %wide = or i{width} %low, {1<<(width-1)}
  %result = call {{ i64, i64, i32, i32 }} ({', '.join(types)}, ...) @read(
      {arguments}, i{width} %wide, i16 signext -9)
  ret {{ i64, i64, i32, i32 }} %result
}}
'''
    with font(tmp_path,bitcode(source),function='compute',pointer_model='virtual',
              limits=Limits(max_memory_bytes=100)) as machine:
        stack_size = ((width+31)//32)*4
        advance = stack_size-8 if named==6 else stack_size+4
        assert machine.invoke(0x123456789abcdef0)==(0x123456789abcdef0,1<<(width-65),advance,0xfffffff7)


@pytest.mark.parametrize('target',TARGETS)
def test_ppc32_f32_saved_as_double_and_spilled_as_float(tmp_path,target):
    fixed = ', '.join(['double']*7)
    parameters = ', '.join(f'double %fixed{i}' for i in range(7))
    arguments = ', '.join(['double 0.0']*7)
    source = f'target triple = "{target}"\n'+DECLARATIONS+f'''
define {{ i32, i32, i64 }} @read({parameters}, ...) {{
  %list = alloca {{ i8, i8, i16, ptr, ptr }}, align 4
  call void @llvm.va_start.p0(ptr %list)
  %field = getelementptr {{ i8, i8, i16, ptr, ptr }}, ptr %list, i32 0, i32 4
  %save = load ptr, ptr %field, align 4
  %slot = getelementptr i8, ptr %save, i32 88
  %saved = load i64, ptr %slot, align 8
  %first = va_arg ptr %list, float
  %second = va_arg ptr %list, float
  %hi = bitcast float %first to i32
  %lo = bitcast float %second to i32
  %r0 = insertvalue {{ i32, i32, i64 }} poison, i32 %hi, 0
  %r1 = insertvalue {{ i32, i32, i64 }} %r0, i32 %lo, 1
  %result = insertvalue {{ i32, i32, i64 }} %r1, i64 %saved, 2
  ret {{ i32, i32, i64 }} %result
}}
define {{ i32, i32, i64 }} @compute(i32 %a, i32 %b) {{
  %x = bitcast i32 %a to float
  %y = bitcast i32 %b to float
  %result = call {{ i32, i32, i64 }} ({fixed}, ...) @read({arguments}, float %x, float %y)
  ret {{ i32, i32, i64 }} %result
}}
'''
    with font(tmp_path,source,function='compute',limits=Limits(max_memory_bytes=124)) as machine:
        for bits,encoded in ((0x3fc00000,0x3ff8000000000000),(0x80000000,0x8000000000000000),
                             (1,0x36a0000000000000),(0xff801321,0xfff0000000000000+(0x1321<<29))):
            assert machine.invoke(bits,0x7fc00123)==(bits,0x7fc00123,encoded)


@pytest.mark.parametrize('target',TARGETS)
def test_ppc32_altivec_argument_aligns_overflow(tmp_path,target):
    fixed = ', '.join(['i32']*9)
    parameters = ', '.join(f'i32 %fixed{i}' for i in range(9))
    arguments = ', '.join(['i32 0']*9)
    source = f'target triple = "{target}"\n'+DECLARATIONS+f'''
define {{ i32, i32, i32 }} @read({parameters}, ...) #0 {{
  %list = alloca {{ i8, i8, i16, ptr, ptr }}, align 4
  call void @llvm.va_start.p0(ptr %list)
  %field = getelementptr {{ i8, i8, i16, ptr, ptr }}, ptr %list, i32 0, i32 3
  %before = load ptr, ptr %field, align 4
  %vector = va_arg ptr %list, <4 x i32>
  %after = load ptr, ptr %field, align 4
  %start_address = ptrtoint ptr %before to i32
  %next_address = ptrtoint ptr %after to i32
  %distance = sub i32 %next_address, %start_address
  %lane = extractelement <4 x i32> %vector, i32 2
  %tail = va_arg ptr %list, i32
  %r0 = insertvalue {{ i32, i32, i32 }} poison, i32 %lane, 0
  %r1 = insertvalue {{ i32, i32, i32 }} %r0, i32 %tail, 1
  %result = insertvalue {{ i32, i32, i32 }} %r1, i32 %distance, 2
  ret {{ i32, i32, i32 }} %result
}}
define {{ i32, i32, i32 }} @compute(i32 %x) #0 {{
  %vector = insertelement <4 x i32> <i32 11, i32 13, i32 poison, i32 19>, i32 %x, i32 2
  %result = call {{ i32, i32, i32 }} ({fixed}, ...) @read({arguments}, <4 x i32> %vector, i32 29)
  ret {{ i32, i32, i32 }} %result
}}
attributes #0 = {{ "target-features"="+altivec,+hard-float" }}
'''
    with font(tmp_path,bitcode(source),function='compute',pointer_model='virtual',
              limits=Limits(max_memory_bytes=56)) as machine:
        assert machine.invoke(17)==(17,29,20)


@pytest.mark.parametrize('target',TARGETS)
@pytest.mark.parametrize('words',[8,9],ids=['direct-result','hidden-result-pointer'])
@pytest.mark.parametrize('element',['i32','<4 x i32>'],ids=['gpr','vector'])
def test_ppc32_initial_gpr_accounts_for_hidden_result(tmp_path,target,words,element):
    result = f'[{words} x {element}]'
    source = f'target triple = "{target}"\n'+DECLARATIONS+f'''
define {result} @read(ptr %output, ...) #0 {{
  %list = alloca {{ i8, i8, i16, ptr, ptr }}, align 4
  call void @llvm.va_start.p0(ptr %list)
  %count = load i8, ptr %list, align 1
  %phase = zext i8 %count to i32
  %bits = shl i32 %phase, 16
  %arg = va_arg ptr %list, i32
  %packed = or i32 %bits, %arg
  store i32 %packed, ptr %output, align 4
  ret {result} zeroinitializer
}}
define i32 @compute(i32 %x) #0 {{
  %output = alloca i32, align 4
  %values = call {result} (ptr, ...) @read(ptr %output, i32 %x)
  %result = load i32, ptr %output, align 4
  ret i32 %result
}}
attributes #0 = {{ "target-features"="+altivec,+hard-float" }}
'''
    with font(tmp_path,source,function='compute',limits=Limits(max_memory_bytes=40)) as machine:
        phase = 1 if words==8 else 2
        assert machine.invoke(123)==(phase<<16)|123
