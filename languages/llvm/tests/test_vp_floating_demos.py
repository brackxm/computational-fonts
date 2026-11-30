# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Replay floating vector examples from bitcode and check composed masks."""
from itertools import product
import json

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font, assert_font_matches_bundle, verified_demo_bitcode
from build_examples import DEMOS, demo_options


@pytest.mark.parametrize('demo', [
    'vp_floating_memory_structure', 'vp_floating_remainder', 'floating_masked_lanes',
    'vp_half_arithmetic', 'vp_half_square_root', 'vp_half_fused',
    'vp_half_minmax', 'vp_half_conversions', 'vp_half_reductions',
    'half_vector_structure', 'half_vector_search',
])
def test_vp_floating_example_reproduces_font(demo, tmp_path):
    name, source, function, inputs, expected = next(entry for entry in DEMOS if entry[0] == demo)
    ir = HERE / 'examples' / source
    bundled = HERE / 'fonts' / f'{name}.ttf'
    binary = verified_demo_bitcode(ir,bundled)
    version_fields = None
    if demo=='half_vector_structure' and llvm.llvm_version_info>=(22,):
        # The newer reader upgrades the legacy splice in this fixture.
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        names = ['llvm.vector.splice.left.v4f16' if name=='llvm.vector.splice.v4f16' else name
                 for name in manifest['vector_structure_intrinsics']]
        version_fields = {'vector_structure_intrinsics':names}
    with font(tmp_path, binary, function=function, **demo_options(source)) as machine:
        assert_font_matches_bundle(machine.path,bundled,version_fields=version_fields)
        assert machine.invoke(*inputs) == expected


def test_composed_floating_lane_operations_for_all_masks_and_lengths(tmp_path):
    source = 'floating-masked-lanes.ll'
    binary = HERE / 'examples/floating-masked-lanes.bc'
    bits, fill = (0x7f800001, 0x80000000, 1, 0x7fc00042), 0x80000001
    with font(tmp_path, binary, **demo_options(source)) as machine:
        for mask, evl in product(product(range(2), repeat=4), range(5)):
            enabled = [lane < evl and bit for lane, bit in enumerate(mask)]
            selected = [value for value, active in zip(bits, enabled) if active]
            passthru = [fill if lane < evl else 0 for lane in range(4)]
            compact = selected + passthru[len(selected):]
            expanded = [value if active else fallback for value, active, fallback in zip(bits, enabled, passthru)]
            last = selected[-1] if selected else fill
            assert machine.invoke(*bits, fill, *mask, evl) == (*compact, *expanded, last)
