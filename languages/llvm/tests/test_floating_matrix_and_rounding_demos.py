# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Replay the floating matrix and integer-result rounding demos from bitcode."""
import json

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, NativeFont, WasmTrap, font
from build_examples import DEMOS, demo_options


@pytest.mark.parametrize('demo', ['floating_matrix', 'floating_integer_rounding', 'half_matrix'])
def test_floating_demo_reproduces_font(demo, tmp_path):
    name, source, function, inputs, expected = next(entry for entry in DEMOS if entry[0] == demo)
    ir = HERE / 'examples' / source
    binary = ir.with_suffix('.bc').read_bytes()
    with llvm.create_context() as context, llvm.parse_assembly(ir.read_text(), context=context) as module:
        module.verify()
        assert module.as_bitcode() == binary
    bundled = HERE / 'fonts' / f'{name}.ttf'
    with font(tmp_path, binary, function=function, **demo_options(source)) as machine:
        assert machine.path.read_bytes() == bundled.read_bytes()
        assert machine.manifest == json.loads(bundled.with_suffix('.json').read_text())
        assert machine.invoke(*inputs) == expected


def test_floating_matrix_memory_and_arithmetic_share_column_order():
    bundled = HERE / 'fonts/floating_matrix.ttf'
    bits = (0x7f800001, 0x80000000, 0x3f800000, 0x40000000)
    expected = (bits[0], bits[2], bits[1], bits[3], 0x7fc00000, 0x40800000)
    with NativeFont(bundled) as machine:
        for stride in range(2, 7):
            assert machine.invoke(*bits, stride) == expected
        with pytest.raises(WasmTrap, match='undefined_behavior'):
            machine.invoke(*bits, 1)
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(*bits, 7)
