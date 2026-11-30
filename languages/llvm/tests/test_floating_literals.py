# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0

"""LLVM 23 literal import through the verified LLVM frontend."""

from pathlib import Path

import pytest

from test_llvm import LLVMError, compile_ir, evaluate, font
from llvmfont.compiler import parse


EXAMPLES = Path(__file__).resolve().parents[1]/'examples'


@pytest.mark.parametrize('extension', ['ll','bc'])
def test_modern_literals_preserve_payloads_through_font_execution(tmp_path, extension):
    source = EXAMPLES/f'floating-literals.{extension}'
    with font(tmp_path,source,optimize=True) as machine:
        assert machine.invoke(0) == (0xfc00,0xfc21,0x7f800201,0xfff8000000012345,1,1)
        assert machine.invoke(1) == (0x8000,0xfc21,0x3f8cccce,0xfff8000000012345,1,1)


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
