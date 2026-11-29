# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Compare LLVM floating predicates against native code and actual shaping."""

from itertools import product
import json
import random

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, font
from test_bits_hints import bitcode
from test_floating_bits import payloads
from test_vectors import native_vector
from build_examples import demo_options


PREDICATES = (
    'false', 'oeq', 'ogt', 'oge', 'olt', 'ole', 'one', 'ord',
    'uno', 'ueq', 'ugt', 'uge', 'ult', 'ule', 'une', 'true',
)


def predicate_mask_ir(width):
    typ = {16: 'half', 32: 'float', 64: 'double'}[width]
    instructions = [
        f'define i16 @compute(i{width} %a, i{width} %b) {{',
        f'%left = bitcast i{width} %a to {typ}',
        f'%right = bitcast i{width} %b to {typ}',
    ]
    previous = '0'
    for index, predicate in enumerate(PREDICATES):
        instructions.extend([
            f'%test{index} = fcmp {predicate} {typ} %left, %right',
            f'%bit{index} = zext i1 %test{index} to i16',
            f'%shift{index} = shl i16 %bit{index}, {index}',
            f'%mask{index} = or i16 {previous}, %shift{index}',
        ])
        previous = f'%mask{index}'
    return '\n'.join(instructions + [f'ret i16 {previous}', '}'])


@pytest.mark.parametrize('width', [16, 32, 64])
@pytest.mark.parametrize('binary,optimize', [(False, False), (True, True)])
def test_all_floating_predicates_against_native(width, binary, optimize, tmp_path):
    source = predicate_mask_ir(width)
    inputs = payloads(width)
    rng = random.Random(161)
    pairs = list(product(inputs, repeat=2))
    pairs += [(rng.getrandbits(width), rng.getrandbits(width)) for _ in range(24)]
    with native_vector(tmp_path, source, optimize=optimize) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=optimize
    ) as machine:
        for a, b in pairs:
            assert machine.invoke(a, b) == native(a, b), (hex(a), hex(b))


@pytest.mark.parametrize('width,typ', [(16, 'half'), (32, 'float'), (64, 'double')])
def test_fixed_vector_floating_comparison(width, typ, tmp_path):
    integers = f'<2 x i{width}>'
    floats = f'<2 x {typ}>'
    source = f'''define <2 x i1> @compute({integers} %a, {integers} %b) {{
        %left = bitcast {integers} %a to {floats}
        %right = bitcast {integers} %b to {floats}
        %r = fcmp ule {floats} %left, %right
        ret <2 x i1> %r
    }}'''
    sign = 1 << (width - 1)
    signaling_nan = payloads(width)[7]
    with native_vector(tmp_path, source) as native, font(tmp_path, bitcode(source)) as machine:
        for args, expected in [
            ((signaling_nan, 1, 0, 0), (1, 0)),
            ((sign, sign | 1, 0, 0), (1, 1)),
            ((1, sign, 0, sign | 1), (0, 0)),
        ]:
            assert machine.invoke(*args) == native(*args) == expected


