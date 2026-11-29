# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Constrained floating predicates, exception status, and widening."""
import shutil
import subprocess
from itertools import product

import pytest

from test_llvm import LLVMError, WasmTrap, compile_ir, font
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_floating_compare import PREDICATES, predicate_mask_ir
from test_floating_convert import convert_ir, double_bits
from test_vectors import native_vector


def constrained_predicate_mask_ir(op, width):
    typ = {16: 'half', 32: 'float', 64: 'double'}[width]
    intrinsic = f'@llvm.experimental.constrained.{op}.f{width}'
    lines = [
        f'declare i1 {intrinsic}({typ}, {typ}, metadata, metadata)',
        f'define i14 @compute(i{width} %a, i{width} %b) strictfp {{',
        f'%left = bitcast i{width} %a to {typ}',
        f'%right = bitcast i{width} %b to {typ}',
    ]
    previous = '0'
    for index, predicate in enumerate(PREDICATES[1:-1]):
        lines.extend([
            f'%test{index} = call i1 {intrinsic}({typ} %left, {typ} %right, '
            f'metadata !"{predicate}", metadata !"fpexcept.ignore") strictfp',
            f'%bit{index} = zext i1 %test{index} to i14',
            f'%shift{index} = shl i14 %bit{index}, {index}',
            f'%mask{index} = or i14 {previous}, %shift{index}',
        ])
        previous = f'%mask{index}'
    return '\n'.join(lines + [f'ret i14 {previous}', '}'])


@pytest.mark.parametrize('width,binary', [(16, False), (16, True), (32, False), (64, True)])
@pytest.mark.parametrize('op', ['fcmp', 'fcmps'])
def test_constrained_predicates_against_native(op, width, binary, tmp_path):
    source = constrained_predicate_mask_ir(op, width)
    with native_vector(tmp_path, predicate_mask_ir(width)) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=True
    ) as machine:
        assert machine.manifest['floating_bit_intrinsics'] == [f'llvm.experimental.constrained.{op}.f{width}']
        for a, b in product(payloads(width), repeat=2):
            assert machine.invoke(a, b) == (native(a, b) & 0x7ffe) >> 1, (op, hex(a), hex(b))


@pytest.mark.parametrize('op,width,binary,attributes,subnormal_equals_zero', [
    ('fcmp', 16, False, '"denormal-fp-math"="dynamic,ieee" "denormal-fp-math-f32"="dynamic"', 0),
    ('fcmps', 16, True, '"denormal-fp-math"="dynamic,preserve-sign" "denormal-fp-math-f32"="ieee"', 1),
    ('fcmp', 32, True, '"denormal-fp-math"="ieee,preserve-sign"', 1),
    ('fcmps', 64, True, '"denormal-fp-math"="ieee,preserve-sign"', 1),
])
def test_vector_compare_uses_static_denormal_mode_and_lane_poison(
    op, width, binary, attributes, subnormal_equals_zero, tmp_path,
):
    typ = {16: 'half', 32: 'float', 64: 'double'}[width]
    floats, ints = f'<3 x {typ}>', f'<3 x i{width}>'
    intrinsic = f'@llvm.experimental.constrained.{op}.v3f{width}'
    source = f'''declare <3 x i1> {intrinsic}({floats}, {floats}, metadata, metadata)
define i1 @compute({ints} %bits, i32 %lane) strictfp {attributes} {{
  %a = bitcast {ints} %bits to {floats}
  %b = insertelement {floats} %a, {typ} poison, i32 2
  %cmp = call <3 x i1> {intrinsic}({floats} %b, {floats} zeroinitializer,
      metadata !"oeq", metadata !"fpexcept.ignore") strictfp
  %r = extractelement <3 x i1> %cmp, i32 %lane
  ret i1 %r
}}'''
    with font(tmp_path, bitcode(source) if binary else source, optimize=True) as machine:
        assert machine.manifest['floating_bit_intrinsics'] == [intrinsic[1:]]
        args = 1, 1 << (width - 1) | 1, 0
        assert machine.invoke(*args, 0) == subnormal_equals_zero
        assert machine.invoke(*args, 1) == subnormal_equals_zero
        assert machine.invoke(payloads(width)[7], 1 << (width - 1), 0, 0) == 0
        assert machine.invoke(payloads(width)[7], 1 << (width - 1), 0, 1) == 1
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(*args, 2)


@pytest.mark.parametrize('op,binary', [('fcmp', False), ('fcmps', True)])
@pytest.mark.parametrize('noundef', [False, True])
def test_constrained_half_comparison_checks_class_before_flushing_subnormals(op, binary, noundef, tmp_path):
    intrinsic = f'@llvm.experimental.constrained.{op}.v2f16'
    attrs = 'nofpclass(nan zero)' + (' noundef' if noundef else '')
    source = f'''declare <2 x i1> {intrinsic}(<2 x half>, <2 x half>, metadata, metadata)
define i1 @compute(<2 x i16> %bits, i1 %lane) strictfp "denormal-fp-math"="ieee,positive-zero" {{
  %a = bitcast <2 x i16> %bits to <2 x half>
  %cmp = call <2 x i1> {intrinsic}(<2 x half> {attrs} %a, <2 x half> zeroinitializer,
      metadata !"oeq", metadata !"fpexcept.ignore") strictfp
  %result = extractelement <2 x i1> %cmp, i1 %lane
  ret i1 %result
}}'''
    with font(tmp_path, bitcode(source) if binary else source, optimize=True) as machine:
        for lane in (0, 1):
            assert machine.invoke(0x0001, 0x8001, lane) == 1
        for forbidden in (0x0000, 0x8000, 0x7C01, 0xFE01):
            if noundef:
                with pytest.raises(WasmTrap, match='undefined_behavior'):
                    machine.invoke(0x0001, forbidden, 0)
            else:
                assert machine.invoke(0x0001, forbidden, 0) == 1
                with pytest.raises(WasmTrap, match='poison_result'):
                    machine.invoke(0x0001, forbidden, 1)


@pytest.mark.parametrize('op,binary', [('fcmp', False), ('fcmps', True)])
@pytest.mark.parametrize('predicate', ['ord', 'uno'])
def test_constrained_half_nan_predicates_with_dynamic_denormals(op, binary, predicate, tmp_path):
    intrinsic = f'@llvm.experimental.constrained.{op}.f16'
    source = f'''declare i1 {intrinsic}(half, half, metadata, metadata)
define i1 @compute(i16 %left, i16 %right) strictfp "denormal-fp-math"="ieee,dynamic" {{
  %a = bitcast i16 %left to half
  %b = bitcast i16 %right to half
  %cmp = call i1 {intrinsic}(half %a, half %b, metadata !"{predicate}",
      metadata !"fpexcept.ignore") strictfp
  ret i1 %cmp
}}'''
    with font(tmp_path, bitcode(source) if binary else source, optimize=True) as machine:
        for left, right, unordered in (
            (0x0001, 0x8001, False),
            (0x03FF, 0xFC00, False),
            (0x0000, 0x7C01, True),
            (0xFE01, 0x8000, True),
        ):
            assert machine.invoke(left, right) == int(unordered == (predicate == 'uno'))


def test_constrained_half_vector_nan_predicate_with_dynamic_denormals_preserves_poison(tmp_path):
    source = '''declare <2 x i1> @llvm.experimental.constrained.fcmps.v2f16(
    <2 x half>, <2 x half>, metadata, metadata)
define i1 @compute(<2 x i16> %bits, i1 %lane) strictfp "denormal-fp-math"="dynamic" {
  %a = bitcast <2 x i16> %bits to <2 x half>
  %cmp = call <2 x i1> @llvm.experimental.constrained.fcmps.v2f16(
      <2 x half> %a, <2 x half> <half 0.0, half poison>,
      metadata !"uno", metadata !"fpexcept.ignore") strictfp
  %result = extractelement <2 x i1> %cmp, i1 %lane
  ret i1 %result
}'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(0x8001, 0, 0) == 0
        assert machine.invoke(0x7C01, 0, 0) == 1
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x8001, 0, 1)


@pytest.mark.parametrize('op,binary', [('fcmp', False), ('fcmps', True)])
@pytest.mark.parametrize('same_operand', [False, True])
def test_constrained_half_dynamic_denormals_with_invariant_operands(op, binary, same_operand, tmp_path):
    source = constrained_predicate_mask_ir(op, 16).replace('strictfp {', 'strictfp "denormal-fp-math"="dynamic" {')
    if same_operand:
        source = source.replace('half %right, metadata', 'half %left, metadata')
    else:
        # The right operand can still be a subnormal when the left cannot.
        source = source.replace('%left = bitcast i16 %a to half',
                                '%a.bits = or i16 %a, 1024\n%left = bitcast i16 %a.bits to half')
    with native_vector(tmp_path, predicate_mask_ir(16)) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=True
    ) as machine:
        for left, right in product(payloads(16), repeat=2):
            expected = native(left, left) if same_operand else native(left | 1024, right)
            assert machine.invoke(left, right) == (expected & 0x7ffe) >> 1


@pytest.mark.parametrize('mode', ['dynamic', 'preserve-sign', 'positive-zero', 'ieee'])
def test_constrained_half_vector_comparison_with_invariant_subnormal(mode, tmp_path):
    source = f'''declare <3 x i1> @llvm.experimental.constrained.fcmps.v3f16(
    <3 x half>, <3 x half>, metadata, metadata)
