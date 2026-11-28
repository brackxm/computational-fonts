# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Replay the explicit-rounding and constrained floating-point examples."""
import ctypes
import json
import shutil
import subprocess
import sys

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, WasmTrap, compile_ir, evaluate, font
from build_examples import DEMOS, demo_options
from test_floating_integer import float_bits


@pytest.mark.parametrize('demo', [
    'directed_fptrunc', 'constrained_floating', 'constrained_casts', 'constrained_math_rounding',
    'constrained_scaling_rounding', 'floating_powi',
    'fp16_roundtrip', 'constrained_directed_math', 'floating_remainder_power_of_two',
    'constrained_directed_arithmetic', 'floating_contracts', 'clang_half_ir',
    'constrained_directed_division', 'constrained_directed_fused', 'constrained_directed_integer_to_float',
    'floating_powi_runtime', 'floating_remainder_three',
    'floating_entry',
    'float_compare_cast_flags', 'half_sign_class_compare',
    'half_directed_casts', 'vp_half_sign',
    'half_integer_casts', 'half_extrema',
    'half_integral_rounding', 'half_saturating_casts', 'half_canonicalize',
    'vp_half_predicates_selection', 'half_masked_memory', 'vp_half_memory',
    'clang_half_add', 'clang_half_subtract', 'clang_half_multiply',
    'half_division_remainder', 'half_square_root', 'half_fused',
    'half_frexp', 'half_ldexp', 'half_extrema_reductions',
    'constrained_half_arithmetic', 'constrained_half_square_root', 'constrained_half_fused',
    'half_nofpclass', 'half_arithmetic_flags', 'half_compare_cast_flags',
    'constrained_half_comparisons', 'constrained_half_integer_casts', 'constrained_half_integral_rounding',
])
def test_floating_environment_demo_reproduces_font(demo, tmp_path):
    name, source, function, inputs, expected = next(entry for entry in DEMOS if entry[0] == demo)
    path = HERE / 'examples' / source
    binary = path.with_suffix('.bc').read_bytes()
    with llvm.create_context() as context, llvm.parse_assembly(path.read_text(), context=context) as module:
        module.verify()
        assert module.as_bitcode() == binary
    bundled = HERE / 'fonts' / f'{name}.ttf'
    with font(tmp_path, binary, function=function, **demo_options(source)) as machine:
        assert machine.path.read_bytes() == bundled.read_bytes()
        assert machine.manifest == json.loads(bundled.with_suffix('.json').read_text())
        assert machine.invoke(*inputs) == expected
        if demo == 'floating_entry':
            values = machine.invoke_typed(1.5, 2.5, -0.0, 0.5, 7)
            assert values == (2.0, 4.0, -0.0, 0.5, 7)
            assert float_bits(values[2], 64) == 0x8000000000000000


@pytest.mark.parametrize('flush', [False, True])
def test_constrained_widen_add_and_compare_share_static_denormal_modes(flush):
    source = (HERE / 'examples/constrained-floating.ll').read_text()
    attributes = 'strictfp "denormal-fp-math-f32"="ieee,preserve-sign"'
    if flush:
        source = source.replace(') strictfp {', f') {attributes} {{')
    program = compile_ir(source, function='constrained_floating')
    expected = float_bits(-0.0 if flush else -2**-149, 64)
    assert evaluate(program, (0x80000001, float_bits(-0.0, 64))) == ((expected, expected, 0, 0), set())


@pytest.mark.parametrize('mode,expected', [
    ('ieee', (0x80000001, 0x80000000, 0xbf800000, 0x80000000, 0xffffffff)),
    ('preserve-sign', (0x80000000, 0x80000000, 0x80000000, 0x80000000, 0)),
    ('positive-zero', (0, 0, 0, 0, 0)),
])
def test_constrained_extrema_scaling_and_rounding_share_denormal_modes(mode, expected):
    source = (HERE / 'examples/constrained-scaling-rounding.ll').read_text()
    attributes = f'strictfp "denormal-fp-math-f32"="ieee,{mode}"'
    source = source.replace(') strictfp {', f') {attributes} {{')
    program = compile_ir(source, function='constrained_scaling_rounding')
    assert evaluate(program, (0x7fc00000, 0x80000001, 0)) == (expected, set())


