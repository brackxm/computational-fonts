# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Floating-point class promises at calls and on arithmetic instructions."""

import pytest

from test_bits_hints import bitcode
from test_floating_integer import float_bits
from test_llvm import LLVMError, WasmTrap, compile_ir, evaluate, font


def scalar_call(width, *, parameter='', returns='', call_argument='', call_result=''):
    floating = 'float' if width == 32 else 'double'
    integer = f'i{width}'
    return f'''define {returns} {floating} @callee({floating} {parameter} %value) {{
        ret {floating} %value
    }}
    define {integer} @compute({integer} %bits, i1 %use) {{
        %value = bitcast {integer} %bits to {floating}
        %output = call {call_result} {floating} @callee({floating} {call_argument} %value)
        %encoded = bitcast {floating} %output to {integer}
        %result = select i1 %use, {integer} %encoded, {integer} 42
        ret {integer} %result
    }}'''


@pytest.mark.parametrize('width', [32, 64])
@pytest.mark.parametrize('location', ['parameter', 'returns', 'call_argument', 'call_result'])
def test_nofpclass_forbids_named_and_numeric_classes(location, width):
    source = scalar_call(width, **{location: 'nofpclass(547)'})
    program = compile_ir(bitcode(source) if width == 64 else source, function='compute', optimize=True)
    for value in (0.0, -1.25, float('-inf')):
        bits = float_bits(value, width)
        assert evaluate(program, (bits, 1)) == ((bits,), set())
    for value in (-0.0, float('inf'), float('nan')):
        bits = float_bits(value, width)
        assert evaluate(program, (bits, 0)) == ((42,), set())
        assert evaluate(program, (bits, 1))[1] == {'trap.poison_result'}


@pytest.mark.parametrize('attributes', [
    {'parameter':'nofpclass(nan)', 'call_argument':'noundef'},
    {'parameter':'noundef', 'call_argument':'nofpclass(nan)'},
    {'returns':'nofpclass(nan)', 'call_result':'noundef'},
    {'returns':'noundef', 'call_result':'nofpclass(nan)'},
])
def test_noundef_composes_with_class_contracts_across_call_boundary(attributes):
    program = compile_ir(scalar_call(32, **attributes), function='compute')
    assert evaluate(program, (float_bits(2.0, 32), 0)) == ((42,), set())
    assert evaluate(program, (float_bits(float('nan'), 32), 0))[1] == {'trap.undefined_behavior'}


def test_class_contracts_use_raw_classes_before_denormal_flushing(tmp_path):
    source = '''define float @callee(float nofpclass(nsub) %value) "denormal-fp-math"="positive-zero" {
        %r = fadd float %value, 0.0
        ret float %r
    }
    define i32 @compute(i32 %bits) {
        %value = bitcast i32 %bits to float
        %output = call float @callee(float %value)
        %result = bitcast float %output to i32
        ret i32 %result
    }'''
    with font(tmp_path, source, function='compute') as machine:
        assert machine.invoke(0x00000001) == 0
        assert machine.invoke(0x80000000) == 0
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x80000001)


def test_nofpclass_indirect_vector_is_lane_local_and_only_uses_selected_target(tmp_path):
    source = '''define <2 x float> @checked(<2 x float> nofpclass(snan) %value) {
        ret <2 x float> %value
    }
    define <2 x float> @unchecked(<2 x float> %value) {
        ret <2 x float> %value
    }
    define i32 @compute(<2 x i32> %bits, i1 %check, i1 %lane) {
        %target = select i1 %check, ptr @checked, ptr @unchecked
        %value = bitcast <2 x i32> %bits to <2 x float>
        %output = call nofpclass(nzero) <2 x float> %target(<2 x float> %value)
        %selected = extractelement <2 x float> %output, i1 %lane
        %result = bitcast float %selected to i32
        ret i32 %result
    }'''
    with font(tmp_path, bitcode(source), function='compute') as machine:
        assert machine.invoke(0x3f800000, 0x7f800001, 1, 0) == 0x3f800000
        assert machine.invoke(0x3f800000, 0x7f800001, 0, 1) == 0x7f800001
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x3f800000, 0x7f800001, 1, 1)
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x3f800000, 0x80000000, 0, 1)


