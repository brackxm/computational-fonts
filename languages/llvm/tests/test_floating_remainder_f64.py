# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Exact binary64 remainder with literal divisors or widened binary32 operands."""

import math
import random
import struct

import pytest

from test_bits_hints import bitcode
from test_llvm import LLVMError, Limits, ResourceLimit, WasmTrap, compile_ir, evaluate, font


INFINITY = 0x7ff0000000000000
NAN = 0x7ff8000000000000
SIGN = 1 << 63


def reference(left, right):
    decoded = struct.unpack('>dd', left.to_bytes(8, 'big') + right.to_bytes(8, 'big'))
    try:
        result = math.fmod(*decoded)
    except ValueError:
        return NAN
    return NAN if math.isnan(result) else int.from_bytes(struct.pack('>d', result), 'big')


def scalar_ir(divisor, attributes=''):
    variable = ', i64 %y' if divisor == '%b' else ''
    setup = '%b = bitcast i64 %y to double' if variable else ''
    return f'''define i64 @compute(i64 %x{variable}) {attributes} {{
        %a = bitcast i64 %x to double
        {setup}
        %r = frem double %a, {divisor}
        %bits = bitcast double %r to i64
        ret i64 %bits
    }}'''


@pytest.mark.parametrize('divisor', [
    0, SIGN, 1, 8, 0x0008000000000000, 0x0010000000000000,
    0x3f60000000000000, 0x4000000000000000, 0xc000000000000000, 0x7fe0000000000000,
    3, 0x000c000000000000, 0x3fe8000000000000, 0xc008000000000000, 0x40affa0000000000,
    0x7fe8000000000000, 0x7feffffffffffffd,
    INFINITY, SIGN | INFINITY, INFINITY | 1, NAN,
])
def test_binary64_remainder_across_exponents_and_ieee_classes(divisor):
    source = scalar_ir(f'0x{divisor:016x}')
    program = compile_ir(bitcode(source) if divisor & 1 else source, optimize=True)
    rng = random.Random(3227)
    cases = [0, 1, 7, 8, 11, 0x000fffffffffffff, 0x0010000000000000, divisor & (SIGN-1),
             0x3f60000000000001, 0x4000000000000001, 0x401d000000000000, 0x7fefffffffffffff,
             INFINITY, INFINITY | 1, NAN]
    cases += [rng.getrandbits(63) for _ in range(96)]
    for left in cases + [value | SIGN for value in cases]:
        expected = reference(left, divisor)
        assert evaluate(program, (left,)) == ((expected,), set()), (hex(left), hex(divisor))


@pytest.mark.parametrize('attributes,expected', [
    ('', SIGN | 3),
    ('"denormal-fp-math"="preserve-sign,ieee"', SIGN),
    ('"denormal-fp-math"="positive-zero,ieee"', 0),
    ('"denormal-fp-math"="ieee,preserve-sign"', NAN),
    ('"denormal-fp-math"="ieee,positive-zero"', NAN),
    ('"denormal-fp-math-f32"="positive-zero"', SIGN | 3),
])
def test_binary64_remainder_honors_input_and_output_denormal_modes(attributes, expected):
    program = compile_ir(scalar_ir('0x0000000000000008', attributes))
    assert evaluate(program, (SIGN | 11,)) == ((expected,), set())


