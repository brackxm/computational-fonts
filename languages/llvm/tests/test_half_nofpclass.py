# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Binary16 floating-point class promises across function boundaries."""

import pytest

from test_bits_hints import bitcode
from test_llvm import WasmTrap, compile_ir, evaluate, font


def scalar_call(*, parameter='', returns='', argument='', result=''):
    return f'''define {returns} half @callee(half {parameter} %value)
        "denormal-fp-math"="positive-zero" {{
        ret half %value
    }}
    define i16 @compute(i16 %bits, i1 %use) {{
        %value = bitcast i16 %bits to half
        %output = call {result} half @callee(half {argument} %value)
        %encoded = bitcast half %output to i16
        %selected = select i1 %use, i16 %encoded, i16 42
        ret i16 %selected
    }}'''


@pytest.mark.parametrize('binary', [False, True])
@pytest.mark.parametrize('location', ['parameter', 'returns', 'argument', 'result'])
def test_half_nofpclass_at_direct_call_boundaries(location, binary):
    mask = 'nofpclass(563)' if binary else 'nofpclass(nan nsub nzero pinf)'
    source = scalar_call(**{location: mask})
    program = compile_ir(bitcode(source) if binary else source, function='compute', optimize=True)
    for bits in (0x0000, 0x0001, 0xBC00, 0xFC00):
        assert evaluate(program, (bits, 1)) == ((bits,), set())
    for bits in (0x7C01, 0xFE05, 0x8001, 0x8000, 0x7C00):
        assert evaluate(program, (bits, 0)) == ((42,), set())
        assert evaluate(program, (bits, 1))[1] == {'trap.poison_result'}


@pytest.mark.parametrize('attributes', [
    {'parameter': 'nofpclass(nan)', 'argument': 'noundef'},
    {'parameter': 'noundef', 'argument': 'nofpclass(nan)'},
    {'returns': 'nofpclass(nan)', 'result': 'noundef'},
    {'returns': 'noundef', 'result': 'nofpclass(nan)'},
])
def test_half_nofpclass_composes_with_noundef(attributes):
    program = compile_ir(scalar_call(**attributes), function='compute')
    assert evaluate(program, (0x4000, 0)) == ((42,), set())
    assert evaluate(program, (0x7E00, 0))[1] == {'trap.undefined_behavior'}


def test_half_typed_entry_preserves_boundary_poison(tmp_path):
    source = '''define nofpclass(nzero) <2 x half> @compute(<2 x half> nofpclass(nsub) %value) {
        ret <2 x half> %value
    }'''
    with font(tmp_path, source, float_entry=True) as machine:
        assert machine.manifest['parameter_types'] == ['i16', 'i16']
        assert machine.manifest['result_types'] == ['i16', 'i16']
        assert machine.invoke(0x0001, 0x7C01) == (0x0001, 0x7C01)
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x8001, 0x3C00)
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x3C00, 0x8000)


def test_half_nofpclass_indirect_call_uses_selected_target_and_lane(tmp_path):
    source = '''define nofpclass(qnan) <2 x half> @checked(<2 x half> nofpclass(snan) %value) {
        ret <2 x half> %value
    }
    define <2 x half> @unchecked(<2 x half> %value) {
        ret <2 x half> %value
    }
    define i16 @compute(<2 x i16> %bits, i1 %check, i1 %lane) {
        %target = select i1 %check, ptr @checked, ptr @unchecked
        %value = bitcast <2 x i16> %bits to <2 x half>
        %output = call nofpclass(nzero) <2 x half> %target(<2 x half> nofpclass(nsub) %value)
        %selected = extractelement <2 x half> %output, i1 %lane
        %result = bitcast half %selected to i16
        ret i16 %result
    }'''
    with font(tmp_path, bitcode(source), function='compute') as machine:
        for bits in (0x7C01, 0xFE05):
            assert machine.invoke(0x3C00, bits, 0, 1) == bits
            assert machine.invoke(0x3C00, bits, 1, 0) == 0x3C00
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(0x3C00, bits, 1, 1)
        for bits in (0x8000, 0x8001):
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(0x3C00, bits, 0, 1)


def test_half_nofpclass_with_noundef_checks_only_reached_indirect_calls():
    source = '''define half @checked(half nofpclass(nan) %value) {
        ret half %value
    }
    define half @unchecked(half %value) {
        ret half %value
    }
    define i16 @compute(i16 %bits, i1 %check, i1 %execute) {
        br i1 %execute, label %call, label %skip
    call:
        %target = select i1 %check, ptr @checked, ptr @unchecked
        %value = bitcast i16 %bits to half
        %output = call half %target(half noundef %value)
        ret i16 42
    skip:
        ret i16 7
    }'''
    program = compile_ir(source, function='compute')
    assert evaluate(program, (0x7E00, 1, 0)) == ((7,), set())
    assert evaluate(program, (0x7E00, 0, 1)) == ((42,), set())
    assert evaluate(program, (0x7E00, 1, 1))[1] == {'trap.undefined_behavior'}
