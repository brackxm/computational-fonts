# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Exercise typed register adapters through real HarfBuzz shaping."""
import math
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fontcircuit.gsub.circuit import Circuit, emit_font
from fontcircuit.runtime import NativeFont, WasmTrap


def identity_font(tmp_path, carriers, **metadata):
    circuit = Circuit()
    arguments = [circuit.argument(index, int(carrier[1:])) for index, carrier in enumerate(carriers)]
    path = tmp_path / 'identity.ttf'
    emit_font(circuit, arguments, {}, carriers, carriers, path, extra=metadata)
    return NativeFont(path)


def annotations(kind):
    return {'float_parameters': [{'argument': 0, 'name': 'x', 'type': kind}],
            'float_results': [{'result': 0, 'path': [], 'type': kind}]}


def test_mixed_registers_preserve_raw_payload_access(tmp_path):
    carriers = ['i16', 'i5', 'i32', 'i64']
    abi = {
        'float_parameters': [{'argument': 0, 'name': 'h', 'type': 'half'},
                             {'argument': 2, 'name': 'single', 'type': 'float'},
                             {'argument': 3, 'name': 'double', 'type': 'double'}],
        'float_results': [{'result': 0, 'path': [0], 'type': 'half'},
                          {'result': 2, 'path': [2], 'type': 'float'},
                          {'result': 3, 'path': [3], 'type': 'double'}],
    }
    with identity_font(tmp_path, carriers, entry_abi=abi) as machine:
        assert machine.float_parameters == machine.float_results == {0: 'half', 2: 'float', 3: 'double'}
        assert machine.manifest['parameter_types'] == machine.manifest['result_types'] == carriers
        half, integer, single, double = machine.invoke_typed(-0.0, -1, 3, -math.inf)
        assert half == 0 and math.copysign(1, half) == -1
        assert integer == 31 and type(integer) is int
        assert single == 3 and type(single) is float
        assert double == -math.inf
        with pytest.raises(TypeError, match='integer parameters'):
            machine.invoke_typed(-0.0, 5.0, 3, -math.inf)
        with pytest.raises(TypeError, match='integer parameters'):
            machine.invoke(-0.0, -1, 3, 0)
        raw = (0xfe01, 31, 0x7fc12345, 0xfff8000000000042)
        assert machine.invoke(*raw) == raw


@pytest.mark.parametrize('kind,carrier,value,expected', [
    ('half', 'i16', 1 + 2**-11, 1.0),
    ('half', 'i16', 1 + 2**-11 + 2**-25, 1 + 2**-10),
    ('half', 'i16', -2**-25, -0.0),
    ('half', 'i16', 65520, math.inf),
    ('float', 'i32', 1 + 2**-24, 1.0),
    ('float', 'i32', (1 << 54) + (1 << 30) + 1, float((1 << 54) + (1 << 31))),
    ('float', 'i32', -1e39, -math.inf),
    ('double', 'i64', (1 << 53) + 1, float(1 << 53)),
    ('double', 'i64', 1 << 1024, math.inf),
])
def test_typed_floating_input_rounding_and_overflow(kind, carrier, value, expected, tmp_path):
    with identity_font(tmp_path, [carrier], entry_abi=annotations(kind)) as machine:
        result = machine.invoke_typed(value)
        assert type(result) is float and result == expected
        assert math.copysign(1, result) == math.copysign(1, expected)


@pytest.mark.parametrize('kind,carrier', [('half', 'i16'), ('float', 'i32'), ('double', 'i64')])
def test_typed_nan_and_input_validation(kind, carrier, tmp_path):
    with identity_font(tmp_path, [carrier], entry_abi=annotations(kind)) as machine:
        result = machine.invoke_typed(math.copysign(math.nan, -1))
        assert math.isnan(result) and math.copysign(1, result) == -1
        with pytest.raises(TypeError, match='require Python float or int'):
            machine.invoke_typed('1.0')
        with pytest.raises(TypeError, match='require Python float or int'):
            machine.invoke_typed(True)
        with pytest.raises(ValueError, match='wrong argument count'):
            machine.invoke_typed()


@pytest.mark.parametrize('abi', [
    [],
    {'float_parameters': {}},
    {'float_parameters': [False]},
    {'float_parameters': [{'argument': True, 'name': 'x', 'type': 'float'}]},
    {'float_parameters': [{'argument': 1, 'name': 'x', 'type': 'float'}]},
    {'float_parameters': [{'argument': 0, 'name': 'x', 'type': 'half'}]},
    {'float_parameters': [{'argument': 0, 'name': None, 'type': 'float'}]},
    {'float_parameters': [{'argument': 0, 'name': 'x', 'type': 'bfloat'}]},
    {'float_parameters': [{'argument': 0, 'name': 'x', 'type': 'float'}] * 2},
    {'float_results': [{'result': 0, 'path': [True], 'type': 'float'}]},
    {'float_results': [{'result': -1, 'path': [], 'type': 'float'}]},
    {'float_results': [{'result': 0, 'path': [], 'type': 'float'}] * 2},
])
def test_malformed_float_annotations_only_reject_typed_access(abi, tmp_path):
    with identity_font(tmp_path, ['i32'], entry_abi=abi) as machine:
        assert machine.invoke(0x3f800000) == 0x3f800000
        with pytest.raises(ValueError, match='Invalid floating entry ABI annotations'):
            machine.invoke_typed(1)


def test_typed_calls_keep_existing_integer_and_trap_behavior(tmp_path):
    with identity_font(tmp_path, ['i8']) as machine:
        assert machine.invoke_typed(-1) == machine.invoke(-1) == 255
    circuit = Circuit()
    argument = circuit.argument(0, 32)
    path = tmp_path / 'trapping.ttf'
    emit_font(circuit, [argument], {'trap.undefined_behavior': 1}, ['i32'], ['i32'], path,
              extra={'entry_abi': annotations('float')})
    with NativeFont(path) as machine:
        with pytest.raises(WasmTrap, match='undefined_behavior'):
            machine.invoke_typed(1.0)