@pytest.mark.parametrize('constrained', [False, True])
def test_binary64_remainder_shapes_a_fixed_vector(constrained, tmp_path):
    typ = '<3 x double>'
    bits = '<3 x i64>'
    name = '@llvm.experimental.constrained.frem.v3f64'
    rhs = '<double -3.0, double 0x0000000000000003, double 0x7FF0000000000000>'
    declaration = f'declare {typ} {name}({typ}, {typ}, metadata, metadata)' if constrained else ''
    operation = (f'call {typ} {name}({typ} %a, {typ} {rhs}, metadata !"round.dynamic", '
                 'metadata !"fpexcept.ignore") strictfp' if constrained else f'frem {typ} %a, {rhs}')
    attributes = 'strictfp' if constrained else ''
    source = f'''{declaration}
    define {bits} @compute({bits} %x) {attributes} {{
        %a = bitcast {bits} %x to {typ}
        %r = {operation}
        %result = bitcast {typ} %r to {bits}
        ret {bits} %result
    }}'''
    with font(tmp_path, bitcode(source)) as machine:
        divisors = (0xc008000000000000, 3, INFINITY)
        for args in ((0xc01d000000000000, SIGN | 11, SIGN | 1), (0xc010000000000000, 0x7fefffffffffffff, INFINITY)):
            assert machine.invoke(*args) == tuple(reference(value, divisor) for value, divisor in zip(args,divisors))
        if constrained:
            assert machine.manifest['floating_bit_intrinsics'] == [name[1:]]


def test_vp_binary64_remainder_applies_mask_and_evl_to_literal_lanes():
    source = '''declare <2 x double> @llvm.vp.frem.v2f64(<2 x double>, <2 x double>, <2 x i1>, i32)
    define { i64, i64 } @compute(<2 x i64> %bits, <2 x i1> %mask, i32 %length, i1 %inspect_tail) {
        %input = bitcast <2 x i64> %bits to <2 x double>
        %values = call <2 x double> @llvm.vp.frem.v2f64(<2 x double> %input,
            <2 x double> <double -2.0, double poison>, <2 x i1> %mask, i32 %length)
        %result = bitcast <2 x double> %values to <2 x i64>
        %head = extractelement <2 x i64> %result, i32 0
        %tail = extractelement <2 x i64> %result, i32 1
        %observable_tail = select i1 %inspect_tail, i64 %tail, i64 0
        %first = insertvalue { i64, i64 } poison, i64 %head, 0
        %pair = insertvalue { i64, i64 } %first, i64 %observable_tail, 1
        ret { i64, i64 } %pair
    }'''
    program = compile_ir(bitcode(source))
    assert program.metadata['vp_intrinsics'] == ['llvm.vp.frem.v2f64']
    inputs = 0xc01d000000000000, INFINITY
    for other_mask, length in ((0, 1), (1, 1), (0, 2), (1, 2)):
        assert evaluate(program, (*inputs, 1, other_mask, length, 0)) == ((0xbff4000000000000, 0), set())
        assert 'trap.poison_result' in evaluate(program, (*inputs, 1, other_mask, length, 1))[1]
    for mask, length in ((0, 2), (1, 0)):
        assert 'trap.poison_result' in evaluate(program, (*inputs, mask, 0, length, 0))[1]
    assert 'trap.undefined_behavior' in evaluate(program, (*inputs, 1, 1, 3, 0))[1]


