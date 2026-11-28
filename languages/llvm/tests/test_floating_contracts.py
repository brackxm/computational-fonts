# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Floating-point class promises on calls, comparisons, conversions and arithmetic."""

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


@pytest.mark.parametrize('width,floating,flags,forbidden,allowed', [
    (16, 'half', 'nnan', (0x7c01, 0xfe00), 0x7c00),
    (16, 'half', 'ninf', (0xfc00, 0x7c00), 0x7e00),
    (32, 'float', 'nnan', (0x7f800001,), 0x7f800000),
    (64, 'double', 'ninf', (0xfff0000000000000,), 0x7ff8000000000000),
])
def test_comparison_flags_check_each_operand(tmp_path, width, floating, flags, forbidden, allowed):
    integer = f'i{width}'
    source = f'''define i1 @compute({integer} %left, {integer} %right, i1 %use) {{
        %a = bitcast {integer} %left to {floating}
        %b = bitcast {integer} %right to {floating}
        %comparison = fcmp {flags} ueq {floating} %a, %b
        %result = select i1 %use, i1 %comparison, i1 false
        ret i1 %result
    }}'''
    with font(tmp_path, source, optimize=True) as machine:
        assert machine.invoke(allowed, allowed, 1) == 1
        for bits in forbidden:
            assert machine.invoke(bits, 0, 0) == 0
            for args in ((bits, 0, 1), (0, bits, 1)):
                with pytest.raises(WasmTrap, match='poison_result'):
                    machine.invoke(*args)


@pytest.mark.parametrize('predicate', ['false', 'true'])
@pytest.mark.parametrize('width,floating,poison_value', [
    (16, 'half', 'fptrunc nnan double 0x7FF8000000000000 to half'),
    (32, 'float', 'fneg nnan float 0x7FF8000000000000'),
])
def test_constant_comparison_predicate_checks_only_defined_lanes(
    tmp_path, predicate, width, floating, poison_value
):
    source = f'''define i1 @compute(<2 x i{width}> %bits, i1 %lane) {{
        %data = bitcast <2 x i{width}> %bits to <2 x {floating}>
        %nan = {poison_value}
        %right = insertelement <2 x {floating}> undef, {floating} %nan, i32 1
        %comparison = fcmp nnan ninf nsz {predicate} <2 x {floating}> %data, %right
        %result = extractelement <2 x i1> %comparison, i1 %lane
        ret i1 %result
    }}'''
    infinity = float_bits(float('inf'), width)
    nan = float_bits(float('nan'), width)
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        result = int(predicate == 'true')
        for zero in (0, float_bits(-0.0, width)):
            assert machine.invoke(zero, infinity, 0) == result
            assert machine.invoke(nan, zero, 1) == result
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(nan, 0, 0)
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0, infinity, 1)


@pytest.mark.parametrize('width,floating', [(16, 'half'), (32, 'float')])
def test_no_signed_zeros_only_comparison_has_no_class_checks(width, floating):
    source = f'''define i1 @compute(i{width} %bits) {{
        %value = bitcast i{width} %bits to {floating}
        %comparison = fcmp nsz uno {floating} %value, -0.0
        ret i1 %comparison
    }}'''
    program = compile_ir(source)
    assert evaluate(program, (float_bits(-0.0, width),)) == ((0,), set())
    assert evaluate(program, (float_bits(float('inf'), width),)) == ((0,), set())
    assert evaluate(program, (float_bits(float('nan'), width),)) == ((1,), set())


@pytest.mark.parametrize('op,source_type,result_type,source_width,result_width', [
    ('fpext', 'half', 'float', 16, 32),
    ('fpext', 'half', 'double', 16, 64),
    ('fpext', 'float', 'double', 32, 64),
    ('fptrunc', 'float', 'half', 32, 16),
    ('fptrunc', 'double', 'half', 64, 16),
    ('fptrunc', 'double', 'float', 64, 32),
])
def test_precision_conversion_class_checks_are_lane_local(tmp_path, op, source_type, result_type,
                                                         source_width, result_width):
    source = f'''define i{result_width} @compute(<2 x i{source_width}> %bits, i1 %lane) {{
        %data = bitcast <2 x i{source_width}> %bits to <2 x {source_type}>
        %converted = {op} nnan ninf nsz <2 x {source_type}> %data to <2 x {result_type}>
        %value = extractelement <2 x {result_type}> %converted, i1 %lane
        %result = bitcast {result_type} %value to i{result_width}
        ret i{result_width} %result
    }}'''
    infinity = float_bits(float('inf'), source_width)
    forbidden = [infinity, infinity | 1, float_bits(float('-inf'), source_width),
                 float_bits(float('nan'), source_width)]
    if result_width == 16:
        forbidden.append(float_bits(65520.0, source_width))
    zero = float_bits(-0.0, source_width)
    finite = float_bits(2**-24, source_width)
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        for bits in forbidden:
            assert machine.invoke(zero, bits, 0) == float_bits(-0.0, result_width)
            assert machine.invoke(bits, finite, 1) == float_bits(2**-24, result_width)
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(zero, bits, 1)


@pytest.mark.parametrize('flags,overflow_poison', [('ninf nsz', True), ('nnan nsz', False)])
@pytest.mark.parametrize('source_type,source_width,result_type,result_width,overflow', [
    ('float', 32, 'half', 16, 65520.0),
    ('double', 64, 'half', 16, 65520.0),
    ('double', 64, 'float', 32, 1e100),
])
def test_narrowing_class_check_includes_rounded_result(
    tmp_path, flags, overflow_poison, source_type, source_width, result_type, result_width, overflow
):
    source = f'''define i{result_width} @compute(i{source_width} %bits, i1 %use) {{
        %data = bitcast i{source_width} %bits to {source_type}
        %converted = fptrunc {flags} {source_type} %data to {result_type}
        %encoded = bitcast {result_type} %converted to i{result_width}
        %result = select i1 %use, i{result_width} %encoded, i{result_width} 42
        ret i{result_width} %result
    }}'''
    with font(tmp_path, source) as machine:
        if result_width == 16:
            assert machine.invoke(float_bits(65519.0, source_width), 1) == 0x7bff
            assert machine.invoke(float_bits(-2**-25, source_width), 1) == 0x8000
        for value in (overflow, -overflow):
            bits = float_bits(value, source_width)
            assert machine.invoke(bits, 0) == 42
            if overflow_poison:
                with pytest.raises(WasmTrap, match='poison_result'):
                    machine.invoke(bits, 1)
            else:
                assert machine.invoke(bits, 1) == float_bits(value, result_width)


@pytest.mark.parametrize('flags', ['nsz', 'nnan nsz', 'ninf nsz', 'nnan ninf nsz'])
def test_arithmetic_can_preserve_exact_signed_zero_with_nsz(flags):
    source = f'''define i32 @compute(i32 %bits) {{
        %value = bitcast i32 %bits to float
        %negated = fneg {flags} float %value
        %result = bitcast float %negated to i32
        ret i32 %result
    }}'''
    program = compile_ir(source)
    assert evaluate(program, (0,)) == ((0x80000000,), set())
    assert evaluate(program, (0x80000000,)) == ((0,), set())