define i1 @compute(i16 %bits, i2 %lane) strictfp "denormal-fp-math"="ieee,{mode}" {{
  %input = bitcast i16 %bits to half
  %a = insertelement <3 x half> <half 0xH8001, half poison, half undef>, half %input, i32 2
  %cmp = call <3 x i1> @llvm.experimental.constrained.fcmps.v3f16(
      <3 x half> %a, <3 x half> <half 0xH83FF, half 0xH0001, half 0xH7C01>,
      metadata !"oge", metadata !"fpexcept.ignore") strictfp
  %result = extractelement <3 x i1> %cmp, i2 %lane
  ret i1 %result
}}'''
    with font(tmp_path, source, optimize=True) as machine:
        assert machine.invoke(0x8001, 0) == 1
        assert machine.invoke(0x8001, 2) == 0
        assert machine.invoke(0xFE01, 2) == 0
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x8001, 1)
    if mode == 'dynamic':
        # The two negative subnormals are ordered before flushing but equal after it.
        with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
            compile_ir(source.replace('!"oge"', '!"ogt"'), optimize=True)


@pytest.mark.parametrize('op,left_attrs,right_attrs,right_subnormal_allowed', [
    ('fcmp', 'nofpclass(sub)', 'nofpclass(sub)', False),
    ('fcmps', 'nofpclass(sub zero)', '', True),
])
def test_constrained_half_dynamic_denormals_use_call_class_contracts(
    op, left_attrs, right_attrs, right_subnormal_allowed, tmp_path,
):
    intrinsic = f'@llvm.experimental.constrained.{op}.v2f16'
    source = f'''declare <2 x i1> {intrinsic}(<2 x half>, <2 x half>, metadata, metadata)
define i1 @compute(<2 x i16> %left, <2 x i16> %right, i1 %lane)
    strictfp "denormal-fp-math"="ieee,dynamic" {{
  %a = bitcast <2 x i16> %left to <2 x half>
  %b = bitcast <2 x i16> %right to <2 x half>
  %cmp = call <2 x i1> {intrinsic}(<2 x half> {left_attrs} %a, <2 x half> {right_attrs} %b,
      metadata !"ugt", metadata !"fpexcept.ignore") strictfp
  %result = extractelement <2 x i1> %cmp, i1 %lane
  ret i1 %result
}}'''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(0x3C00, 0x7C01, 0x4000, 0x3C00, 0) == 0
        assert machine.invoke(0x3C00, 0x7C01, 0x4000, 0x3C00, 1) == 1
        assert machine.invoke(0x3C00, 0x8001, 0x0000, 0x4000, 0) == 1
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x3C00, 0x8001, 0x0000, 0x4000, 1)
        if right_subnormal_allowed:
            assert machine.invoke(0x3C00, 0xC000, 0x0001, 0x4000, 0) == 1
        else:
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(0x3C00, 0xC000, 0x0001, 0x4000, 0)
    # One operand may now be subnormal and the other may be zero.
    denormal_dependent = source.replace('nofpclass(sub zero)', 'nofpclass(sub)')
    if not right_subnormal_allowed:
        denormal_dependent = source.replace('nofpclass(sub) %b', '%b')
    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(denormal_dependent, optimize=True)


@pytest.mark.parametrize('op,behavior,quiet_invalid', [('fcmp', 'strict', 0), ('fcmps', 'maytrap', 1)])
@pytest.mark.parametrize('return_contract', ['definition', 'call'])
def test_dynamic_half_comparison_uses_operand_class_contracts(op, behavior, quiet_invalid, return_contract, tmp_path):
    intrinsic = f'@llvm.experimental.constrained.{op}.v2f16'
    definition = 'nofpclass(sub) ' if return_contract=='definition' else ''
    call = 'nofpclass(sub) ' if return_contract=='call' else ''
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare <2 x i1> {intrinsic}(<2 x half>, <2 x half>, metadata, metadata)
    define internal {definition}<2 x half> @from_bits(<2 x i16> %value) {{
      %result = bitcast <2 x i16> %value to <2 x half>
      ret <2 x half> %result
    }}
    define i8 @compute(<2 x half> nofpclass(sub) %left, <2 x i16> %bits, i1 %lane)
        strictfp "denormal-fp-math"="dynamic" {{
      %right = call {call}<2 x half> @from_bits(<2 x i16> %bits)
      %cmp = call <2 x i1> {intrinsic}(<2 x half> %left, <2 x half> %right,
          metadata !"oeq", metadata !"fpexcept.{behavior}") strictfp
      %equal = extractelement <2 x i1> %cmp, i1 %lane
      %result = zext i1 %equal to i8
      %status = call i32 @fetestexcept(i32 1)
      %invalid = trunc i32 %status to i8
      %flag = shl i8 %invalid, 1
      %output = or i8 %result, %flag
      ret i8 %output
    }}
    '''
    with font(tmp_path, bitcode(source), function='compute', float_entry=True, optimize=True) as machine:
        assert machine.invoke(0x0000, 0x3C00, 0x8000, 0x4000, 0) == 1
        assert machine.invoke(0x0000, 0x3C00, 0x8000, 0x4000, 1) == 0
        assert machine.invoke(0x3C00, 0x7E01, 0x3C00, 0x0000, 0) == 1 | (quiet_invalid << 1)
        assert machine.invoke(0x3C00, 0xFC01, 0x3C00, 0x0000, 0) == 3
        # Neither lane's signaling NaN raises invalid when its partner is poison.
        assert machine.invoke(0x3C00, 0x7C01, 0x3C00, 0x8001, 0) == 1
        assert machine.invoke(0x3C00, 0x8001, 0x3C00, 0x7C01, 0) == 1
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x3C00, 0x3C00, 0x3C00, 0x0001, 1)
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x3C00, 0x0001, 0x3C00, 0x3C00, 1)
    # The right operand may now be subnormal while the left is zero.
    dependent = source.replace('nofpclass(sub) <2 x half>', '<2 x half>')
    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(dependent, function='compute', float_entry=True, optimize=True)


def test_dynamic_half_comparison_of_values_produced_from_integers(tmp_path):
    source = '''
    declare half @llvm.experimental.constrained.sitofp.f16.i8(i8, metadata, metadata)
    declare half @llvm.experimental.constrained.uitofp.f16.i8(i8, metadata, metadata)
    declare i1 @llvm.experimental.constrained.fcmp.f16(half, half, metadata, metadata)
    define i1 @compute(i8 %signed, i8 %unsigned) strictfp "denormal-fp-math"="dynamic" {
      %left = call half @llvm.experimental.constrained.sitofp.f16.i8(i8 %signed,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %right = call half @llvm.experimental.constrained.uitofp.f16.i8(i8 %unsigned,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %cmp = call i1 @llvm.experimental.constrained.fcmp.f16(half %left, half %right,
          metadata !"oeq", metadata !"fpexcept.strict") strictfp
      ret i1 %cmp
    }
    '''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0, 0) == 1
        assert machine.invoke(127, 127) == 1
        assert machine.invoke(127, 128) == 0
        assert machine.invoke(255, 255) == 0
        assert machine.invoke(128, 0) == 0


def test_dynamic_half_comparison_uses_defined_literal_lane_classes(tmp_path):
    source = '''
    declare <4 x i1> @llvm.experimental.constrained.fcmp.v4f16(<4 x half>, <4 x half>, metadata, metadata)
    define i1 @compute(<4 x half> nofpclass(sub) %left, i2 %lane) strictfp "denormal-fp-math"="dynamic" {
      %cmp = call <4 x i1> @llvm.experimental.constrained.fcmp.v4f16(
          <4 x half> %left, <4 x half> <half -0.0, half 0xH3C00, half poison, half undef>,
          metadata !"oeq", metadata !"fpexcept.ignore") strictfp
      %result = extractelement <4 x i1> %cmp, i2 %lane
      ret i1 %result
    }
    '''
    with font(tmp_path, bitcode(source), float_entry=True, optimize=True) as machine:
        for lane in (0, 1, 3):
            assert machine.invoke(0x0000, 0x3C00, 0x7E01, 0x8000, lane) == 1
            assert machine.invoke(0x3C00, 0x7E01, 0x0000, 0xBC00, lane) == 0
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x0000, 0x3C00, 0x0000, 0x8000, 2)
    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(source.replace('half -0.0', 'half 0xH8001'), float_entry=True, optimize=True)


