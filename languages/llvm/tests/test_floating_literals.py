# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0

"""LLVM 23 literal import through the verified LLVM frontend."""

from pathlib import Path

import pytest

from test_llvm import LLVMError, Limits, compile_ir, evaluate, font
from llvmfont.compiler import parse


EXAMPLES = Path(__file__).resolve().parents[1]/'examples'


@pytest.mark.parametrize('extension', ['ll','bc'])
def test_modern_literals_preserve_payloads_through_font_execution(tmp_path, extension):
    source = EXAMPLES/f'floating-literals.{extension}'
    with font(tmp_path,source,optimize=True) as machine:
        assert machine.invoke(0) == (0xfc00,0xfc21,0x7f800201,0xfff8000000012345,1,1)
        assert machine.invoke(1) == (0x8000,0xfc21,0x3f8cccce,0xfff8000000012345,1,1)


def test_modern_literals_are_available_in_vector_signature_validation():
    program = compile_ir('''
    declare <4 x half> @llvm.vector.interleave2.v4f16(<2 x half>,<2 x half>)
    define <4 x i16> @compute() {
      %values = call <4 x half> @llvm.vector.interleave2.v4f16(
          <2 x half> <half f0x8000, half +snan(0x005)>, <2 x half> splat (half 0x1.0p+0))
      %bits = bitcast <4 x half> %values to <4 x i16>
      ret <4 x i16> %bits
    }''')
    assert evaluate(program,())==((0x8000,0x3c00,0x7c05,0x3c00),set())


@pytest.mark.parametrize('typ,width,literal,expected', [
    ('half',16,'0x1.002p+0',0x3c00),
    ('half',16,'0x1.006p+0',0x3c02),
    ('half',16,'-0x1.FFFp-15',0x8400),
    ('half',16,'+snan(0x200)',0x7d00),
    ('half',16,'65519.0',0x7bff),
    ('float',32,'1.000000059604644775390625',0x3f800000),
    ('float',32,'1.000000059604644775390625000000000000000001',0x3f800001),
    ('float',32,'-0x1.0p-149',0x80000001),
    ('float',32,'f0x7fa01002',0x7fa01002),
    ('float',32,'+nan(0x4000000000045)',0x7fc00045),
    ('double',64,'-0x0.0p+99999999999999',0x8000000000000000),
    ('double',64,'+0x1.0p-1074',1),
    ('double',64,'+qnan',0x7ff8000000000000),
])
def test_scalar_literal_bits(typ, width, literal, expected):
    source = f'define i{width} @compute() {{ ret i{width} bitcast ({typ} {literal} to i{width}) }}'
    assert evaluate(compile_ir(source),()) == ((expected,),set())


def test_decimal_rounding_preserves_nonzero_tail_beyond_the_midpoint():
    midpoint = '1.000000059604644775390625'
    literal = midpoint+'0'*18000+'1'
    source = f'define i32 @compute() {{ ret i32 bitcast (float {literal} to i32) }}'
    assert evaluate(compile_ir(source),()) == ((0x3f800001,),set())


@pytest.mark.parametrize('typ,literal,bits', [
    ('bfloat','0.1','f0x3DCD'),
    ('x86_fp80','0x1.0000000000000002p0','f0x3FFF8000000000000001'),
    ('fp128','-snan(0x55)','f0xFFFF0000000000000000000000000055'),
    ('ppc_fp128','0.1','f0xBC5999999999999A3FB999999999999A'),
    ('ppc_fp128','0x1.fffffffffffff8p1023','f0x00000000000000007FF0000000000000'),
])
def test_wide_and_bfloat_literals_import_at_their_own_precision(typ,literal,bits):
    with parse(f'@value = constant {typ} {literal}') as numeric, parse(f'@value = constant {typ} {bits}') as raw:
        assert str(numeric.get_global_variable('value')) == str(raw.get_global_variable('value'))


@pytest.mark.parametrize('form',['text','bitcode','big-endian'])
def test_extended_floating_literals_execute_through_storage_and_calls(tmp_path,form):
    example = EXAMPLES/'extended-floating-literals.ll'
    lead,tail = 0x3ff0000000000000,0x3c90000000000000
    source = example.with_suffix('.bc') if form=='bitcode' else example.read_text()
    if form=='big-endian':
        source = source.replace('"e-p:', '"E-p:')
        lead,tail = tail,lead
    if form=='bitcode':
        with parse(source.read_bytes()) as module:
            assert any(b'nocreateundeforpoison' in attrs for attrs in module.get_function('transport').attributes)
    unchanged = (0xff95,0x8000,0x8000000000000003,0x3fff)
    default = (0x1234,0xffff000000000000)
    inputs = (0x9e21,0x7fff000000000000)
    with font(tmp_path,source,function='compute',optimize=True,limits=Limits(max_memory_bytes=128)) as machine:
        assert machine.invoke(1,*inputs)==(*unchanged,*default,lead,tail,lead,tail)
        assert machine.invoke(0,*inputs)==(*unchanged,*inputs,lead,tail,lead,tail)
        assert machine.manifest['optimization_skipped']=={'reason':'floating-bit-operations'}
    with font(tmp_path,source,function='vector_sign') as machine:
        assert machine.invoke(0,0x8000)==(0x7f95,0x8000)
        assert machine.invoke(0x8000,0)==(0xff95,0)