def test_binary64_remainder_propagates_poison_in_a_selected_vector_lane(tmp_path):
    source = '''define i64 @compute(i1 %lane) {
        %values = frem <2 x double> <double 7.0, double 0.0>, <double 2.0, double poison>
        %lane_number = zext i1 %lane to i32
        %selected = extractelement <2 x double> %values, i32 %lane_number
        %bits = bitcast double %selected to i64
        ret i64 %bits
    }'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == 0x3ff0000000000000
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


def widened_ir(variant, attributes='', flags='', *, width=64):
    element = {64:'double',80:'x86_fp80',128:'fp128'}[width]
    single,wide = ('<1 x float>',f'<1 x {element}>') if variant=='vp' else ('float',element)
    overload = f'f{width}'
    prefix = 'llvm.experimental.constrained'
    declarations, controls = '', ''
    if variant=='constrained':
        declarations = f'''declare {element} @{prefix}.fpext.{overload}.f32(float, metadata)
        declare {element} @{prefix}.frem.{overload}({element}, {element}, metadata, metadata)'''
        attributes = f'strictfp {attributes}'
        convert = lambda x: f'call {element} @{prefix}.fpext.{overload}.f32(float %{x}, metadata !"fpexcept.ignore") strictfp'
        operation = (f'call {element} @{prefix}.frem.{overload}({element} %ax, {element} %bx, '
                     'metadata !"round.dynamic", metadata !"fpexcept.ignore") strictfp')
    else:
        convert = lambda x: f'fpext {single} %{x} to {wide}'
        if variant=='vp':
            controls = ', i1 %enabled, i32 %evl'
            declarations = f'declare {wide} @llvm.vp.frem.v1{overload}({wide}, {wide}, <1 x i1>, i32)'
            operation = f'call {wide} @llvm.vp.frem.v1{overload}({wide} %ax, {wide} %bx, <1 x i1> %mask, i32 %evl)'
        else:
            operation = f'frem {flags}{wide} %ax, %bx'
    mask = '%mask = bitcast i1 %enabled to <1 x i1>' if variant=='vp' else ''
    return f'''{declarations}
    define i{width} @compute(i32 %x, i32 %y{controls}) {attributes} {{
        %a = bitcast i32 %x to {single}
        %b = bitcast i32 %y to {single}
        %ax = {convert('a')}
        %bx = {convert('b')}
        {mask}
        %out = {operation}
        %bits = bitcast {wide} %out to i{width}
        ret i{width} %bits
    }}'''


def widened_bits(bits):
    value = struct.unpack('>f',bits.to_bytes(4,'big'))[0]
    return int.from_bytes(struct.pack('>d',value),'big')


@pytest.mark.parametrize('variant',['ordinary','constrained','vp'])
def test_runtime_binary64_remainder_with_widened_operands(variant):
    attributes = '"denormal-fp-math"="positive-zero" "denormal-fp-math-f32"="ieee"'
    source = widened_ir(variant,attributes)
    program = compile_ir(bitcode(source) if variant!='ordinary' else source)
    args = (1,1) if variant=='vp' else ()
    rng = random.Random(432371)
    cases = [(0,0),(0x80000007,3),(0x80000006,3),(0x7f800000,3),
             (0x7fc00000,3),(0x80000000,0x7f800000),(0x7f7fffff,1)]
    cases += [(rng.getrandbits(32),rng.getrandbits(32)) for _ in range(32)]
    for a,b in cases:
        assert evaluate(program,(a,b,*args)) == ((reference(widened_bits(a),widened_bits(b)),),set())
    if variant=='vp':
        assert evaluate(program,(0x40e80000,0x40400000,0,1))[1] == {'trap.poison_result'}
        assert evaluate(program,(0x40e80000,0x40400000,1,0))[1] == {'trap.poison_result'}


def test_widened_remainder_uses_extension_denormals_and_arithmetic_poison():
    program = compile_ir(widened_ir('ordinary','"denormal-fp-math-f32"="preserve-sign"'))
    assert evaluate(program,(0x80000007,3)) == ((NAN,),set())
    flagged = compile_ir(widened_ir('ordinary',flags='nnan '))
    assert evaluate(flagged,(0x7fc00000,3))[1] == {'trap.poison_result'}


def test_binary64_remainder_requires_both_operands_widened_for_runtime_divisor():
    source = '''define i64 @compute(i64 %x, i32 %y) {
        %a = bitcast i64 %x to double
        %b = bitcast i32 %y to float
        %bx = fpext float %b to double
        %out = frem double %a, %bx
        %bits = bitcast double %out to i64
        ret i64 %bits
    }'''
    for unsupported in (scalar_ir('%b'),source):
        with pytest.raises(LLVMError, match='binary64 remainder requires literal divisors or two binary32 extensions'):
            compile_ir(unsupported)


def test_literal_binary64_remainder_is_subject_to_gate_budget():
    with pytest.raises(ResourceLimit, match='max_gates=64'):
        compile_ir(scalar_ir('3.0'),limits=Limits(max_gates=64))


def test_ordinary_binary64_remainder_preserves_the_strictfp_guard():
    with pytest.raises(LLVMError, match='strictfp floating remainder'):
        compile_ir(scalar_ir('2.0', 'strictfp'))