@pytest.mark.parametrize('op,predicate,forbidden,swap,expected', [
    ('fcmp', 'ogt', 'psub', False, 0),
    ('fcmps', 'uge', 'nsub', False, 1),
    ('fcmps', 'ult', 'psub', True, 0),
    ('fcmp', 'ole', 'nsub', True, 1),
])
def test_dynamic_half_comparison_uses_signed_subnormal_contracts(
    op, predicate, forbidden, swap, expected, tmp_path,
):
    intrinsic = f'@llvm.experimental.constrained.{op}.v2f16'
    behavior = 'strict' if op == 'fcmp' else 'maytrap'
    argument = f'<2 x half> nofpclass({forbidden}) %a'
    zero = '<2 x half> <half 0.0, half -0.0>'
    lhs, rhs = (zero, argument) if swap else (argument, zero)
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare <2 x i1> {intrinsic}(<2 x half>, <2 x half>, metadata, metadata)
    define i8 @compute(<2 x i16> %bits, i1 %lane) strictfp "denormal-fp-math"="dynamic" {{
      %a = bitcast <2 x i16> %bits to <2 x half>
      %cmp = call <2 x i1> {intrinsic}({lhs}, {rhs}, metadata !"{predicate}",
          metadata !"fpexcept.{behavior}") strictfp
      %lane_cmp = extractelement <2 x i1> %cmp, i1 %lane
      %result = zext i1 %lane_cmp to i8
      %status = call i32 @fetestexcept(i32 1)
      %invalid = trunc i32 %status to i8
      %flag = shl i8 %invalid, 1
      %output = or i8 %result, %flag
      ret i8 %output
    }}
    '''
    with font(tmp_path, bitcode(source) if swap else source, optimize=True) as machine:
        allowed = 0x8001 if forbidden == 'psub' else 0x0001
        excluded = allowed ^ 0x8000
        nan_result = int(predicate.startswith('u'))
        assert machine.invoke(allowed, excluded, 0) == expected
        assert machine.invoke(excluded, allowed, 1) == expected
        assert machine.invoke(allowed, 0x7E01, 0) == expected | (int(op == 'fcmps') << 1)
        assert machine.invoke(allowed, 0x7C01, 1) == nan_result | 2
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(allowed, excluded, 1)

    # Allowing the opposite sign makes the relation against zero mode-dependent.
    opposite = 'nsub' if forbidden == 'psub' else 'psub'
    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(source.replace(f'nofpclass({forbidden})', f'nofpclass({opposite})'), optimize=True)


@pytest.mark.parametrize('op,behavior,vector', [
    ('fcmp', 'strict', False),
    ('fcmp', 'ignore', False),
    ('fcmps', 'maytrap', True),
])
def test_dynamic_half_comparison_uses_subnormal_control_guard(op, behavior, vector, tmp_path):
    floating = '<2 x half>' if vector else 'half'
    bits = '<2 x i16>' if vector else 'i16'
    predicate = '<2 x i1>' if vector else 'i1'
    suffix = 'v2f16' if vector else 'f16'
    reducer = 'declare i1 @llvm.vector.reduce.or.v2i1(<2 x i1>)' if vector else ''
    reduction = ('%skip = call i1 @llvm.vector.reduce.or.v2i1(<2 x i1> %subnormal)'
                 if vector else '%skip = or i1 %subnormal, false')
    lane = ('%equal = extractelement <2 x i1> %cmp, i1 %lane'
            if vector else '%equal = or i1 %cmp, false')
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    {reducer}
    declare i32 @fetestexcept(i32)
    declare {predicate} @llvm.is.fpclass.{suffix}({floating}, i32 immarg)
    declare {predicate} @llvm.experimental.constrained.{op}.{suffix}(
        {floating}, {floating}, metadata, metadata)
    define i8 @compute({bits} %left, {bits} %right{', i1 %lane' if vector else ''})
        strictfp "denormal-fp-math"="dynamic" {{
    entry:
        %a = bitcast {bits} %left to {floating}
        %b = bitcast {bits} %right to {floating}
        %a_subnormal = call {predicate} @llvm.is.fpclass.{suffix}({floating} %a, i32 144)
        %b_subnormal = call {predicate} @llvm.is.fpclass.{suffix}({floating} %b, i32 144)
        %subnormal = or {predicate} %a_subnormal, %b_subnormal
        {reduction}
        br i1 %skip, label %read, label %compare
    compare:
        %cmp = call {predicate} @llvm.experimental.constrained.{op}.{suffix}(
            {floating} %a, {floating} %b, metadata !"oeq", metadata !"fpexcept.{behavior}") strictfp
        {lane}
        br label %read
    read:
        %value = phi i1 [ false, %entry ], [ %equal, %compare ]
        %result = zext i1 %value to i8
        %status = call i32 @fetestexcept(i32 1)
        %invalid = trunc i32 %status to i8
        %flag = shl i8 %invalid, 1
        %output = or i8 %result, %flag
        ret i8 %output
    }}
    '''
    with font(tmp_path, bitcode(source) if vector else source, optimize=True) as machine:
        for left, right, output in (
            (0x8000, 0, 1),
            (0x3C00, 0x3C00, 1),
            (0x3C00, 0x4000, 0),
            (0x0001, 0x0001, 0),
            (0x8001, 0x7C01, 0),
            (0x7C01, 0x3C00, 0 if behavior == 'ignore' else 2),
            (0x7E01, 0x3C00, 2 if op == 'fcmps' else 0),
        ):
            inputs = (left, 0, right, 0, 0) if vector else (left, right)
            assert machine.invoke(*inputs) == output
        if vector:
            assert machine.invoke(0x3C00, 0x7C01, 0x3C00, 0x4000, 0) == 3
            assert machine.invoke(0x3C00, 0x8001, 0x3C00, 0x4000, 0) == 0

    # The reversed guard permits comparisons of a subnormal with a zero.
    unguarded = source.replace('label %read, label %compare', 'label %compare, label %read')
    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(unguarded, optimize=True)


def test_dynamic_half_comparison_allows_subnormals_against_guarded_exponent(tmp_path):
    source = '''
    declare i1 @llvm.experimental.constrained.fcmp.f16(half, half, metadata, metadata)
    define i1 @compute(i16 %left, i16 %right) strictfp "denormal-fp-math"="dynamic" {
    entry:
        %exponent = and i16 %right, 31744
        %nonzero = icmp ne i16 %exponent, 0
        br i1 %nonzero, label %compare, label %skip
    compare:
        %a = bitcast i16 %left to half
        %b = bitcast i16 %right to half
        %cmp = call i1 @llvm.experimental.constrained.fcmp.f16(
            half %a, half %b, metadata !"ogt", metadata !"fpexcept.ignore") strictfp
        ret i1 %cmp
    skip:
        ret i1 false
    }
    '''
    with font(tmp_path, source, optimize=True) as machine:
        assert machine.invoke(0x8001, 0x8400) == 1
        assert machine.invoke(0x0001, 0x0400) == 0
        assert machine.invoke(0x8000, 0xFC00) == 1
        assert machine.invoke(0x3C00, 0x7E00) == 0
        assert machine.invoke(0x3C00, 0x0001) == 0


@pytest.mark.parametrize('op,behavior,quiet_invalid', [('fcmp', 'strict', 0), ('fcmps', 'maytrap', 1)])
@pytest.mark.parametrize('flow', ['extract', 'shuffle', 'composed_shuffle', 'insert_and_join',
                                  'scalar_select', 'vector_select', 'integer_casts', 'lane_bitcast'])
