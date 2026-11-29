# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0

"""MXCSR denormal controls for x86 precision changes and conversions."""

import pytest

from test_bits_hints import bitcode
from test_llvm import LLVMError, compile_ir, evaluate
from test_x86_mxcsr import GNU_X86, MXCSR


MODES = (0x1f80, 0x1fc0, 0x9f80, 0x9fc0)
FLOAT_TYPES = {32: 'float', 64: 'double'}
PAYLOAD_TYPES = {'float': 'i32', 'double': 'i64'}
DYNAMIC = '"denormal-fp-math"="dynamic"'


def conversion_ir(source, destination, instruction, *, declarations='', attributes=DYNAMIC):
    raw_input = PAYLOAD_TYPES[source]
    raw_result = PAYLOAD_TYPES.get(destination,destination)
    return GNU_X86 + MXCSR + f'''
    {declarations}
    define {{{raw_result},i32}} @compute(i32 %mode,{raw_input} %bits) {attributes} {{
      %slot = alloca i32,align 4
      store i32 %mode,ptr %slot,align 4
      call void @llvm.x86.sse.ldmxcsr(ptr %slot)
      %input = bitcast {raw_input} %bits to {source}
      %converted = {instruction}
      %payload = bitcast {destination} %converted to {raw_result}
      call void @llvm.x86.sse.stmxcsr(ptr %slot)
      %status = load i32,ptr %slot,align 4
      %r0 = insertvalue {{{raw_result},i32}} poison,{raw_result} %payload,0
      %r = insertvalue {{{raw_result},i32}} %r0,i32 %status,1
      ret {{{raw_result},i32}} %r
    }}
    '''


@pytest.mark.parametrize('constrained', [False,True])
def test_dynamic_x86_widening_preserves_sign_and_suppresses_denormal_flag_with_daz(constrained):
    if constrained:
        name = 'llvm.experimental.constrained.fpext.f64.f32'
        source = conversion_ir('float','double',
            f'call double @{name}(float %input,metadata !"fpexcept.strict") strictfp',
            declarations=f'declare double @{name}(float,metadata)',attributes='strictfp '+DYNAMIC)
    else:
        source = conversion_ir('float','double','fpext float %input to double')
    program = compile_ir(source,optimize=True)
    for mode in MODES:
        expected = 0x8000000000000000 if mode&0x40 else 0xb6a0000000000000
        flags = 2 if constrained and not mode&0x40 else 0
        assert evaluate(program,(mode,0x80000001)) == ((expected,mode|flags),set())
        assert evaluate(program,(mode,0x7f800001)) == ((0x7ff8000000000000,mode|int(constrained)),set())

    # The source is binary32, but the precision change needs SSE2.
    i386 = source.replace('x86_64-unknown-linux-gnu','i686-unknown-linux-gnu')
    with pytest.raises(LLVMError,match='dynamic input denormal mode'):
        compile_ir(i386.replace(DYNAMIC,DYNAMIC+' "target-features"="+sse"'))
    compile_ir(i386.replace(DYNAMIC,DYNAMIC+' "target-features"="+sse2"'))


@pytest.mark.parametrize('constrained', [False,True])
def test_dynamic_x86_narrowing_flushes_tiny_results_and_updates_ieee_status(constrained):
    if constrained:
        name = 'llvm.experimental.constrained.fptrunc.f32.f64'
        source = conversion_ir('double','float',
            f'call float @{name}(double %input,metadata !"round.dynamic",metadata !"fpexcept.strict") strictfp',
            declarations=f'declare float @{name}(double,metadata,metadata)',attributes='strictfp '+DYNAMIC)
    else:
        source = conversion_ir('double','float','fptrunc double %input to float')
    program = compile_ir(bitcode(source),optimize=True)
    for mode in MODES:
        ftz,daz = mode&0x8000,mode&0x40
        cases = (
            # Exactly representable subnormal, opposite sides of the
            # unbounded-exponent tininess boundary, and a subnormal input.
            (0xb800000000000000,0x80000000 if ftz else 0x80400000,48 if ftz else 0),
            (0x380fffffe0000000,0 if ftz else 0x00800000,48),
            (0x380fffffffffffff,0x00800000,32),
            (0x8000000000000001,0x80000000,0 if daz else 50),
            (0x7ff0000000000001,0x7fc00000,1),
        )
        for raw,value,flags in cases:
            assert evaluate(program,(mode,raw)) == ((value,mode|(flags if constrained else 0)),set())
        if constrained:
            downward = mode|0x2000
            expected = 0x80000000 if ftz or daz else 0x80000001
            assert evaluate(program,(downward,0x8000000000000001)) == (
                (expected,downward|(0 if daz else 50)),set())


def test_dynamic_x86_directed_narrowing_reads_each_endpoints_denormal_mode():
    name = 'llvm.fptrunc.round.f32.f64'
    source = conversion_ir('double','float',f'call float @{name}(double %input,metadata !"round.downward")',
        declarations=f'declare float @{name}(double,metadata)',
        attributes='"denormal-fp-math"="ieee,dynamic" "denormal-fp-math-f32"="dynamic,ieee"')
    program = compile_ir(source,optimize=True)
    for mode,expected in zip(MODES,(0x80000001,0x80000000,0x80000000,0x80000000)):
        assert evaluate(program,(mode,0x8000000000000001)) == ((expected,mode),set())


