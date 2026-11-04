# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Optional native layout packing after the bounded pure-Python passes."""
import json
from pathlib import Path
import subprocess
import sys

from fontTools.ttLib.tables.DefaultTable import DefaultTable
from fontTools.ttLib.tables.otBase import (
    OTLOffsetOverflowError, have_uharfbuzz,
)


def compact_native_layout(font, tag='GSUB'):
    """Keep a smaller native encoding within the existing shaper-work bound.

    Missing optional native support and repacker failures retain the original
    table. No glyphs, indices, rules, features or execution bounds are removed.
    """
    if not have_uharfbuzz or tag not in ('GSUB', 'GPOS') or tag not in font:
        return 0
    try:
        from uharfbuzz import RepackerError
    except ImportError:
        return 0
    original = font.getTableData(tag)
    try:
        packed = _pack_native(font, tag)
    except (RepackerError, OTLOffsetOverflowError, OSError, subprocess.TimeoutExpired):
        return 0
    # Charge actual padded SFNT storage, and retain the same twofold ceiling
    # as the pure-Python compactor. No padding is added to alter that budget.
    if (not packed or len(packed)*2 < len(original) or
            (len(packed)+3)//4 >= (len(original)+3)//4):
        return 0
    table = DefaultTable(tag)
    table.data = packed
    font[tag] = table
    return len(original)-len(packed)


def _pack_native(font, tag):
    # A native solver can take much longer on some otherwise valid graphs.
    # Isolate it so timeouts and native failures keep the proven input layout.
    payload = json.dumps({'order': font.getGlyphOrder(),
                          'data': font.getTableData(tag).hex()}).encode()
    result = subprocess.run(
        [sys.executable, str(Path(__file__).with_name('native_worker.py')), tag],
        input=payload, capture_output=True, timeout=15)
    return result.stdout if result.returncode == 0 else None