def test_dynamic_half_comparison_checks_only_demanded_lanes(op, behavior, quiet_invalid, flow, tmp_path):
    intrinsic = f'@llvm.experimental.constrained.{op}.v3f16'
    projections = {
        'extract': '''%low = extractelement <3 x i1> %cmp, i32 0
          %high = extractelement <3 x i1> %cmp, i32 2''',
        'shuffle': '''%subset = shufflevector <3 x i1> zeroinitializer, <3 x i1> %cmp, <2 x i32> <i32 3, i32 5>
          %low = extractelement <2 x i1> %subset, i32 0
          %high = extractelement <2 x i1> %subset, i32 1''',
        'composed_shuffle': '''%reversed = shufflevector <3 x i1> %cmp, <3 x i1> poison, <3 x i32> <i32 2, i32 1, i32 0>
          %subset = shufflevector <3 x i1> %reversed, <3 x i1> poison, <2 x i32> <i32 2, i32 0>
          %low = extractelement <2 x i1> %subset, i32 0
          %high = extractelement <2 x i1> %subset, i32 1''',
        'insert_and_join': '''%reversed = shufflevector <3 x i1> %cmp, <3 x i1> poison, <3 x i32> <i32 2, i32 1, i32 0>
          %copy = extractelement <3 x i1> %reversed, i32 0
          %replaced = insertelement <3 x i1> %reversed, i1 %copy, i32 1
          br i1 %poison, label %freeze, label %join
        freeze:
          %frozen = freeze <3 x i1> %replaced
          br label %join
        join:
          %merged = phi <3 x i1> [ %replaced, %entry ], [ %frozen, %freeze ]
          %selected = select i1 %poison, <3 x i1> %merged, <3 x i1> %replaced
          %low = extractelement <3 x i1> %selected, i32 2
          %high = extractelement <3 x i1> %selected, i32 1''',
        'scalar_select': '''%invariant = shufflevector <3 x i1> %cmp, <3 x i1> poison, <2 x i32> <i32 0, i32 2>
          %sensitive = shufflevector <3 x i1> %cmp, <3 x i1> poison, <2 x i32> <i32 0, i32 1>
          %selected = select i1 true, <2 x i1> %invariant, <2 x i1> %sensitive
          %low = extractelement <2 x i1> %selected, i32 0
          %high = extractelement <2 x i1> %selected, i32 1''',
        'vector_select': '''%swapped = shufflevector <3 x i1> %cmp, <3 x i1> poison, <3 x i32> <i32 0, i32 2, i32 1>
          %selected = select <3 x i1> <i1 true, i1 false, i1 poison>, <3 x i1> %cmp, <3 x i1> %swapped
          %low = extractelement <3 x i1> %selected, i32 0
          %known_high = extractelement <3 x i1> %selected, i32 1
          %poison_lane = extractelement <3 x i1> %selected, i32 2
          %frozen = freeze i1 %poison_lane
          %high = or i1 %known_high, %frozen''',
        'integer_casts': '''%wide = zext <3 x i1> %cmp to <3 x i32>
          %narrow = trunc <3 x i32> %wide to <3 x i8>
          %low_byte = extractelement <3 x i8> %narrow, i32 0
          %high_byte = extractelement <3 x i8> %narrow, i32 2
          %low = trunc i8 %low_byte to i1
          %high = trunc i8 %high_byte to i1''',
        'lane_bitcast': '''%wide = sext <3 x i1> %cmp to <3 x i16>
          %payload = bitcast <3 x i16> %wide to <3 x half>
          %low_half = extractelement <3 x half> %payload, i32 0
          %high_half = extractelement <3 x half> %payload, i32 2
          %low_bits = bitcast half %low_half to i16
          %high_bits = bitcast half %high_half to i16
          %low = trunc i16 %low_bits to i1
          %high = trunc i16 %high_bits to i1''',
    }
    observe_subnormal_sensitive_lane = {
        'extract': ('%cmp, i32 2', '%cmp, i32 1'),
        'shuffle': ('i32 3, i32 5', 'i32 3, i32 4'),
        'composed_shuffle': ('i32 2, i32 0>', 'i32 2, i32 1>'),
        'insert_and_join': ('i1 %copy, i32 1', 'i1 %copy, i32 0'),
        'scalar_select': ('select i1 true', 'select i1 false'),
        'vector_select': ('i1 false, i1 poison>', 'i1 true, i1 poison>'),
        'integer_casts': ('%narrow, i32 2', '%narrow, i32 1'),
        'lane_bitcast': ('%payload, i32 2', '%payload, i32 1'),
    }
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare <3 x i1> {intrinsic}(<3 x half>, <3 x half>, metadata, metadata)
    define i8 @compute(<3 x i16> %bits, i1 %poison) strictfp "denormal-fp-math"="dynamic" {{
    entry:
      %a = bitcast <3 x i16> %bits to <3 x half>
      %middle = extractelement <3 x half> %a, i32 1
      %value = select i1 %poison, half poison, half %middle
      %input = insertelement <3 x half> %a, half %value, i32 1
      %cmp = call <3 x i1> {intrinsic}(
          <3 x half> %input, <3 x half> <half 1.0, half 0.0, half 2.0>,
          metadata !"oeq", metadata !"fpexcept.{behavior}") strictfp
      {projections[flow]}
      %a_bit = zext i1 %low to i8
      %b_bit = zext i1 %high to i8
      %high_bit = shl i8 %b_bit, 1
      %mask = or i8 %a_bit, %high_bit
      %status = call i32 @fetestexcept(i32 1)
      %invalid = trunc i32 %status to i8
      %flag = shl i8 %invalid, 2
      %output = or i8 %mask, %flag
      ret i8 %output
    }}
    '''
    with font(tmp_path, bitcode(source) if op == 'fcmps' else source, optimize=True) as machine:
        assert machine.invoke(0x3C00, 0x0001, 0x4000, 0) == 3
        assert machine.invoke(0x3C00, 0x8001, 0x3C00, 0) == 1
        assert machine.invoke(0x4000, 0x7E01, 0x4000, 0) == 2 | (quiet_invalid << 2)
        assert machine.invoke(0x4000, 0x7C01, 0x4000, 0) == 6
        assert machine.invoke(0x4000, 0x7C01, 0x4000, 1) == 2

    middle = source.replace(*observe_subnormal_sensitive_lane[flow])
    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(middle, optimize=True)
    if flow == 'extract':
        variable = source.replace('i1 %poison)', 'i1 %poison, i32 %index)').replace(
            '%cmp, i32 2', '%cmp, i32 %index')
        with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
            compile_ir(variable, optimize=True)
    if flow == 'vector_select':
        defined = source.replace('i1 false, i1 poison>', 'i1 false, i1 false>')
        with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
            compile_ir(defined, optimize=True)


@pytest.mark.parametrize('op,behavior,quiet_invalid', [('fcmp', 'strict', 0), ('fcmps', 'maytrap', 1)])
@pytest.mark.parametrize('flow', ['project', 'skip_field', 'overwrite'])
def test_dynamic_half_comparison_routes_demand_through_aggregate(op, behavior, quiet_invalid, flow, tmp_path):
    intrinsic = f'@llvm.experimental.constrained.{op}.v2f16'
    aggregate = '[2 x {<2 x i1>, i8}]'
    member, lane, overwrite = int(flow == 'skip_field'), int(flow != 'project'), int(flow != 'overwrite')
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare <2 x i1> {intrinsic}(<2 x half>, <2 x half>, metadata, metadata)
    define i8 @compute(<2 x i16> %bits, i1 %use_comparison, i1 %poison) strictfp "denormal-fp-math"="dynamic" {{
      %values = bitcast <2 x i16> %bits to <2 x half>
      %first = extractelement <2 x half> %values, i32 0
      %maybe_poison = select i1 %poison, half poison, half %first
      %input = insertelement <2 x half> %values, half %maybe_poison, i32 0
      %cmp = call <2 x i1> {intrinsic}(
          <2 x half> %input, <2 x half> <half 1.0, half 0.0>,
          metadata !"oeq", metadata !"fpexcept.{behavior}") strictfp
      %nested = insertvalue {aggregate} zeroinitializer, <2 x i1> %cmp, 0, 0
      %selected = insertvalue {aggregate} %nested, {{<2 x i1>, i8}} zeroinitializer, {overwrite}
      %chosen = select i1 %use_comparison, {aggregate} %selected, {aggregate} zeroinitializer
      %field = extractvalue {aggregate} %chosen, {member}
      %pair = extractvalue {{<2 x i1>, i8}} %field, 0
      %bit = extractelement <2 x i1> %pair, i32 {lane}
      %result = zext i1 %bit to i8
      %status = call i32 @fetestexcept(i32 1)
      %invalid = trunc i32 %status to i8
      %flag = shl i8 %invalid, 1
      %output = or i8 %result, %flag
      ret i8 %output
    }}
    '''
    observed = {
        'project': ('%pair, i32 0', '%pair, i32 1'),
        'skip_field': ('%chosen, 1', '%chosen, 0'),
        'overwrite': ('%nested, {<2 x i1>, i8} zeroinitializer, 0', '%nested, {<2 x i1>, i8} zeroinitializer, 1'),
    }
    live = source.replace(*observed[flow])
    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(live, optimize=True)

    with font(tmp_path, bitcode(source) if op == 'fcmps' else source, optimize=True) as machine:
        result = int(flow == 'project')
        assert machine.invoke(0x3C00, 0x0001, 1, 0) == result
        assert machine.invoke(0x3C00, 0x8001, 0, 0) == 0
        assert machine.invoke(0x3C00, 0x7E01, 1, 0) == result | (quiet_invalid << 1)
        assert machine.invoke(0x3C00, 0x7C01, 1, 0) == result | 2
        assert machine.invoke(0x3C00, 0x7C01, 0, 1) == 2
        if flow == 'project':
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(0x3C00, 0x0001, 1, 1)
        else:
            assert machine.invoke(0x3C00, 0x0001, 1, 1) == 0


