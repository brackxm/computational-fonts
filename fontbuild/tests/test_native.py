# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Optional native packing preserves complete layouts and bounded fallbacks."""
from io import BytesIO
import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.DefaultTable import DefaultTable
from fontTools.ttLib.tables.otBase import OTLOffsetOverflowError, have_uharfbuzz

from fontbuild import compact_native_layout, native
from test_layout import clock_font, xml
from test_storage import serialized


@pytest.mark.skipif(not have_uharfbuzz, reason='optional native repacker unavailable')
@pytest.mark.parametrize('raw', [False, True])
def test_native_encoding_retains_all_layout_records_glyphs_and_clock_steps(raw, tmp_path):
    font = clock_font(count=24)
    before = serialized(font)
    old = TTFont(BytesIO(before))
    if raw:
        table = DefaultTable('GSUB')
        table.data = font.getTableData('GSUB')
        font['GSUB'] = table
    assert compact_native_layout(font) > 0
    after = serialized(font)
    assert len(after) < len(before)
    new = TTFont(BytesIO(after))
    assert xml(new) == xml(old)
    assert new.getGlyphOrder() == old.getGlyphOrder()
    for tag in ('glyf', 'loca', 'cmap', 'hmtx', 'name'):
        assert new.reader[tag] == old.reader[tag]
    if shaper := shutil.which('hb-shape'):
        for name, data in (('old', before), ('new', after)):
            path = tmp_path/f'{name}.ttf'
            path.write_bytes(data)
            shaped = json.loads(subprocess.check_output(
                [shaper, str(path), 'ababa', '--features=calt=1', '--output-format=json']))
            assert [item['g'] for item in shaped] == ['clock_24']*5


def test_missing_native_support_retains_the_original_object_and_bytes(monkeypatch):
    font = clock_font()
    table = font['GSUB']
    data = font.getTableData('GSUB')
    monkeypatch.setattr(native, 'have_uharfbuzz', False)
    assert compact_native_layout(font) == 0
    assert font['GSUB'] is table
    assert font.getTableData('GSUB') == data


@pytest.mark.skipif(not have_uharfbuzz, reason='optional native repacker unavailable')
@pytest.mark.parametrize('failure', ['native', 'offset', 'timeout'])
def test_repacker_errors_leave_the_original_encoding_intact(monkeypatch, failure):
    from uharfbuzz import RepackerError
    font = clock_font()
    table = font['GSUB']
    data = font.getTableData('GSUB')
    def fail(*args):
        if failure == 'native':
            raise RepackerError()
        if failure == 'offset':
            raise OTLOffsetOverflowError(None)
        raise subprocess.TimeoutExpired(['native_worker'], 15)
    monkeypatch.setattr(native, '_pack_native', fail)
    assert compact_native_layout(font) == 0
    assert font['GSUB'] is table
    assert font.getTableData('GSUB') == data


@pytest.mark.skipif(not have_uharfbuzz, reason='optional native repacker unavailable')
@pytest.mark.parametrize('candidate', ['excessive_reuse', 'same_padded_size'])
def test_sanitizer_and_actual_storage_limits_retain_original_bytes(monkeypatch, candidate):
    font = clock_font(count=4)
    table = font['GSUB']
    data = font.getTableData('GSUB')
    assert len(data) % 4 == 0
    packed = b'\0'*(len(data)//3) if candidate == 'excessive_reuse' else data[:-2]
    monkeypatch.setattr(native, '_pack_native', lambda *args: packed)
    assert compact_native_layout(font) == 0
    assert font['GSUB'] is table
    assert font.getTableData('GSUB') == data


def test_non_layout_and_missing_tables_are_retained():
    font = clock_font()
    assert compact_native_layout(font, 'name') == 0
    assert compact_native_layout(font, 'GPOS') == 0


@pytest.mark.skipif(not have_uharfbuzz, reason='optional native repacker unavailable')
def test_failed_worker_output_is_not_used(monkeypatch):
    font = clock_font()
    table = font['GSUB']
    data = font.getTableData('GSUB')
    monkeypatch.setattr(native.subprocess, 'run',
                        lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout=b'invalid'))
    assert compact_native_layout(font) == 0
    assert font['GSUB'] is table
    assert font.getTableData('GSUB') == data


@pytest.mark.skipif(not have_uharfbuzz, reason='optional native repacker unavailable')
@pytest.mark.parametrize('error', [FileNotFoundError, PermissionError, BlockingIOError])
def test_worker_launch_errors_retain_the_original_encoding(monkeypatch, error):
    font = clock_font()
    table = font['GSUB']
    data = font.getTableData('GSUB')

    def fail(*args, **kwargs):
        raise error('native worker could not start')

    monkeypatch.setattr(native.subprocess, 'run', fail)
    assert compact_native_layout(font) == 0
    assert font['GSUB'] is table
    assert font.getTableData('GSUB') == data