@pytest.mark.parametrize('endian',['e','E'])
def test_x87_store_preserves_allocation_padding(tmp_path,endian):
    source = f'''
    target datalayout = "{endian}-p:64:64-f80:128"
    define {{i80,i8}} @compute(i80 %bits, i8 %sentinel) {{
      %slot = alloca x86_fp80
      %padding = getelementptr i8, ptr %slot, i32 10
      store i8 %sentinel, ptr %padding
      %fp = bitcast i80 %bits to x86_fp80
      store x86_fp80 %fp, ptr %slot
      %value = load x86_fp80, ptr %slot
      %raw = bitcast x86_fp80 %value to i80
      %byte = load i8, ptr %padding
      %a = insertvalue {{i80,i8}} poison, i80 %raw, 0
      %out = insertvalue {{i80,i8}} %a, i8 %byte, 1
      ret {{i80,i8}} %out
    }}'''
    with font(tmp_path,source) as machine:
        assert machine.invoke(0x8000000000000003,0x3fff,173)==(0x8000000000000003,0x3fff,173)


@pytest.mark.parametrize('typ,words', [
    ('bfloat',(0xff95,)),
    ('x86_fp80',(0x8000000000000003,0x3fff)),
    ('fp128',(0x1234,0xffff000000000000)),
    ('ppc_fp128',(0x3ff0000000000000,0x3c90000000000000)),
])
def test_extended_float_entry_transports_exact_integer_registers(tmp_path,typ,words):
    source = f'define {typ} @compute({typ} %x) {{ ret {typ} %x }}'
    with pytest.raises(LLVMError,match='unsupported integer type'):
        compile_ir(source)
    with font(tmp_path,source,float_entry=True) as machine:
        assert machine.invoke(*words)==(words[0] if len(words)==1 else words)
        if len(words)>1:
            abi = machine.manifest['entry_abi']
            assert abi['wide_parameters'][0]['type']==abi['wide_results'][0]['type']==typ


@pytest.mark.parametrize('typ,width,suffix,payload', [
    ('bfloat',16,'bf16',0x7f95),
    ('x86_fp80',80,'f80',0x7fff8000000000000015),
    ('fp128',128,'f128',0x7fff0000000000000000000000001234),
    ('ppc_fp128',128,'ppcf128',0xbc900000000000003ff0000000000000),
])
@pytest.mark.parametrize('endian',['e','E'])
def test_extended_float_sign_operations_preserve_payload(typ,width,suffix,payload,endian):
    source = f'''
    target datalayout = "{endian}-p:64:64"
    declare {typ} @llvm.fabs.{suffix}({typ})
    declare {typ} @llvm.copysign.{suffix}({typ}, {typ})
    define {{i{width},i{width},i{width}}} @compute(i{width} %bits, i{width} %donor) {{
      %value = bitcast i{width} %bits to {typ}
      %sign = bitcast i{width} %donor to {typ}
      %neg = fneg {typ} %value
      %abs = call {typ} @llvm.fabs.{suffix}({typ} %value)
      %copy = call {typ} @llvm.copysign.{suffix}({typ} %value, {typ} %sign)
      %n = bitcast {typ} %neg to i{width}
      %a = bitcast {typ} %abs to i{width}
      %c = bitcast {typ} %copy to i{width}
      %r0 = insertvalue {{i{width},i{width},i{width}}} poison, i{width} %n, 0
      %r1 = insertvalue {{i{width},i{width},i{width}}} %r0, i{width} %a, 1
      %out = insertvalue {{i{width},i{width},i{width}}} %r1, i{width} %c, 2
      ret {{i{width},i{width},i{width}}} %out
    }}'''
    leading_sign = 1<<(width-1)
    flips = leading_sign
    if typ=='ppc_fp128':
        flips |= 1<<63
        if endian=='E':
            payload = (payload>>64) | ((payload & ((1<<64)-1))<<64)
        else:
            leading_sign = 1<<63

    def words(bits):
        return tuple((bits>>offset)&((1<<64)-1) for offset in range(0,width,64))

    program = compile_ir(source)
    positive,negative = words(payload),words(payload^flips)
    assert evaluate(program,(*positive,*words(leading_sign)))==((*negative,*positive,*negative),set())
    assert evaluate(program,(*negative,*words(0)))==((*positive,*positive,*positive),set())


def test_arithmetic_rejects_ppc_double_double():
    source = '''define ppc_fp128 @compute(ppc_fp128 %x) {
      %r = fadd ppc_fp128 %x, %x
      ret ppc_fp128 %r
    }'''
    with pytest.raises(LLVMError,match='unsupported type ppc_fp128'):
        compile_ir(source,float_entry=True)


def test_rewriting_ignores_identifiers_strings_and_comments():
    source = '''
    @f0xFACE = constant [7 x i8] c"f0x1234"
    ; half f0x01234
    define i16 @compute(half %float) {
      br label %f0xABCD
    f0xABCD:
      %new = fsub half %float, -0x0.0p+0
      %bits = bitcast half %new to i16
      ret i16 %bits
    }
    '''
    with parse(source) as module:
        assert '@f0xFACE = constant [7 x i8] c"f0x1234"' in str(module)
        assert '%f0xABCD' in str(module)


@pytest.mark.parametrize('typ,literal,error', [
    ('half','f0x800','incorrect number of bits'),
    ('float','f0x0000000000000000','incorrect number of bits'),
    ('half','0x1.0p-25','underflowed type'),
    ('half','0x1.0p+16','overflowed type'),
    ('half','65520.0','overflowed type'),
    ('double','0x1.0p-999999999999999999999','underflowed type'),
    ('float','+snan(0xG)','parsing/verification failed'),
    ('i32','f0x3f800000','parsing/verification failed'),
])
def test_malformed_and_out_of_range_literals(typ,literal,error):
    with pytest.raises(LLVMError,match=error):
        parse(f'@value = constant {typ} {literal}')