@pytest.mark.parametrize('op,quiet_invalid', [('fcmp', 0), ('fcmps', 1)])
def test_dynamic_half_comparison_controlling_nested_aggregate(op, quiet_invalid, tmp_path):
    aggregate = '{i8, [2 x {<2 x i8>}]}'
    true_value = '{i8 1, [2 x {<2 x i8>}] [{<2 x i8>} {<2 x i8> <i8 3, i8 5>}, {<2 x i8>} zeroinitializer]}'
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare i1 @llvm.experimental.constrained.{op}.f16(half, half, metadata, metadata)
    define i8 @compute(i16 %bits, i1 %poison) strictfp "denormal-fp-math"="ieee,dynamic" {{
      %value = bitcast i16 %bits to half
      %input = select i1 %poison, half poison, half %value
      %cmp = call i1 @llvm.experimental.constrained.{op}.f16(
          half %input, half 0.0, metadata !"oeq", metadata !"fpexcept.strict") strictfp
      %selected = select i1 %cmp, {aggregate} {true_value}, {aggregate} zeroinitializer
      %updated = insertvalue {aggregate} %selected, <2 x i8> <i8 6, i8 8>, 1, 1, 0
      %field = extractvalue {aggregate} %updated, 1, 0, 0
      %value_out = extractelement <2 x i8> %field, i32 1
      %status = call i32 @fetestexcept(i32 1)
      %invalid = trunc i32 %status to i8
      %flag = shl i8 %invalid, 6
      %output = or i8 %flag, %value_out
      ret i8 %output
    }}
    '''

    def ir(text):
        return bitcode(text) if op == 'fcmps' else text

    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(ir(source), optimize=True)
    for mode, expected in [('ieee', 0), ('positive-zero', 5)]:
        with font(tmp_path, ir(source.replace('ieee,dynamic', f'ieee,{mode}')), optimize=True) as machine:
            assert machine.invoke(1, 0) == expected
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(1, 1)

    overwritten = source.replace('%updated, 1, 0, 0', '%updated, 1, 1, 0')
    with font(tmp_path, ir(overwritten), optimize=True) as machine:
        assert machine.invoke(1, 0) == 8
        assert machine.invoke(0x7e01, 0) == 8 | (quiet_invalid << 6)
        assert machine.invoke(0x7c01, 0) == 72
        assert machine.invoke(0x7c01, 1) == 8


@pytest.mark.parametrize('op,quiet_invalid', [('fcmp', 0), ('fcmps', 1)])
@pytest.mark.parametrize('bitwise,decisive,neutral', [('and', 'false', 'true'), ('or', 'true', 'false')])
def test_dynamic_half_comparison_with_constant_boolean_mask(op, quiet_invalid, bitwise, decisive, neutral, tmp_path):
    intrinsic = f'@llvm.experimental.constrained.{op}.v3f16'
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare <3 x i1> {intrinsic}(<3 x half>, <3 x half>, metadata, metadata)
    define i8 @compute(<3 x i16> %bits, i1 %poison) strictfp "denormal-fp-math"="ieee,dynamic" {{
      %values = bitcast <3 x i16> %bits to <3 x half>
      %middle = extractelement <3 x half> %values, i32 1
      %maybe_poison = select i1 %poison, half poison, half %middle
      %input = insertelement <3 x half> %values, half %maybe_poison, i32 1
      %cmp = call <3 x i1> {intrinsic}(
          <3 x half> %input, <3 x half> <half 1.0, half 0.0, half 0.0>,
          metadata !"oeq", metadata !"fpexcept.strict") strictfp
      %masked = {bitwise} <3 x i1> %cmp, <i1 {neutral}, i1 {decisive}, i1 {decisive}>
      %fields = bitcast <3 x i1> %masked to i3
      %value = zext i3 %fields to i8
      %status = call i32 @fetestexcept(i32 1)
      %invalid = trunc i32 %status to i8
      %flag = shl i8 %invalid, 3
      %output = or i8 %value, %flag
      ret i8 %output
    }}
    '''

    def ir(text):
        return bitcode(text) if op == 'fcmps' else text

    expected = 1 if bitwise == 'and' else 7
    with font(tmp_path, ir(source), optimize=True) as machine:
        assert machine.invoke(0x3c00, 1, 0x8001, 0) == expected
        assert machine.invoke(0x3c00, 1, 0x7e01, 0) == expected | (quiet_invalid << 3)
        assert machine.invoke(0x3c00, 1, 0x7c01, 0) == expected | 8
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x3c00, 1, 0x7c01, 1)

    live = source.replace(f'i1 {decisive}, i1 {decisive}', f'i1 {neutral}, i1 {decisive}')
    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(ir(live), optimize=True)
    if bitwise == 'or':
        disjoint = source.replace('%masked = or ', '%masked = or disjoint ')
        with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
            compile_ir(ir(disjoint), optimize=True)


@pytest.mark.parametrize('placement', ['call', 'metadata'])
def test_dynamic_half_comparison_mask_preserves_range_poison(placement, tmp_path):
    call = ' range(i1 0, 1)' if placement == 'call' else ''
    metadata = ', !range !0' if placement == 'metadata' else ''
    source = f'''
    declare i1 @llvm.experimental.constrained.fcmp.f16(half, half, metadata, metadata)
    define i1 @compute(i16 %bits) strictfp "denormal-fp-math"="ieee,dynamic" {{
      %input = bitcast i16 %bits to half
      %cmp = call{call} i1 @llvm.experimental.constrained.fcmp.f16(
          half %input, half 0.0, metadata !"oeq", metadata !"fpexcept.ignore") strictfp{metadata}
      %masked = and i1 %cmp, false
      ret i1 %masked
    }}
    !0 = !{{i1 false, i1 true}}
    '''
    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(source, optimize=True)
    with font(tmp_path, source.replace('ieee,dynamic', 'ieee,positive-zero'), optimize=True) as machine:
        assert machine.invoke(0x3c00) == 0
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


@pytest.mark.parametrize('marker,first_mask', [('e', 1), ('E', 2)])
@pytest.mark.parametrize('op,quiet_invalid', [('fcmp', 0), ('fcmps', 1)])
def test_dynamic_half_comparison_with_regrouped_mask(marker, first_mask, op, quiet_invalid, tmp_path):
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    target datalayout = "{marker}-p:64:64"
    declare i32 @fetestexcept(i32)
    declare <4 x i1> @llvm.experimental.constrained.{op}.v4f16(<4 x half>, <4 x half>, metadata, metadata)
    define i8 @compute(<4 x i16> %bits, i1 %poison) strictfp "denormal-fp-math"="dynamic" {{
        %a = bitcast <4 x i16> %bits to <4 x half>
        %second = extractelement <4 x half> %a, i32 1
        %selected = select i1 %poison, half poison, half %second
        %input = insertelement <4 x half> %a, half %selected, i32 1
        %cmp = call <4 x i1> @llvm.experimental.constrained.{op}.v4f16(
            <4 x half> %input, <4 x half> <half 1.0, half 2.0, half 0.0, half 0.0>,
            metadata !"oeq", metadata !"fpexcept.strict") strictfp
        %groups = bitcast <4 x i1> %cmp to <2 x i2>
        %chosen = extractelement <2 x i2> %groups, i32 0
        %mask = zext i2 %chosen to i8
        %status = call i32 @fetestexcept(i32 1)
        %invalid = trunc i32 %status to i8
        %flag = shl i8 %invalid, 2
        %output = or i8 %mask, %flag
        ret i8 %output
    }}
    '''
    with font(tmp_path, bitcode(source) if op == 'fcmps' else source, optimize=True) as machine:
        assert machine.invoke(0x3C00, 0x3C00, 0x0001, 0x8001, 0) == first_mask
        assert machine.invoke(0x4000, 0x4000, 0x8001, 0x0001, 0) == 3 ^ first_mask
        assert machine.invoke(0x3C00, 0x4000, 0x7E01, 0x0001, 0) == 3 | (quiet_invalid << 2)
        assert machine.invoke(0x3C00, 0x4000, 0x7C01, 0x0001, 0) == 7
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x3C00, 0x4000, 0x0001, 0x8001, 1)

    sensitive = source.replace('%groups, i32 0', '%groups, i32 1')
    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(sensitive, optimize=True)


@pytest.mark.parametrize('marker,safe_lane,poison_lane', [('e', 0, 1), ('E', 3, 2)])
@pytest.mark.parametrize('op,quiet_invalid', [('fcmp', 0), ('fcmps', 1)])
@pytest.mark.parametrize('filter_result', ['mask', 'truncate'])
def test_dynamic_half_comparison_discards_packed_bits(marker, safe_lane, poison_lane, op, quiet_invalid,
                                                       filter_result, tmp_path):
    right = ', '.join('half 1.0' if lane == safe_lane else 'half 0.0' for lane in range(4))
    filtered = ('%masked = and i4 %packed, 1\n        %value = zext i4 %masked to i8' if filter_result == 'mask'
                else '%low = trunc i4 %packed to i1\n        %value = zext i1 %low to i8')
    intrinsic = f'@llvm.experimental.constrained.{op}.v4f16'
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    target datalayout = "{marker}-p:64:64"
    declare i32 @fetestexcept(i32)
    declare <4 x i1> {intrinsic}(<4 x half>, <4 x half>, metadata, metadata)
    define i8 @compute(<4 x i16> %bits, i1 %poison) strictfp "denormal-fp-math"="ieee,dynamic" {{
        %values = bitcast <4 x i16> %bits to <4 x half>
        %unused = extractelement <4 x half> %values, i32 {poison_lane}
        %maybe_poison = select i1 %poison, half poison, half %unused
        %input = insertelement <4 x half> %values, half %maybe_poison, i32 {poison_lane}
        %cmp = call <4 x i1> {intrinsic}(<4 x half> %input, <4 x half> <{right}>,
            metadata !"oeq", metadata !"fpexcept.strict") strictfp
        %packed = bitcast <4 x i1> %cmp to i4
        {filtered}
        %status = call i32 @fetestexcept(i32 1)
        %invalid = trunc i32 %status to i8
        %flag = shl i8 %invalid, 1
        %output = or i8 %value, %flag
        ret i8 %output
    }}
    '''

    def ir(text):
        return bitcode(text) if op == 'fcmps' else text

    payloads = [1] * 4
    payloads[safe_lane] = 0x3c00
    with font(tmp_path, ir(source), optimize=True) as machine:
        assert machine.invoke(*payloads, 0) == 1
        payloads[poison_lane] = 0x7e01
        assert machine.invoke(*payloads, 0) == 1 | (quiet_invalid << 1)
        payloads[poison_lane] = 0x7c01
        assert machine.invoke(*payloads, 0) == 3
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(*payloads, 1)

    observed = source.replace('and i4 %packed, 1', 'and i4 %packed, 3').replace(
        'trunc i4 %packed to i1', 'trunc nuw i4 %packed to i1',
    )
    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(ir(observed), optimize=True)


