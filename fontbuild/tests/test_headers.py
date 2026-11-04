# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Payload sharing retains original header offsets and complete layout meaning."""
from io import BytesIO, StringIO
import json
import shutil
import struct
import subprocess

import pytest
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables.DefaultTable import DefaultTable
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.misc.xmlWriter import XMLWriter
from fontTools.ttLib.tables.otBase import USE_HARFBUZZ_REPACKER

from fontbuild import compact_layout
from fontbuild.layout import _pack_extensions
from test_layout import clock_font, xml
from test_storage import fixture, serialized


def extension_font():
    font = clock_font(count=24)
    for lookup in font['GSUB'].table.LookupList.Lookup:
        if lookup.LookupType == 7:
            continue
        children = []
        for table in lookup.SubTable:
            extension = otTables.ExtensionSubst()
            extension.Format, extension.ExtensionLookupType = 1, lookup.LookupType
            extension.ExtSubTable = table
            children.append(extension)
        lookup.LookupType, lookup.SubTable = 7, children
    return font


def extension_positions(data):
    def u16(at):
        return struct.unpack_from('>H', data, at)[0]
    start = u16(8)
    positions = set()
    for index in range(u16(start)):
        lookup = start+u16(start+2+2*index)
        assert u16(lookup) == 7
        positions.update(lookup+u16(lookup+6+2*i) for i in range(u16(lookup+4)))
    return positions


@pytest.mark.parametrize('scope', [60000, 65000])
def test_original_headers_and_every_layout_record_survive_payload_sharing(scope, tmp_path):
    font = extension_font()
    before = serialized(font)
    old = TTFont(BytesIO(before))
    raw = old.reader['GSUB']
    packed = _pack_extensions(font, 'GSUB', max_scope=scope, original=raw)
    assert packed is not None and len(packed) < len(raw)
    positions = extension_positions(raw)
    end = min(at+struct.unpack_from('>I', raw, at+4)[0] for at in positions)
    a, b = bytearray(raw[:end]), bytearray(packed[:end])
    for at in positions:
        a[at+4:at+8] = b[at+4:at+8] = b'\0'*4
    assert a == b
    table = DefaultTable('GSUB')
    table.data = packed
    font['GSUB'] = table
    after = serialized(font)
    new = TTFont(BytesIO(after))
    assert xml(new) == xml(old)
    assert new.getGlyphOrder() == old.getGlyphOrder()
    for tag in ('cmap', 'glyf', 'loca', 'hmtx', 'name'):
        assert old.reader[tag] == new.reader[tag]
    if shaper := shutil.which('hb-shape'):
        for name, data in (('old', before), ('new', after)):
            path = tmp_path/f'{name}.ttf'
            path.write_bytes(data)
            shaped = json.loads(subprocess.check_output(
                [shaper, str(path), 'ababa', '--features=calt=1', '--output-format=json']))
            assert [item['g'] for item in shaped] == ['clock_24']*5


def test_unsupported_mixed_lookups_retain_the_original_table():
    font = clock_font()
    original = font['GSUB']
    data = font.getTableData('GSUB')
    assert compact_layout(font, preserve_headers=True) == 0
    assert font['GSUB'] is original
    assert font.getTableData('GSUB') == data


def test_header_policy_comparison_keeps_the_smallest_valid_encoding():
    source = extension_font()
    raw = source.getTableData('GSUB')
    before = serialized(source)
    results = {}
    for policy in (False, True, None):
        font = TTFont(BytesIO(before))
        table = DefaultTable('GSUB')
        table.data = raw
        font['GSUB'] = table
        compact_layout(font, preserve_headers=policy)
        results[policy] = font.getTableData('GSUB')
        assert xml(TTFont(BytesIO(serialized(font)))) == xml(TTFont(BytesIO(before)))
    assert len(results[None]) == min(len(results[False]), len(results[True]))


def test_gpos_payloads_keep_complete_positioning_data_and_native_advances(tmp_path):
    font = fixture()
    font.cfg[USE_HARFBUZZ_REPACKER] = False
    for table in font['cmap'].tables:
        if table.isUnicode():
            table.cmap = {97: 'a', 98: 'b'}
    features = ['languagesystem DFLT dflt;']
    for index in range(12):
        features.append(f'lookup P{index} useExtension {{ pos a {index+1}; }} P{index};')
    features.append('feature kern { '+''.join(f'lookup P{i};' for i in range(12))+' } kern;')
    addOpenTypeFeaturesFromString(font, '\n'.join(features))
    before = serialized(font)
    old = TTFont(BytesIO(before))
    raw = font.getTableData('GPOS')
    packed = _pack_extensions(font, 'GPOS', original=raw)
    assert packed is not None and len(packed) < len(raw)
    table = DefaultTable('GPOS')
    table.data = packed
    font['GPOS'] = table
    after = serialized(font)
    new = TTFont(BytesIO(after))
    a, b = StringIO(), StringIO()
    old['GPOS'].toXML(XMLWriter(a), old)
    new['GPOS'].toXML(XMLWriter(b), new)
    assert a.getvalue() == b.getvalue()
    if shaper := shutil.which('hb-shape'):
        for name, data in (('old', before), ('new', after)):
            path = tmp_path/f'{name}.ttf'
            path.write_bytes(data)
            shaped = json.loads(subprocess.check_output(
                [shaper, str(path), 'ababa', '--features=kern=1', '--output-format=json']))
            assert [item['ax'] for item in shaped] == [379, 302, 379, 302, 379]


@pytest.mark.parametrize('change', ['version', 'feature_params', 'payload_offset',
                                   'metadata_after_payload', 'language_lookup_order'])
def test_unknown_metadata_and_out_of_bounds_payloads_are_rejected(change):
    font = extension_font()
    raw = bytearray(font.getTableData('GSUB'))
    if change == 'version':
        struct.pack_into('>I', raw, 0, 0x00010001)
    elif change == 'feature_params':
        start = struct.unpack_from('>H', raw, 6)[0]
        feature = start+struct.unpack_from('>H', raw, start+6)[0]
        struct.pack_into('>H', raw, feature, 2)
    elif change == 'payload_offset':
        position = min(extension_positions(raw))
        struct.pack_into('>I', raw, position+4, len(raw)+1)
    elif change == 'metadata_after_payload':
        end = min(at+struct.unpack_from('>I', raw, at+4)[0]
                  for at in extension_positions(raw))
        struct.pack_into('>H', raw, 6, end)
    else:
        start = struct.unpack_from('>H', raw, 4)[0]
        script = start+struct.unpack_from('>H', raw, start+6)[0]
        language = script+struct.unpack_from('>H', raw, script)[0]
        struct.pack_into('>H', raw, language, 2)
    assert _pack_extensions(font, 'GSUB', original=bytes(raw)) is None
