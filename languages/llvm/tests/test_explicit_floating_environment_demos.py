# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Replay the explicit-rounding and constrained floating-point examples."""
import json

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, compile_ir, evaluate, font
from build_examples import DEMOS, demo_options
from test_floating_integer import float_bits


@pytest.mark.parametrize('demo', [
    'directed_fptrunc', 'constrained_floating', 'constrained_casts', 'constrained_math_rounding',
    'constrained_scaling_rounding', 'floating_powi',
    'fp16_roundtrip', 'constrained_directed_math', 'floating_remainder_power_of_two',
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
