# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Replay the floating memory/structure and remainder examples from LLVM bitcode."""
import json

import pytest

from test_llvm import HERE, font
from build_examples import DEMOS, demo_options
from test_bits_hints import bitcode


@pytest.mark.parametrize('demo', ['vp_floating_memory_structure', 'vp_floating_remainder'])
def test_vp_floating_example_reproduces_font(demo, tmp_path):
    name, source, function, inputs, expected = next(entry for entry in DEMOS if entry[0] == demo)
    ir = HERE / 'examples' / source
    binary = ir.with_suffix('.bc').read_bytes()
    assert bitcode(ir.read_text()) == binary
    bundled = HERE / 'fonts' / f'{name}.ttf'
    with font(tmp_path, binary, function=function, **demo_options(source)) as machine:
        assert machine.path.read_bytes() == bundled.read_bytes()
        assert machine.manifest == json.loads(bundled.with_suffix('.json').read_text())
        assert machine.invoke(*inputs) == expected