def test_dynamic_x86_vector_narrowing_collects_flags_only_from_defined_lanes():
    source = GNU_X86 + MXCSR + '''
    declare <2 x float> @llvm.experimental.constrained.fptrunc.v2f32.v2f64(<2 x double>,metadata,metadata)
    define {i32,i32} @compute(i32 %mode,i1 %signaling) strictfp "denormal-fp-math"="dynamic" {
      %slot = alloca i32,align 4
      store i32 %mode,ptr %slot,align 4
      call void @llvm.x86.sse.ldmxcsr(ptr %slot)
      %other = select i1 %signaling,double 0x7ff0000000000001,double poison
      %source = insertelement <2 x double> <double 0x3800000000000000,double poison>,double %other,i32 1
      %converted = call <2 x float> @llvm.experimental.constrained.fptrunc.v2f32.v2f64(
          <2 x double> %source,metadata !"round.tonearest",metadata !"fpexcept.strict") strictfp
      %first = extractelement <2 x float> %converted,i32 0
      %bits = bitcast float %first to i32
      call void @llvm.x86.sse.stmxcsr(ptr %slot)
      %status = load i32,ptr %slot,align 4
      %r0 = insertvalue {i32,i32} poison,i32 %bits,0
      %r = insertvalue {i32,i32} %r0,i32 %status,1
      ret {i32,i32} %r
    }
    '''
    program = compile_ir(bitcode(source),optimize=True)
    for mode in MODES:
        value,flags = (0,48) if mode&0x8000 else (0x00400000,0)
        for signaling in (0,1):
            assert evaluate(program,(mode,signaling)) == ((value,mode|flags|signaling),set())


@pytest.mark.parametrize('width', [32,64])
@pytest.mark.parametrize('op', ['fptosi','fptoui'])
def test_dynamic_x86_to_integer_reports_sse_inexact_independently_of_x87(width,op):
    fp = FLOAT_TYPES[width]
    name = f'llvm.experimental.constrained.{op}.i{width}.f{width}'
    source = conversion_ir(fp,f'i{width}',
        f'call i{width} @{name}({fp} %input,metadata !"fpexcept.strict") strictfp',
        declarations=f'declare i{width} @{name}({fp},metadata)\n declare i32 @feraiseexcept(i32)',
        attributes='strictfp '+DYNAMIC)
    source = source.replace('  %input = bitcast','  call i32 @feraiseexcept(i32 32)\n      %input = bitcast')
    program = compile_ir(source,optimize=True)
    for mode in MODES:
        for bits in (1,(1<<(width-1))|1):
            assert evaluate(program,(mode,bits)) == ((0,mode|(0 if mode&0x40 else 32)),set())
        one_and_a_half = 0x3fc00000 if width==32 else 0x3ff8000000000000
        assert evaluate(program,(mode,one_and_a_half)) == ((1,mode|32),set())


@pytest.mark.parametrize('constrained', [False,True])
def test_dynamic_x86_to_integer_releases_pointer_origin_only_when_daz_flushes(constrained):
    cast = '''%converted = call i64 @llvm.experimental.constrained.fptosi.i64.f32(
        float %input,metadata !"fpexcept.ignore") strictfp''' if constrained else (
        '%converted = fptosi float %input to i64')
    attributes = 'strictfp '+DYNAMIC if constrained else DYNAMIC
    source = GNU_X86 + MXCSR + f'''
    declare i64 @llvm.experimental.constrained.fptosi.i64.f32(float,metadata)
    define i32 @compute(i32 %word,i32 %mode) {attributes} {{
      %base = alloca i32
      store i32 %word,ptr %base
      %slot = alloca i32
      store i32 %mode,ptr %slot
      call void @llvm.x86.sse.ldmxcsr(ptr %slot)
      %low = ptrtoint ptr %base to i32
      %subnormal = or i32 %low,1
      %input = bitcast i32 %subnormal to float
      {cast}
      %address = add i64 %converted,4294967296
      %pointer = inttoptr i64 %address to ptr
      %result = load i32,ptr %pointer
      ret i32 %result
    }}
    '''
    program = compile_ir(source,pointer_model='virtual',optimize=True)
    assert evaluate(program,(42,0x9f80)) == ((42,),set())
    assert evaluate(program,(42,0x1fc0))[1] == {'trap.invalid_memory'}


@pytest.mark.parametrize('width', [32,64])
@pytest.mark.parametrize('operation', ['rint','nearbyint','lrint'])
def test_dynamic_x86_integral_rounding_observes_daz_before_rounding(operation,width):
    fp = FLOAT_TYPES[width]
    integer = operation=='lrint'
    destination = f'i{width}' if integer else fp
    overload = f'i{width}.f{width}' if integer else f'f{width}'
    name = f'llvm.experimental.constrained.{operation}.{overload}'
    source = conversion_ir(fp,destination,
        f'call {destination} @{name}({fp} %input,metadata !"round.downward",metadata !"fpexcept.strict") strictfp',
        declarations=f'declare {destination} @{name}({fp},metadata,metadata)',attributes='strictfp '+DYNAMIC)
    program = compile_ir(bitcode(source),optimize=True)
    sign = 1<<(width-1)
    minus_one = (1<<width)-1 if integer else (0xbf800000 if width==32 else 0xbff0000000000000)
    for mode in MODES:
        if mode&0x40:
            expected,flags = (0 if integer else sign),0
        else:
            expected,flags = minus_one,0 if operation=='nearbyint' else 32
        assert evaluate(program,(mode,sign|1)) == ((expected,mode|flags),set())