@pytest.mark.parametrize('marker,op,quiet_invalid', [('e', 'fcmp', 0), ('E', 'fcmps', 1)])
@pytest.mark.parametrize('shift,vector,output', [
    ('shl', False, 8), ('lshr', False, 1), ('ashr', False, 15), ('shl', True, 2),
])
def test_dynamic_half_comparison_discards_shifted_bits(marker, op, quiet_invalid, shift, vector, output, tmp_path):
    if vector:
        safe_lane = 0 if marker == 'e' else 1
        poison_lane = 1 - safe_lane
        packed_type, amount = '<2 x i2>', '<i2 1, i2 2>'
        result = '%kept = extractelement <2 x i2> %shifted, i32 0\n        %value = zext i2 %kept to i8'
    else:
        safe_lane = 0 if (shift == 'shl') == (marker == 'e') else 3
        poison_lane = 1
        packed_type, amount = 'i4', '3'
        result = '%value = zext i4 %shifted to i8'
    right = ', '.join('half 1.0' if lane == safe_lane else 'half 0.0' for lane in range(4))
    intrinsic = f'@llvm.experimental.constrained.{op}.v4f16'
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    target datalayout = "{marker}-p:64:64"
    declare i32 @fetestexcept(i32)
    declare <4 x i1> {intrinsic}(<4 x half>, <4 x half>, metadata, metadata)
    define i8 @compute(<4 x i16> %bits, i1 %poison) strictfp "denormal-fp-math"="ieee,dynamic" {{
        %a = bitcast <4 x i16> %bits to <4 x half>
        %lane = extractelement <4 x half> %a, i32 {poison_lane}
        %chosen = select i1 %poison, half poison, half %lane
        %input = insertelement <4 x half> %a, half %chosen, i32 {poison_lane}
        %cmp = call <4 x i1> {intrinsic}(<4 x half> %input, <4 x half> <{right}>,
            metadata !"oeq", metadata !"fpexcept.strict") strictfp
        %packed = bitcast <4 x i1> %cmp to {packed_type}
        %shifted = {shift} {packed_type} %packed, {amount}
        {result}
        %status = call i32 @fetestexcept(i32 1)
        %invalid = trunc i32 %status to i8
        %flag = shl i8 %invalid, 4
        %output = or i8 %value, %flag
        ret i8 %output
    }}
    '''

    def ir(text):
        return bitcode(text) if marker == 'E' else text

    inputs = [1] * 4
    inputs[safe_lane] = 0x3c00
    with font(tmp_path, ir(source), optimize=True) as machine:
        assert machine.invoke(*inputs, 0) == output
        inputs[poison_lane] = 0x7e01
        assert machine.invoke(*inputs, 0) == output | (quiet_invalid << 4)
        inputs[poison_lane] = 0x7c01
        assert machine.invoke(*inputs, 0) == output | 16
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(*inputs, 1)

    # Bits lost by these shifts can still affect poison when a flag is present.
    flag = 'nuw' if shift == 'shl' else 'exact'
    flagged = source.replace(f'{shift} {packed_type}', f'{shift} {flag} {packed_type}')
    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(ir(flagged), optimize=True)

    if shift == 'ashr':
        # A sign bit that reached the result by replication is still demanded.
        observed = source.replace('half 1.0', 'half 0.0').replace(
            '%value = zext i4 %shifted', '%sign = and i4 %shifted, -8\n        %value = zext i4 %sign',
        )
        with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
            compile_ir(ir(observed), optimize=True)


@pytest.mark.parametrize('op,funnel,left,right,safe_lane,kept', [
    ('fcmp', 'fshl', '0', '%packed', 2, 1),
    ('fcmps', 'fshr', '%packed', '0', 0, 4),
    ('fcmps', 'fshl', '%packed', '%packed', 0, 2),
    ('fcmp', 'fshr', '%packed', '%packed', 2, 2),
])
def test_dynamic_half_comparison_tracks_funnel_shift_bits(op, funnel, left, right, safe_lane, kept, tmp_path):
    pivot = ', '.join('half 1.0' if lane == safe_lane else 'half 0.0' for lane in range(3))
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare i3 @llvm.{funnel}.i3(i3, i3, i3)
    declare <3 x i1> @llvm.experimental.constrained.{op}.v3f16(<3 x half>, <3 x half>, metadata, metadata)
    define i8 @compute(<3 x i16> %bits, i1 %poison) strictfp "denormal-fp-math"="ieee,dynamic" {{
      %a = bitcast <3 x i16> %bits to <3 x half>
      %middle = extractelement <3 x half> %a, i32 1
      %chosen = select i1 %poison, half poison, half %middle
      %input = insertelement <3 x half> %a, half %chosen, i32 1
      %cmp = call <3 x i1> @llvm.experimental.constrained.{op}.v3f16(
          <3 x half> %input, <3 x half> <{pivot}>, metadata !"oeq", metadata !"fpexcept.strict") strictfp
      %packed = bitcast <3 x i1> %cmp to i3
      %shifted = call i3 @llvm.{funnel}.i3(i3 {left}, i3 {right}, i3 4)
      %masked = and i3 %shifted, {kept}
      %value = zext i3 %masked to i8
      %status = call i32 @fetestexcept(i32 1)
      %invalid = trunc i32 %status to i8
      %flag = shl i8 %invalid, 3
      %output = or i8 %value, %flag
      ret i8 %output
    }}
    '''

    def ir(text):
        return bitcode(text) if op == 'fcmps' else text

    inputs = [1] * 3
    inputs[safe_lane] = 0x3c00
    with font(tmp_path, ir(source), optimize=True) as machine:
        assert machine.invoke(*inputs, 0) == kept
        inputs[1] = 0x7e01
        assert machine.invoke(*inputs, 0) == kept | (8 if op == 'fcmps' else 0)
        inputs[1] = 0x7c01
        assert machine.invoke(*inputs, 0) == kept | 8
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(*inputs, 1)

    sensitive = source.replace('half 1.0', 'half 0.0')
    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(ir(sensitive), optimize=True)

    # A range contract can observe comparison bits outside the mask.
    if left == right:
        attribute = 'range(i3 0, 2)'
        for checked in (
            source.replace(f'call i3 @llvm.{funnel}', f'call {attribute} i3 @llvm.{funnel}'),
            source.replace(f'.i3(i3 {left},', f'.i3(i3 {attribute} {left},'),
            source.replace('i3 4)\n', 'i3 4), !range !0\n') + '\n!0 = !{i3 0, i3 2}',
            source.replace('i3 4)\n', 'i3 %packed)\n'),
        ):
            with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
                compile_ir(ir(checked), optimize=True)