def test_noundef_checks_only_the_reached_indirect_target():
    source = '''define float @checked(float nofpclass(nan) %value) {
        ret float %value
    }
    define float @unchecked(float %value) {
        ret float %value
    }
    define i32 @compute(i32 %bits, i1 %check, i1 %execute) {
        br i1 %execute, label %call, label %skip
    call:
        %target = select i1 %check, ptr @checked, ptr @unchecked
        %value = bitcast i32 %bits to float
        %output = call float %target(float noundef %value)
        ret i32 42
    skip:
        ret i32 7
    }'''
    program = compile_ir(source, function='compute')
    nan = float_bits(float('nan'), 32)
    assert evaluate(program, (nan, 1, 0)) == ((7,), set())
    assert evaluate(program, (nan, 0, 1)) == ((42,), set())
    assert evaluate(program, (nan, 1, 1))[1] == {'trap.undefined_behavior'}


def test_aggregate_nofpclass_is_explicitly_outside_the_supported_boundary_profile():
    source = '''define nofpclass(nan) { float, float } @callee({ float, float } %x) {
        ret { float, float } %x
    }
    define i32 @compute() {
        %pair = call { float, float } @callee({ float, float } zeroinitializer)
        %value = extractvalue { float, float } %pair, 0
        %bits = bitcast float %value to i32
        ret i32 %bits
    }'''
    with pytest.raises(LLVMError, match='nofpclass requires scalar or fixed-vector'):
        compile_ir(source, function='compute')


@pytest.mark.parametrize('operation,flags,inputs,valid,expected', [
    ('fneg','nnan ninf',(0x7fc00000,0),(0x3f800000,0),0xbf800000),
    ('fadd','nnan',(0x7f800000,0xff800000),(0x3f800000,0x3f800000),0x40000000),
    ('fsub','nnan',(0x7f800000,0x7f800000),(0x40000000,0x3f800000),0x3f800000),
    ('fmul','ninf',(0x7f7fffff,0x40000000),(0x3f800000,0x40000000),0x40000000),
    ('fdiv','ninf',(0,0x7f800000),(0x40000000,0x40000000),0x3f800000),
    ('frem','nnan',(0x3f800000,0),(0x40400000,0x40000000),0x3f800000),
])
def test_arithmetic_fast_math_flags_poison_forbidden_arguments_or_results(operation, flags, inputs, valid, expected):
    operands = '%a' if operation == 'fneg' else '%a, %b'
    source = f'''define i32 @compute(i32 %left, i32 %right, i1 %use) {{
        %a = bitcast i32 %left to float
        %b = bitcast i32 %right to float
        %value = {operation} {flags} float {operands}
        %bits = bitcast float %value to i32
        %result = select i1 %use, i32 %bits, i32 42
        ret i32 %result
    }}'''
    program = compile_ir(source, optimize=True)
    assert evaluate(program, (*inputs, 0)) == ((42,), set())
    assert evaluate(program, (*inputs, 1))[1] == {'trap.poison_result'}
    assert evaluate(program, (*valid, 1)) == ((expected,), set())


def test_binary64_arithmetic_fast_math_is_lane_local(tmp_path):
    source = '''define i64 @compute(<2 x i64> %bits, i1 %lane) {
        %data = bitcast <2 x i64> %bits to <2 x double>
        %value = fneg nnan ninf <2 x double> %data
        %selected = extractelement <2 x double> %value, i1 %lane
        %result = bitcast double %selected to i64
        ret i64 %result
    }'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0x3ff0000000000000, 0x7ff0000000000000, 0) == 0xbff0000000000000
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x3ff0000000000000, 0x7ff0000000000000, 1)
