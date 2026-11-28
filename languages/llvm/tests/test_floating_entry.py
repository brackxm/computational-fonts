# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Floating LLVM entry types use the existing integer register carriers."""
import pytest

from test_bits_hints import bitcode
from test_llvm import LLVMError, WasmTrap, compile_ir, font


@pytest.mark.parametrize('typ,carrier,payloads', [
    ('half', 'i16', (0x8000, 1, 0x7c01)),
    ('float', 'i32', (0x80000000, 1, 0x7f800001)),
    ('double', 'i64', (0x8000000000000000, 1, 0x7ff0000000000001)),
])
def test_floating_entry_preserves_raw_scalar_payloads(tmp_path, typ, carrier, payloads):
    source = f'define {typ} @compute({typ} %input) {{ ret {typ} %input }}'
    with pytest.raises(LLVMError, match='unsupported integer type'):
        compile_ir(source)
    with font(tmp_path, bitcode(source), float_entry=True) as machine:
        assert machine.manifest['parameter_types'] == [carrier]
        assert machine.manifest['result_types'] == [carrier]
        assert machine.manifest['entry_abi'] == {
            'float_parameters': [{'argument': 0, 'name': 'input', 'type': typ}],
            'float_results': [{'result': 0, 'path': [], 'type': typ}],
        }
        for payload in payloads:
            assert machine.invoke(payload) == payload


def test_mixed_vector_and_aggregate_carrier_indices(tmp_path):
    source = '''define { i65, <2 x double>, half } @compute(i65 %wide, <2 x double> %vec, half %tail) {
      %a = insertvalue { i65, <2 x double>, half } poison, i65 %wide, 0
      %b = insertvalue { i65, <2 x double>, half } %a, <2 x double> %vec, 1
      %c = insertvalue { i65, <2 x double>, half } %b, half %tail, 2
      ret { i65, <2 x double>, half } %c
    }'''
    with font(tmp_path, source, float_entry=True) as machine:
        manifest = machine.manifest
        assert manifest['parameter_types'] == manifest['result_types'] == ['i64', 'i1', 'i64', 'i64', 'i16']
        assert manifest['parameters'] == ['wide.0', 'wide.1', 'vec.0', 'vec.1', 'tail']
        abi = manifest['entry_abi']
        assert abi['wide_parameters'][0]['arguments'] == [0, 1]
        assert abi['wide_results'][0]['results'] == [0, 1]
        assert abi['vector_parameters'][0]['arguments'] == [2, 3]
        assert abi['vector_results'][0]['results'] == [2, 3]
        assert abi['float_parameters'] == [
            {'argument': 2, 'name': 'vec.0', 'type': 'double'},
            {'argument': 3, 'name': 'vec.1', 'type': 'double'},
            {'argument': 4, 'name': 'tail', 'type': 'half'},
        ]
        assert abi['float_results'] == [
            {'result': 2, 'path': [1, 0], 'type': 'double'},
            {'result': 3, 'path': [1, 1], 'type': 'double'},
            {'result': 4, 'path': [2], 'type': 'half'},
        ]
        values = (17, 1, 0x8000000000000000, 0x7ff8000000000001, 0xfc00)
        assert machine.invoke(*values) == values


def test_floating_byval_and_sret_use_existing_storage_layout(tmp_path):
    source = '''%S = type { i8, [2 x half], <2 x float> }
    define void @compute(ptr sret(%S) align 8 %out, ptr byval(%S) align 8 %input) {
      %value = load %S, ptr %input, align 8
      store %S %value, ptr %out, align 8
      ret void
    }'''
    with font(tmp_path, source, float_entry=True) as machine:
        manifest = machine.manifest
        assert manifest['parameter_types'] == manifest['result_types'] == ['i8', 'i16', 'i16', 'i32', 'i32']
        assert manifest['parameters'] == ['input.0', 'input.1.0', 'input.1.1', 'input.2.0', 'input.2.1']
        abi = manifest['entry_abi']
        assert abi['sret']['parameter'] == 0
        assert abi['byval'][0]['fields'] == manifest['parameters']
        assert abi['float_parameters'] == [
            {'argument': 1, 'name': 'input.1.0', 'type': 'half'},
            {'argument': 2, 'name': 'input.1.1', 'type': 'half'},
            {'argument': 3, 'name': 'input.2.0', 'type': 'float'},
            {'argument': 4, 'name': 'input.2.1', 'type': 'float'},
        ]
        assert abi['float_results'] == [
            {'result': 1, 'path': [1, 0], 'type': 'half'},
            {'result': 2, 'path': [1, 1], 'type': 'half'},
            {'result': 3, 'path': [2, 0], 'type': 'float'},
            {'result': 4, 'path': [2, 1], 'type': 'float'},
        ]
        values = (255, 0x7d55, 0x8000, 0x7f800001, 0x80000001)
        assert machine.invoke(*values) == values


def test_floating_entry_preserves_boundary_poison(tmp_path):
    source = 'define float @compute(float nofpclass(nan) %value) { ret float %value }'
    with font(tmp_path, source, float_entry=True) as machine:
        assert machine.invoke(0x3f800000) == 0x3f800000
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x7fc00000)


def test_float_entry_option_does_not_annotate_integer_carriers():
    source = 'define i32 @compute(i32 %input) { ret i32 %input }'
    default = compile_ir(source)
    opted_in = compile_ir(source, float_entry=True)
    assert opted_in.metadata == default.metadata
    assert opted_in.parameter_types == default.parameter_types
    assert opted_in.result_types == default.result_types


@pytest.mark.parametrize('source,message', [
    ('define void @compute(ptr byval({ float, ptr }) %input) { ret void }', 'unsupported integer type'),
    ('define void @compute(ptr sret({ float, ptr }) %out) { ret void }', 'unsupported integer type'),
    ('define ptr @compute(float %v) { ret ptr null }', 'pointer results are unsupported'),
    ('define bfloat @compute(bfloat %v) { ret bfloat %v }', 'unsupported integer type'),
])
def test_floating_entry_keeps_unsupported_type_guards(source, message):
    with pytest.raises(LLVMError, match=message):
        compile_ir(source, float_entry=True)
