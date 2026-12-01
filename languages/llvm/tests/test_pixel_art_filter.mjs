// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import * as hb from '../../shared/vendor/harfbuzzjs/index.mjs';
import {createPixelArtFilter} from '../playground/pixel-art-filter.mjs';

const bytes = await readFile(new URL('../fonts/pixel_art_filter.ttf', import.meta.url));
const manifest = JSON.parse(await readFile(new URL('../fonts/pixel_art_filter.json', import.meta.url), 'utf8'));

test('the bundled font filters a tile and preserves alpha', async () => {
  const font = await createPixelArtFilter(hb, bytes, manifest);
  const pixels = [
    0x00000000, 0xff0000ff, 0x8000ff00, 0x01ff0000,
    0xffffffff, 0x807f7f7f, 0x00999999, 0x20ddffee,
    0xff010101, 0xff020202, 0xff030303, 0xff040404,
    0xffcbdced, 0x55abcdef, 0xcbfefefe, 0xfefffefe,
  ];

  for (const [threshold, tint] of [[0, 0x4abde2], [1, 0x4abde2], [77, 0x123456], [128, 0x9cefbd], [255, 0xfed440]]) {
    const expected = pixels.map(pixel => {
      const red = pixel & 255;
      const green = pixel >>> 8 & 255;
      const blue = pixel >>> 16 & 255;
      const luma = Math.floor((77 * red + 150 * green + 29 * blue + 128) / 256);
      return (pixel >>> 24) * 2 ** 24 + (luma >= threshold ? tint : luma * 0x010101);
    });
    const {results} = font.invoke([...pixels, threshold, tint]);
    assert.deepEqual(results.map(result => Number(result.unsigned)), expected, `threshold ${threshold}`);
  }
  assert.throws(() => font.invoke([...pixels, 128, 0x9cefbd], false), {name: 'IncompleteShaping'});
});

test('the preview rejects a matching font bundle that describes only part of a tile', async () => {
  const partialTile = {
    ...manifest,
    result_types: manifest.result_types.slice(0, 12),
    results: manifest.results.slice(0, 12),
  };
  await assert.rejects(createPixelArtFilter(hb, bytes, partialTile), /does not describe the 4 × 4 pixel-art filter/);
});
