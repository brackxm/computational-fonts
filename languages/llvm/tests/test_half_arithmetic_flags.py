# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Binary16 arithmetic fast-math contracts in native HarfBuzz."""

import pytest

from test_bits_hints import bitcode
from test_llvm import WasmTrap, font


@pytest.mark.parametrize('operation,flag,forbidden,valid,expected', [
    ('fneg', 'nnan', (0x7c01, 0), (0x3c00, 0), 0xbc00),
    ('fadd', 'nnan', (0x7c00, 0xfc00), (0x3c00, 0x3c00), 0x4000),
    ('fsub', 'nnan', (0x7c00, 0x7c00), (0x4000, 0x3c00), 0x3c00),
    ('fmul', 'nnan', (0, 0x7c00), (0x3c00, 0x4000), 0x4000),
    ('fdiv', 'nnan', (0, 0), (0x4000, 0x4000), 0x3c00),
    ('frem', 'nnan', (0x3c00, 0), (0x4200, 0x4000), 0x3c00),
    ('fadd', 'ninf', (0x7bff, 0x7bff), (0x3c00, 0x3c00), 0x4000),
    ('fsub', 'ninf', (0x7bff, 0xfbff), (0x4000, 0x3c00), 0x3c00),
    ('fmul', 'ninf', (0xfbff, 0x4000), (0x3c00, 0x4000), 0x4000),
    ('fdiv', 'ninf', (0x7bff, 0x3800), (0x4000, 0x4000), 0x3c00),
    ('frem', 'ninf', (0x3c00, 0xfc00), (0x4200, 0x4000), 0x3c00),
])
def test_binary16_arithmetic_flags_check_operands_and_results(operation, flag, forbidden, valid, expected, tmp_path):
    operands = '%a' if operation == 'fneg' else '%a, %b'
    source = f'''define i16 @compute(i16 %x, i16 %y, i1 %use) {{
        %a = bitcast i16 %x to half
        %b = bitcast i16 %y to half
        %value = {operation} {flag} half {operands}
        %bits = bitcast half %value to i16
        %result = select i1 %use, i16 %bits, i16 42
        ret i16 %result
    }}'''
    with font(tmp_path, source, optimize=True) as machine:
        assert machine.invoke(*valid, 1) == expected
        assert machine.invoke(*forbidden, 0) == 42
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(*forbidden, 1)


@pytest.mark.parametrize('operation,left,right', [
    ('fneg', 0, 0),
    ('fadd', 0x8000, 0x8000),
    ('fsub', 0x8000, 0),
    ('fmul', 0x8000, 0x3c00),
    ('fdiv', 0x8000, 0x3c00),
    ('frem', 0x8000, 0x3c00),
])
def test_binary16_arithmetic_flags_keep_signed_zero_and_poison_per_lane(operation, left, right, tmp_path):
    operands = '%a' if operation == 'fneg' else '%a, %b'
    source = f'''define i16 @compute(<2 x i16> %x, <2 x i16> %y, i1 %lane) {{
        %a = bitcast <2 x i16> %x to <2 x half>
        %b = bitcast <2 x i16> %y to <2 x half>
        %value = {operation} nnan ninf nsz <2 x half> {operands}
        %selected = extractelement <2 x half> %value, i1 %lane
        %result = bitcast half %selected to i16
        ret i16 %result
    }}'''
    with font(tmp_path, bitcode(source)) as machine:
        for forbidden in (0xfc00, 0x7e01):
            assert machine.invoke(left, forbidden, right, 0x3c00, 0) == 0x8000
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(left, forbidden, right, 0x3c00, 1)


@pytest.mark.parametrize('denormals', ['ieee', 'ieee,preserve-sign'])
def test_binary16_ninf_applies_after_denormal_arithmetic(denormals, tmp_path):
    source = f'''define i16 @compute(i16 %left, i16 %right) "denormal-fp-math"="{denormals}"
      "denormal-fp-math-f32"="dynamic" {{
        %a = bitcast i16 %left to half
        %b = bitcast i16 %right to half
        %value = fdiv ninf half %a, %b
        %bits = bitcast half %value to i16
        ret i16 %bits
    }}'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0x0001, 0xbc00) == (0x8001 if denormals == 'ieee' else 0x8000)
        if denormals == 'ieee':
            assert machine.invoke(0x3c00, 0x83ff) == 0xf401
        else:
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(0x3c00, 0x83ff)