@pytest.mark.parametrize('attributes,subnormal', [
    ('', 0),
    ('"denormal-fp-math"="preserve-sign"', 3),
    ('"denormal-fp-math"="preserve-sign,"', 3),
    ('"denormal-fp-math"="positive-zero,ieee"', 0),
    ('"denormal-fp-math"="dynamic,positive-zero"', 3),
    ('"denormal-fp-math"="ieee,preserve-sign" "denormal-fp-math-f32"="ieee"', 2),
    ('"denormal-fp-math"="ieee,preserve-sign" "denormal-fp-math-f32"', 2),
    ('"denormal-fp-math-f32"="positive-zero"', 1),
])
def test_comparison_uses_input_denormal_mode_by_type(attributes, subnormal, tmp_path):
    source = f'''define i2 @compute(i32 "denormal-fp-math"="positive-zero" %f, i64 %d) {attributes} {{
        %a = bitcast i32 %f to float
        %b = bitcast i64 %d to double
        %fzero = fcmp oeq float %a, 0.0
        %dzero = fcmp oeq double %b, 0.0
        %x = zext i1 %fzero to i2
        %y = zext i1 %dzero to i2
        %high = shl i2 %y, 1
        %r = or i2 %x, %high
        ret i2 %r
    }}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(1, 1) == subnormal
        assert machine.invoke(0x807fffff, 0x800fffffffffffff) == subnormal
        assert machine.invoke(0x80000000, 0) == 3
        assert machine.invoke(0x00800000, 0x0010000000000000) == 0
        assert machine.invoke(0x7f800001, 0x7ff8000000000042) == 0


@pytest.mark.parametrize(('typ', 'flags'), [
    ('half', ''), ('half', 'nnan ninf nsz '), ('float', ''), ('float', 'nnan ninf nsz '),
])
def test_vector_comparison_poison_is_lane_local(tmp_path, typ, flags):
    source = f'''define i1 @compute(i1 %lane) {{
        %mask = fcmp {flags}oeq <2 x {typ}> <{typ} -0.0, {typ} 1.0>, <{typ} 0.0, {typ} poison>
        %value = extractelement <2 x i1> %mask, i1 %lane
        ret i1 %value
    }}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == 1
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


@pytest.mark.parametrize('predicate', ['false', 'true'])
def test_constant_predicate_returns_the_same_bit_for_poison(predicate, tmp_path):
    source = f'''define i1 @compute(i1 %poison) {{
        %x = select i1 %poison, double poison, double 1.0
        %cmp = fcmp {predicate} double %x, 0.0
        ret i1 %cmp
    }}'''
    with native_vector(tmp_path, source) as native, font(tmp_path, source) as machine:
        for poison in (0, 1):
            assert machine.invoke(poison) == native(poison) == int(predicate == 'true')


def test_constant_vector_predicate_returns_a_defined_bit_in_each_lane(tmp_path):
    source = '''define <2 x i1> @compute() {
        %cmp = fcmp true <2 x float> <float poison, float 1.0>, <float 0.0, float poison>
        ret <2 x i1> %cmp
    }'''
    with font(tmp_path, source) as machine:
        assert machine.invoke() == (1, 1)


def test_comparison_cannot_supply_virtual_pointer_origin(tmp_path):
    source = '''define i32 @compute(i64 %raw) {
        %p = alloca i32
        store i32 42, ptr %p
        %address = ptrtoint ptr %p to i64
        %value = bitcast i64 %address to double
        %equal = fcmp oeq double %value, 0.0
        %bit = zext i1 %equal to i64
        %bits = or i64 %raw, %bit
        %forged = inttoptr i64 %bits to ptr
        %result = load i32, ptr %forged
        ret i32 %result
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(1 << 32)


@pytest.mark.parametrize('attributes,flag,error', [
    ('"denormal-fp-math"="ieee,dynamic"', '', 'dynamic input denormal mode'),
    ('strictfp', '', 'strictfp floating comparisons'),
    ('', 'nnan arcp ', 'fast-math'),
])
def test_unsupported_comparison_environment(attributes, flag, error):
    source = f'''define i1 @compute(i32 %bits) {attributes} {{
        %x = bitcast i32 %bits to float
        %r = fcmp {flag}oeq float %x, 0.0
        ret i1 %r
    }}'''
    with pytest.raises(LLVMError, match=error):
        compile_ir(source, optimize=True)


def test_clang_floating_compare_bitcode(tmp_path):
    source = HERE / 'examples/clang-floating-compare.bc'
    bundled = HERE / 'fonts/clang_floating_compare.ttf'
    with font(tmp_path, source, function='floating_compare', **demo_options(source.with_suffix('.ll').name)) as machine:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest == {**manifest, 'llvm_version': list(llvm.llvm_version_info)}
        assert machine.invoke(0x8000000000000000, 0) == 1
        assert machine.invoke(0x8000000000000001, 0) == 2
        assert machine.invoke(0x7ff0000000000000, 0) == 4
        assert machine.invoke(0x7ff0000000000001, 0) == 8