@pytest.mark.parametrize('optimization', ['-O0', '-O1'])
def test_clang_half_storage_matches_native(optimization, tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    source = HERE / 'examples/half-ir.c'
    assembly = tmp_path / 'half.ll'
    library = tmp_path / 'half.dylib'
    command = [clang, optimization, str(source)]
    subprocess.run(command + ['-S', '-emit-llvm', '-o', str(assembly)], check=True, capture_output=True)
    subprocess.run(command + ['-shared', '-fPIC', '-o', str(library)], check=True, capture_output=True)
    with llvm.create_context() as context, llvm.parse_assembly(assembly.read_text(), context=context) as module:
        module.verify()
        binary = module.as_bitcode()
    native = ctypes.CDLL(str(library)).half_ir_roundtrip
    native.argtypes = [ctypes.c_uint64, ctypes.c_uint16, ctypes.c_bool]
    native.restype = ctypes.c_uint64
    cases = [
        (float_bits(1+2**-11+2**-25, 64), 0, 0), (float_bits(1+2**-11, 64), 0, 0),
        (float_bits(-2**-25, 64), 0, 0), (1, 0x8001, 1), (1, 0x7c00, 1),
    ]
    for module in (assembly, binary):
        with font(tmp_path, module, function='half_ir_roundtrip') as machine:
            for args in cases:
                assert machine.invoke(*args) == native(*args)


def test_half_cast_directed_arithmetic_and_return_contract_compose(tmp_path):
    source = '''
    declare float @llvm.experimental.constrained.fadd.f32(float, float, metadata, metadata)
    define internal float @widen(i16 %bits) {
      %half_value = bitcast i16 %bits to half
      %wide = fpext half %half_value to float
      ret float %wide
    }
    define internal nofpclass(inf) float @add_up(float %left, float %right) strictfp {
      %sum = call float @llvm.experimental.constrained.fadd.f32(float %left, float %right,
          metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
      ret float %sum
    }
    define i32 @compute(i16 %half_bits, i32 %single_bits) {
      %a = call float @widen(i16 %half_bits)
      %b = bitcast i32 %single_bits to float
      %sum = call float @add_up(float %a, float %b)
      %bits = bitcast float %sum to i32
      ret i32 %bits
    }
    '''
    with font(tmp_path, source, function='compute') as machine:
        assert machine.invoke(0x3c00, 0x33800000) == 0x3f800001
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0x7c00, 0)


def test_directed_integer_conversion_division_and_fma_compose(tmp_path):
    source = '''
    declare float @llvm.experimental.constrained.sitofp.f32.i32(i32, metadata, metadata)
    declare float @llvm.experimental.constrained.fdiv.f32(float, float, metadata, metadata)
    declare float @llvm.experimental.constrained.fma.f32(float, float, float, metadata, metadata)
    define <3 x i32> @compute(i32 %input) strictfp {
      %wide = call float @llvm.experimental.constrained.sitofp.f32.i32(i32 %input,
          metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
      %quotient = call float @llvm.experimental.constrained.fdiv.f32(float %wide, float 5.0,
          metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
      %sum = call float @llvm.experimental.constrained.fma.f32(float %quotient, float 1.0, float 0.125,
          metadata !"round.tonearestaway", metadata !"fpexcept.ignore") strictfp
      %wide_bits = bitcast float %wide to i32
      %quotient_bits = bitcast float %quotient to i32
      %sum_bits = bitcast float %sum to i32
      %r0 = insertelement <3 x i32> poison, i32 %wide_bits, i32 0
      %r1 = insertelement <3 x i32> %r0, i32 %quotient_bits, i32 1
      %r2 = insertelement <3 x i32> %r1, i32 %sum_bits, i32 2
      ret <3 x i32> %r2
    }
    '''
    with font(tmp_path, source, function='compute') as machine:
        expected = tuple(float_bits(value, 32) for value in (16777218, 3355443.5, 3355443.75))
        assert machine.invoke(16777217) == expected


def test_floating_entry_command_line(tmp_path):
    target = tmp_path / 'entry.ttf'
    source = HERE / 'examples/floating-entry.ll'
    subprocess.run([sys.executable, str(HERE / 'build.py'), '--float-entry', '-o', str(target), str(source)],
                   check=True, capture_output=True, text=True)
    run = [sys.executable, str(HERE / 'run.py')]
    typed = subprocess.check_output(run + ['--typed', '--signed', str(target), '--', '1.5', '2.5', '-0.0', '0.5', '-7'],
                                    text=True)
    assert typed.strip() == '2.0 4.0 -0.0 0.5 -7'
    raw = subprocess.check_output(run + [str(target), '0x3fc00000', '0x4004000000000000',
                                         '0x8000000000000000', '0x3800', '-7'], text=True)
    assert tuple(map(int, raw.split())) == (1073741824, 4616189618054758400, 9223372036854775808, 14336, 4294967289)
