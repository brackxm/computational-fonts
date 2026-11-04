# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Encode one layout graph in an isolated, time-limited native process."""
import json
import sys

from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables.otBase import OTTableWriter


def main():
    payload = json.loads(sys.stdin.buffer.read())
    tag = sys.argv[1]
    font = TTFont()
    font.setGlyphOrder(payload['order'])
    table = newTable(tag)
    table.decompile(bytes.fromhex(payload['data']), font)
    writer = OTTableWriter(tableTag=tag)
    table.table.compile(writer, font)
    sys.stdout.buffer.write(writer.getAllDataUsingHarfbuzz(tag))


if __name__ == '__main__':
    main()
