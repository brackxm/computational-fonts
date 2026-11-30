# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""LLVM 23's analysis and outlining attributes on older readers."""

import re
from struct import pack

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, LLVMError, compile_ir, evaluate, font
from llvmfont.compiler import parse


@pytest.mark.parametrize('form',['text','bitcode','wrapped','roundtrip'])
def test_attributes_and_denormals_survive_import(form,tmp_path):
    example = HERE/'examples'/'function-attributes-23.ll'
    source = example.read_text() if form=='text' else example.with_suffix('.bc').read_bytes()
    if form=='wrapped':
        source = pack('<IIIII',0x0b17c0de,0,24,len(source),0)+b'\0'*4+source
    with parse(source) as module:
        text = str(module)
        assert 'noipa' in text and 'nooutline' in text
        assert '!callgraph' in text and '!callee_type' in text
        function_node = re.search(r'!callgraph (!\d+)',text)[1]
        assert f'{function_node} = !{{!"_ZTSFiiE.generalized"}}' in text
        assert 'llvmfont.compat.' not in text
        if form=='roundtrip': source = module.as_bitcode()
    with font(tmp_path,source,function='compute',optimize=True) as machine:
        assert machine.manifest['optimization_skipped']=={'reason':'noipa'}
        assert machine.invoke(0,0x80000001)==0x80000001
        assert machine.invoke(1,0x80000001)==0
        assert machine.invoke(1,0x3fc00000)==0x3fc00000


@pytest.mark.parametrize('attribute',['noipa','nooutline'])
def test_callsite_attribute_is_preserved(attribute):
    source = f'''
    define i8 @identity(i8 %x) {{ ret i8 %x }}
    define i8 @compute(i8 %x) {{
      %r = call i8 @identity(i8 %x) {attribute}
      ret i8 %r
    }}'''
    with parse(source) as module:
        text = str(module)
        assert '%r = call i8 @identity(i8 %x) #0' in text
        assert any(line.startswith('attributes #0 =') and attribute in line for line in text.splitlines())
    program = compile_ir(source,function='compute',optimize=True)
    if attribute=='noipa': assert program.metadata['optimization_skipped']=={'reason':'noipa'}
    else: assert 'optimization_skipped' not in program.metadata
    assert evaluate(program,[29])==((29,),set())


def test_callgraph_metadata_alone_can_run_optional_passes():
    source = '''
    define i8 @identity(i8 %x) !callgraph !0 { ret i8 %x }
    define i8 @compute(i8 %x) {
      %slot = alloca ptr
      store ptr @identity, ptr %slot
      %callee = load ptr, ptr %slot
      %r = call i8 %callee(i8 %x), !callee_type !1
      ret i8 %r
    }
    !0 = !{!"_ZTSFhhE.generalized"}
    !1 = !{!0}
    !saved = !{!1}
    '''
    with parse(source) as module:
        text = str(module)
        saved = re.search(r'!saved = !\{(!\d+)\}',text)[1]
        node = re.search(r'!callgraph (!\d+)',text)[1]
        assert f'{saved} = !{{{node}}}' in text
        if llvm.llvm_version_info[:1]==(22,):
            assert '!{i64 0, !"_ZTSFhhE.generalized"}' in text
    program = compile_ir(source,function='compute',optimize=True)
    assert 'optimization_skipped' not in program.metadata
    assert evaluate(program,[29])==((29,),set())


def test_attribute_rewrite_leaves_identifiers_and_strings_intact():
    source = '''
    source_filename = "noipa nooutline"
    define i8 @noipa(i8 %noipa-arg) "noipa"="oldstring" "llvmfont.compat.nooutline"="annotation" {
      br label %nooutline-label
    nooutline-label:
      br label %nooutline
    nooutline:
      ret i8 %noipa-arg
    }'''
    with parse(source) as module:
        text = str(module)
        assert 'nooutline:' in text
        assert '"llvmfont.compat.nooutline"="annotation"' in text
        assert '"noipa"="oldstring"' in text
    assert 'optimization_skipped' not in compile_ir(source,optimize=True).metadata


@pytest.mark.parametrize('attribute',['noipa','nooutline'])
@pytest.mark.parametrize('position',['parameter','return'])
def test_flag_requires_a_function_attribute_slot(attribute,position):
    if position=='parameter': source = f'define i8 @compute(i8 {attribute} %x) {{ ret i8 %x }}'
    else: source = f'define {attribute} i8 @compute(i8 %x) {{ ret i8 %x }}'
    with pytest.raises(LLVMError,match='attribute'):
        parse(source)


@pytest.mark.skipif(llvm.llvm_version_info>=(23,),reason='older-reader attribute normalization')
def test_attribute_placeholder_avoids_existing_string_attribute():
    source = '''
    define i8 @compute(i8 %x) #0 { ret i8 %x }
    attributes #0 = { noipa nooutline "llvmfont.compat.noipa"="retained" "nooutline"="legacy" }
    '''
    with parse(source) as module:
        text = str(module)
        assert '"llvmfont.compat.noipa"="retained"' in text
        assert '"llvmfont.noipa"' in text
        assert '"nooutline"' in text
        assert '"nooutline"=' not in text