@pytest.mark.parametrize('marker,safe_lanes,kept', [('e', (1, 3), 9), ('E', (0, 2), 6)])
def test_dynamic_half_comparison_tracks_funnel_shift_vector_lanes(marker, safe_lanes, kept, tmp_path):
    pivot = ', '.join('half 1.0' if lane in safe_lanes else 'half 0.0' for lane in range(4))
    source = f'''
    target datalayout = "{marker}-p:64:64"
    declare <2 x i2> @llvm.fshl.v2i2(<2 x i2>, <2 x i2>, <2 x i2>)
    declare <4 x i1> @llvm.experimental.constrained.fcmp.v4f16(<4 x half>, <4 x half>, metadata, metadata)
    define i4 @compute(<4 x i16> %bits) strictfp "denormal-fp-math"="ieee,dynamic" {{
      %input = bitcast <4 x i16> %bits to <4 x half>
      %cmp = call <4 x i1> @llvm.experimental.constrained.fcmp.v4f16(
          <4 x half> %input, <4 x half> <{pivot}>, metadata !"oeq", metadata !"fpexcept.strict") strictfp
      %packed = bitcast <4 x i1> %cmp to <2 x i2>
      %rotated = call <2 x i2> @llvm.fshl.v2i2(<2 x i2> %packed, <2 x i2> %packed, <2 x i2> <i2 3, i2 0>)
      %masked = and <2 x i2> %rotated, <i2 1, i2 2>
      %result = bitcast <2 x i2> %masked to i4
      ret i4 %result
    }}
    '''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        inputs = [0x3c00 if lane in safe_lanes else 1 for lane in range(4)]
        assert machine.invoke(*inputs) == kept
        inputs[safe_lanes[1]] = 0
        assert machine.invoke(*inputs) == (1 if marker == 'e' else 4)

    wrong_lane = source.replace('<i2 1, i2 2>', '<i2 2, i2 2>')
    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(bitcode(wrong_lane), optimize=True)


@pytest.mark.parametrize('op,operation,changed,safe_lane,mask,expected', [
    ('fcmp', 'xor i4 %packed, -1', 'add i4 %packed, -1', 2, 4, 0),
    ('fcmps', 'add i4 %packed, 4', 'add i4 %packed, 1', 2, 4, 0),
    ('fcmp', 'sub i4 %packed, 4', 'sub i4 %packed, 1', 2, 4, 0),
    ('fcmps', 'sub i4 3, %packed', 'sub i4 0, %packed', 2, 4, 4),
    ('fcmp', 'mul i4 %packed, 4', 'mul nuw i4 %packed, 4', 0, 4, 4),
    ('fcmps', 'mul i4 %packed, 6', 'mul i4 %packed, 5', 0, 2, 2),
    ('fcmp', 'add i4 %packed, %packed', 'add nuw i4 %packed, %packed', 0, 2, 2),
    ('fcmps', 'sub i4 %packed, %packed', 'sub i4 %packed, 1', None, 1, 0),
])
def test_dynamic_half_comparison_tracks_modular_arithmetic_bits(
        op, operation, changed, safe_lane, mask, expected, tmp_path):
    lanes = ', '.join('half 1.0' if lane == safe_lane else 'half 0.0' for lane in range(4))
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare <4 x i1> @llvm.experimental.constrained.{op}.v4f16(<4 x half>, <4 x half>, metadata, metadata)
    define i8 @compute(<4 x i16> %bits, i1 %poison) strictfp "denormal-fp-math"="ieee,dynamic" {{
      %a = bitcast <4 x i16> %bits to <4 x half>
      %lane = extractelement <4 x half> %a, i32 1
      %chosen = select i1 %poison, half poison, half %lane
      %input = insertelement <4 x half> %a, half %chosen, i32 1
      %cmp = call <4 x i1> @llvm.experimental.constrained.{op}.v4f16(
          <4 x half> %input, <4 x half> <{lanes}>, metadata !"oeq", metadata !"fpexcept.strict") strictfp
      %packed = bitcast <4 x i1> %cmp to i4
      %combined = {operation}
      %kept = and i4 %combined, {mask}
      %value = zext i4 %kept to i8
      %status = call i32 @fetestexcept(i32 1)
      %invalid = trunc i32 %status to i8
      %flag = shl i8 %invalid, 4
      %output = or i8 %value, %flag
      ret i8 %output
    }}
    '''

    def ir(text):
        return bitcode(text) if op == 'fcmps' else text

    inputs = [1] * 4
    if safe_lane is not None:
        inputs[safe_lane] = 0x3c00
    with font(tmp_path, ir(source), optimize=True) as machine:
        assert machine.invoke(*inputs, 0) == expected
        inputs[1] = 0x7e01
        assert machine.invoke(*inputs, 0) == expected | (16 if op == 'fcmps' else 0)
        inputs[1] = 0x7c01
        assert machine.invoke(*inputs, 0) == expected | 16
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(*inputs, 1)

    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(ir(source.replace(operation, changed)), optimize=True)


def test_dynamic_half_comparison_routes_vector_integer_arithmetic_bits(tmp_path):
    source = '''
    target datalayout = "E-p:64:64"
    declare <4 x i1> @llvm.experimental.constrained.fcmp.v4f16(<4 x half>, <4 x half>, metadata, metadata)
    define i4 @compute(<4 x i16> %bits, <2 x i2> %offset) strictfp "denormal-fp-math"="ieee,dynamic" {
      %input = bitcast <4 x i16> %bits to <4 x half>
      %cmp = call <4 x i1> @llvm.experimental.constrained.fcmp.v4f16(
          <4 x half> %input, <4 x half> <half 0.0, half 1.0, half 0.0, half 1.0>,
          metadata !"oeq", metadata !"fpexcept.ignore") strictfp
      %packed = bitcast <4 x i1> %cmp to <2 x i2>
      %combined = add <2 x i2> %packed, %offset
      %kept = and <2 x i2> %combined, <i2 1, i2 1>
      %result = bitcast <2 x i2> %kept to i4
      ret i4 %result
    }
    '''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(1, 0x3c00, 1, 0x3c00, 0, 0) == 5
        assert machine.invoke(1, 0x3c00, 1, 0x3c00, 3, 2) == 1

    carry = source.replace('<i2 1, i2 1>', '<i2 2, i2 1>').replace(
        'half 0.0, half 1.0, half 0.0, half 1.0', 'half 1.0, half 0.0, half 0.0, half 1.0',
    )
    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(bitcode(carry), optimize=True)


@pytest.mark.parametrize('operation,declaration,mask,sensitive', [
    ('sext i4 %packed to i16', '', 2, 0x8000),
    ('call i16 @llvm.bitreverse.i16(i16 %wide)', 'declare i16 @llvm.bitreverse.i16(i16)', 0x4000, 0x2000),
    ('call i16 @llvm.bswap.i16(i16 %wide)', 'declare i16 @llvm.bswap.i16(i16)', 512, 256),
])
def test_dynamic_half_comparison_routes_permuted_bits(operation, declaration, mask, sensitive, tmp_path):
    source = f'''
    {declaration}
    declare <4 x i1> @llvm.experimental.constrained.fcmp.v4f16(<4 x half>, <4 x half>, metadata, metadata)
    define i16 @compute(<4 x i16> %bits) strictfp "denormal-fp-math"="ieee,dynamic" {{
      %input = bitcast <4 x i16> %bits to <4 x half>
      %cmp = call <4 x i1> @llvm.experimental.constrained.fcmp.v4f16(
          <4 x half> %input, <4 x half> <half 0.0, half 1.0, half 0.0, half 0.0>,
          metadata !"oeq", metadata !"fpexcept.ignore") strictfp
      %packed = bitcast <4 x i1> %cmp to i4
      %wide = zext i4 %packed to i16
      %routed = {operation}
      %kept = and i16 %routed, {mask}
      ret i16 %kept
    }}
    '''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(1, 0x3c00, 1, 1) == mask
        assert machine.invoke(1, 0, 1, 1) == 0

    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(bitcode(source.replace(f'%routed, {mask}', f'%routed, {sensitive}')), optimize=True)
    if declaration:
        checked = source.replace('call i16 @llvm.', 'call range(i16 0, 512) i16 @llvm.')
        with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
            compile_ir(bitcode(checked), optimize=True)


@pytest.mark.parametrize('use,mask', [
    ('zext nneg i1 %cmp to i8', 0),
    ('sext i1 %cmp to i8', 128),
    ('select i1 %cmp, i8 2, i8 0', 2),
    ('extractelement <2 x i8> <i8 0, i8 2>, i1 %cmp', 2),
])
def test_dynamic_half_comparison_tracks_indirect_bit_and_poison_dependencies(use, mask):
    source = f'''
    declare i1 @llvm.experimental.constrained.fcmp.f16(half, half, metadata, metadata)
    define i8 @compute(i16 %bits) strictfp "denormal-fp-math"="ieee,dynamic" {{
        %input = bitcast i16 %bits to half
        %cmp = call i1 @llvm.experimental.constrained.fcmp.f16(
            half %input, half 0.0, metadata !"oeq", metadata !"fpexcept.ignore") strictfp
        %wide = {use}
        %masked = and i8 %wide, {mask}
        ret i8 %masked
    }}
    '''
    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(source, optimize=True)


@pytest.mark.parametrize('op,behavior,quiet_invalid', [
    ('fcmp', 'strict', 0), ('fcmps', 'maytrap', 1), ('fcmp', 'ignore', 0),
])
def test_status_only_half_comparison_with_dynamic_input_denormals(op, behavior, quiet_invalid, tmp_path):
    intrinsic = f'@llvm.experimental.constrained.{op}.f16'
    source = f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare i1 {intrinsic}(half, half, metadata, metadata)
    define i32 @compute(i16 %left, i16 %right) strictfp "denormal-fp-math"="ieee,dynamic" {{
      %a = bitcast i16 %left to half
      %b = bitcast i16 %right to half
      %cmp = call i1 {intrinsic}(half %a, half %b, metadata !"oeq", metadata !"fpexcept.{behavior}") strictfp
      %status = call i32 @fetestexcept(i32 1)
      ret i32 %status
    }}
    '''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(0x8001, 0) == 0
        assert machine.invoke(0x7e01, 0) == quiet_invalid
        assert machine.invoke(0, 0xfc01) == int(behavior != 'ignore')

    # Equality between the negative subnormal and zero depends on flushing.
    live = source.replace('ret i32 %status', '%result = zext i1 %cmp to i32\n      ret i32 %result')
    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(live, optimize=True)


