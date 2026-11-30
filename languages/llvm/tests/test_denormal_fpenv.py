# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0

"""LLVM 23's first-class denormal environment attribute."""

from pathlib import Path
from struct import pack

import pytest
from llvmlite import binding as llvm

from test_llvm import LLVMError, compile_ir, evaluate
from test_x86_dynamic_conversions import MODES, conversion_ir
from llvmfont.compiler import preserve_modern_function_attributes_text, restore_modern_function_attributes_text


TYPED = '''
define {i16,<2 x i32>} @compute(i16 %half,<2 x i32> %float) ATTRIBUTES {
  %h = bitcast i16 %half to half
  %f = bitcast <2 x i32> %float to <2 x float>
  %h_sum = fadd half %h, -0.0
  %f_sum = fadd <2 x float> %f, <float -0.0,float -0.0>
  %half_bits = bitcast half %h_sum to i16
  %float_bits = bitcast <2 x float> %f_sum to <2 x i32>
  %r0 = insertvalue {i16,<2 x i32>} poison,i16 %half_bits,0
  %r = insertvalue {i16,<2 x i32>} %r0,<2 x i32> %float_bits,1
  ret {i16,<2 x i32>} %r
}
'''
EXAMPLES = Path(__file__).resolve().parents[1]/'examples'


@pytest.mark.parametrize('format_', ['ll','bc','wrapped'])
def test_llvm23_fixture_keeps_modes_across_function_calls(format_):
    path = EXAMPLES/f'denormal-fpenv.{"bc" if format_=="wrapped" else format_}'
    source = path.read_bytes()
    if format_=='wrapped':
        source = pack('<5I',0x0b17c0de,0,20,len(source),0)+source
    program = compile_ir(source,function='compute',optimize=True)
    assert evaluate(program,(0x8001,0x80000001)) == ((0x8000,0,0x8001),set())
    assert evaluate(program,(0x8400,0x80800000)) == ((0x8400,0x80800000,0x8400),set())


@pytest.mark.parametrize('attribute,want', [
    ('preservesign',(0x8000,0,0x80000000)),
    ('float: positivezero',(0x8001,0,0)),
    ('ieee|preservesign, float: positivezero|ieee',(0x8000,0,0)),
    ('positivezero, float: ieee',(0,1,0x80000001)),
    ('ieee ; preservesign is a comment\n | preservesign, float:\n ieee',(0x8000,1,0x80000001)),
])
def test_generic_and_float_specific_denormal_modes(attribute,want):
    source = TYPED.replace('ATTRIBUTES','#0') + f'\nattributes #0 = {{ denormal_fpenv({attribute}) }}'
    program = compile_ir(source,optimize=True)
    assert evaluate(program,(0x8001,1,0x80000001)) == (want,set())
    assert evaluate(program,(0x8400,0x00800000,0x80800000)) == ((0x8400,0x00800000,0x80800000),set())


def test_separate_input_and_output_modes():
    source = '''
    define i16 @compute(i16 %left,i16 %right) denormal_fpenv(MODES) {
      %a = bitcast i16 %left to half
      %b = bitcast i16 %right to half
      %difference = fsub half %a,%b
      %bits = bitcast half %difference to i16
      ret i16 %bits
    }
    '''
    for modes,small,cancellation in [('ieee|positivezero',0,0x8001),('preservesign|ieee',0,0x8000)]:
        program = compile_ir(source.replace('MODES',modes))
        assert evaluate(program,(1,0)) == ((small,),set())
        assert evaluate(program,(0x0400,0x0401)) == ((cancellation,),set())


def test_dynamic_float_override_is_used_by_constrained_widening():
    name = 'llvm.experimental.constrained.fpext.f64.f32'
    source = conversion_ir('float','double',
        f'call double @{name}(float %input,metadata !"fpexcept.strict") strictfp',
        declarations=f'declare double @{name}(float,metadata)',
        attributes='strictfp denormal_fpenv(float: ieee|dynamic)')
    program = compile_ir(source,optimize=True)
    for mode in MODES:
        value,flags = (0x8000000000000000,0) if mode&0x40 else (0xb6a0000000000000,2)
        assert evaluate(program,(mode,0x80000001)) == ((value,mode|flags),set())


def test_first_class_attribute_overrides_legacy_modes_without_rewriting_other_text():
    source = '''
    @denormal_fpenv = private constant i16 0
    ; denormal_fpenv(malformed)
    define i16 @compute(i16 %value) #0 {
      %float = bitcast i16 %value to half
      %sum = fadd half %float,-0.0
      %result = bitcast half %sum to i16
      ret i16 %result
    }
    attributes #0 = { "denormal_fp\\65nv(bad)"="denormal_fpenv(bad)"
                      "llvmfont.denormal\\2Dfpenv"="custom"
                      "denormal-fp-math"="positive-zero"
                      "denormal-fp-math-f32"="positive-zero"
                      denormal_fpenv(ieee) }
    '''
    program = compile_ir(source)
    assert evaluate(program,(0x8001,)) == ((0x8001,),set())


def test_bitcode_upgrades_legacy_float_override_when_both_attribute_forms_exist():
    # The compatibility decoder sends the same placeholder through the older reader
    # for text and bitcode. LLVM 23 upgrades legacy strings during bitcode import.
    source = TYPED.replace('ATTRIBUTES',
        'denormal_fpenv(positivezero) "denormal-fp-math-f32"="preserve-sign"')
    text,markers = preserve_modern_function_attributes_text(source)
    with llvm.parse_assembly(text) as module:
        converted = restore_modern_function_attributes_text(module,markers,upgrade_legacy=True)
    assert evaluate(compile_ir(converted),(0x8001,1,0x80000001)) == ((0x8001,0,0x80000000),set())


@pytest.mark.parametrize('source', [
    'define void @compute() denormal_fpenv(float: unknown) { ret void }',
    'define void @compute() denormal_fpenv(ieee "text") { ret void }',
    'define void @compute() denormal_fpenv(ieee|) { ret void }',
    'define void @compute() denormal_fpenv(, float: ieee) { ret void }',
    'define void @compute(i8 denormal_fpenv(ieee) %value) { ret void }',
    'define denormal_fpenv(ieee) i8 @compute() { ret i8 0 }',
    '''declare void @called()
       define void @compute() {
         call void @called() denormal_fpenv(ieee)
         ret void
       }''',
    '''declare void @called() #0
       define void @compute() {
         call void @called() #0
         ret void
       }
       attributes #0 = { denormal_fpenv(ieee) }''',
])
def test_malformed_and_misplaced_attributes_are_rejected(source):
    with pytest.raises(LLVMError,match='denormal_fpenv|parsing'):
        compile_ir(source)