@pytest.mark.parametrize('contract', ['attribute', 'metadata'])
def test_unused_half_comparison_still_checks_result_contract(contract, tmp_path):
    attribute = ' range(i1 0, 1)' if contract == 'attribute' else ''
    metadata = ', !range !0' if contract == 'metadata' else ''
    source = f'''
    declare i1 @llvm.experimental.constrained.fcmp.f16(half, half, metadata, metadata)
    define i32 @compute(i16 %bits) strictfp "denormal-fp-math"="ieee,dynamic" {{
      %value = bitcast i16 %bits to half
      %cmp = call noundef{attribute} i1 @llvm.experimental.constrained.fcmp.f16(
          half %value, half 0.0, metadata !"oeq", metadata !"fpexcept.strict") strictfp{metadata}
      ret i32 17
    }}
    !0 = !{{i1 false, i1 true}}
    '''
    with pytest.raises(LLVMError, match='dynamic input denormal mode is unsupported'):
        compile_ir(source, optimize=True)

    without_range = source.replace(f'noundef{attribute}', 'noundef').replace(', !range !0', '')
    with font(tmp_path, without_range, optimize=True) as machine:
        assert machine.invoke(0x0001) == 17

    with font(tmp_path, source.replace('ieee,dynamic', 'ieee,positive-zero'), optimize=True) as machine:
        assert machine.invoke(0x3c00) == 17
        with pytest.raises(WasmTrap, match='undefined_behavior'):
            machine.invoke(0x0001)


@pytest.mark.parametrize('level,denormals', [(0, 'ieee'), (1, 'preserve-sign')])
def test_clang_strict_half_comparisons_observe_invalid_and_denormals(level, denormals, tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    # x86-64 glibc FE_INVALID is 1. Emit AVX512-FP16 IR, then execute the font so
    # that the test exercises direct half comparisons on any host CPU.
    source = '''
    extern int fetestexcept(int);
    extern int feclearexcept(int);

    unsigned compute(unsigned short left, unsigned short right) {
        _Float16 a = __builtin_bit_cast(_Float16, left);
        _Float16 b = __builtin_bit_cast(_Float16, right);
        unsigned equal = a == b;
        unsigned quiet_invalid = (unsigned)fetestexcept(1);
        feclearexcept(1);
        unsigned less = a < b;
        unsigned signaling_invalid = (unsigned)fetestexcept(1);
        return equal | (quiet_invalid << 1) | (less << 2) | (signaling_invalid << 3);
    }
    '''
    emitted = subprocess.run(
        [clang, '--target=x86_64-unknown-linux-gnu', '-mavx512fp16', f'-O{level}',
         '-ffp-exception-behavior=strict', f'-fdenormal-fp-math={denormals}',
         '-S', '-emit-llvm', '-x', 'c', '-', '-o', '-'],
        input=source, text=True, capture_output=True,
    )
    if emitted.returncode:
        pytest.skip(f'Clang with x86 binary16 support unavailable: {emitted.stderr.strip()}')
    ir = emitted.stdout
    assert ir.count('metadata !"fpexcept.strict"') == 2
    with font(tmp_path, bitcode(ir) if level else ir, optimize=True) as machine:
        assert set(machine.manifest['floating_bit_intrinsics']) == {
            'llvm.experimental.constrained.fcmp.f16', 'llvm.experimental.constrained.fcmps.f16',
        }
        assert machine.manifest['floating_exception_status'] == 'ieee-sticky-masked-v1'
        for left, right, equal, quiet_invalid, less, signaling_invalid in (
            (0x0000, 0x8000, 1, 0, 0, 0),
            (0x8001, 0x0000, denormals != 'ieee', 0, denormals == 'ieee', 0),
            (0x7bff, 0x7c00, 0, 0, 1, 0),
            (0x7e01, 0x3c00, 0, 0, 0, 1),
            (0x3c00, 0xfe01, 0, 0, 0, 1),
            (0xfc01, 0x3c00, 0, 1, 0, 1),
            (0x3c00, 0x7c01, 0, 1, 0, 1),
        ):
            expected = equal | (quiet_invalid << 1) | (less << 2) | (signaling_invalid << 3)
            assert machine.invoke(left, right) == expected, (hex(left), hex(right))


def extension_ir(lanes=0, *, attributes='strictfp', behavior='fpexcept.ignore', flags=''):
    source, target, source_bits, target_bits = 'float', 'double', 'i32', 'i64'
    shape = f'v{lanes}' if lanes else ''
    if lanes:
        source, target, source_bits, target_bits = (
            f'<{lanes} x {typ}>' for typ in (source, target, source_bits, target_bits)
        )
    intrinsic = f'@llvm.experimental.constrained.fpext.{shape}f64.{shape}f32'
    return f'''declare {target} {intrinsic}({source}, metadata)
define {target_bits} @compute({source_bits} %bits) {attributes} {{
  %a = bitcast {source_bits} %bits to {source}
  %r = call {flags}{target} {intrinsic}({source} %a, metadata !"{behavior}") strictfp
  %b = bitcast {target} %r to {target_bits}
  ret {target_bits} %b
}}'''


@pytest.mark.parametrize('lanes', [0, 3])
def test_constrained_extension_against_native(lanes, tmp_path):
    inputs = payloads(32)
    source = extension_ir(lanes)
    with native_vector(tmp_path, convert_ir('fpext', lanes=lanes)) as native, font(
        tmp_path, bitcode(source) if lanes else source, optimize=True
    ) as machine:
        name = 'v3f64.v3f32' if lanes else 'f64.f32'
        assert machine.manifest['floating_bit_intrinsics'] == [f'llvm.experimental.constrained.fpext.{name}']
        for index in range(len(inputs)):
            args = tuple(inputs[(index + offset) % len(inputs)] for offset in range(lanes or 1))
            native_bits = native(*args)
            native_bits = native_bits if lanes else (native_bits,)
            expected = tuple(
                0x7ff8000000000000 if (bits & 0x7fffffff) > 0x7f800000 else result
                for bits, result in zip(args, native_bits)
            )
            assert machine.invoke(*args) == (expected if lanes else expected[0])


@pytest.mark.parametrize('mode,expected', [
    ('ieee', double_bits(-2**-149)), ('preserve-sign', 0x8000000000000000), ('positive-zero', 0),
])
def test_constrained_extension_uses_binary32_input_override(mode, expected, tmp_path):
    attributes = f'strictfp "denormal-fp-math"="ieee" "denormal-fp-math-f32"="ieee,{mode}"'
    with font(tmp_path, extension_ir(attributes=attributes)) as machine:
        assert machine.invoke(0x80000001) == expected
        assert machine.invoke(0x80000000) == 0x8000000000000000


def test_constrained_extension_keeps_poison_in_its_lane(tmp_path):
    source = '''declare <2 x double> @llvm.experimental.constrained.fpext.v2f64.v2f32(<2 x float>, metadata)
define i64 @compute(i1 %lane) strictfp {
  %a = call <2 x double> @llvm.experimental.constrained.fpext.v2f64.v2f32(
      <2 x float> <float -0.0, float poison>, metadata !"fpexcept.ignore") strictfp
  %b = extractelement <2 x double> %a, i1 %lane
  %c = bitcast double %b to i64
  ret i64 %c
}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == 0x8000000000000000
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


@pytest.mark.parametrize('op,width', [('fcmp', 16), ('fcmps', 16), ('fcmp', 32), ('fpext', 32)])
def test_constrained_comparisons_and_extension_reject_denormal_dependent_inputs(op, width):
    source = extension_ir() if op == 'fpext' else constrained_predicate_mask_ir(op, width)
    source = source.replace('strictfp {', 'strictfp "denormal-fp-math"="ieee,dynamic" {')
    with pytest.raises(LLVMError, match='dynamic input denormal mode'):
        compile_ir(source, optimize=True)


@pytest.mark.parametrize('op', ['fcmp', 'fcmps', 'fpext'])
def test_constrained_comparisons_and_extension_reject_fast_math(op):
    source = (extension_ir(flags='nnan ') if op == 'fpext' else
              constrained_predicate_mask_ir(op, 16).replace('call i1 ', 'call nnan i1 '))
    with pytest.raises(LLVMError, match='fast-math'):
        compile_ir(source, optimize=True)
