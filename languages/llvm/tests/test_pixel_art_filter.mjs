// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import * as hb from '../../shared/vendor/harfbuzzjs/index.mjs';
import {createPixelArtFilter, createSpriteDecoder, decodeSprite} from '../playground/pixel-art-filter.mjs';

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

async function loadDecoder() {
  const decoderBytes = await readFile(new URL('../fonts/sprite_decoder.ttf', import.meta.url));
  const decoderManifest = JSON.parse(await readFile(new URL('../fonts/sprite_decoder.json', import.meta.url), 'utf8'));
  return createSpriteDecoder(hb, decoderBytes, decoderManifest);
}

test('the decoder expands runs in row order and supplies the filter tile', async () => {
  const decoder = await loadDecoder();
  const palette = [
    0, 0xff804755, 0xff8065dc, 0xff62bbff,
    0xffbff2ff, 0xff79622d, 0xffbbc867, 0xff956854,
  ];
  assert.deepEqual(decodeSprite(decoder, ' F6\n16 '), Array(16).fill(palette[6]));
  assert.deepEqual(decodeSprite(decoder, '10 11 12 13 14 15 16 17 '.repeat(2)), [...palette, ...palette]);
  // Neither invalid bytes after count nor row boundaries terminate a run.
  const {results} = decoder.invoke([0x83, 0x84, ...Array(14).fill(0x0f), 2]);
  assert.deepEqual(results.map(result => Number(result.unsigned)),
    [0, ...Array(8).fill(palette[3]), ...Array(8).fill(palette[4])]);

  const sprite = decodeSprite(decoder, '10 15 e4');
  const filter = await createPixelArtFilter(hb, bytes, manifest);
  const filtered = filter.invoke([...sprite, 132, 0x9cefbd]).results;
  assert.deepEqual(filtered.map(result => Number(result.unsigned)),
    [0, 0xff555555, ...Array(14).fill(0xff9cefbd)]);
});

test('the decoder reports malformed tiles and clears pixel results', async () => {
  const decoder = await loadDecoder();
  const invalid = [
    ['', /before filling/],
    ['f3', /before filling/],
    ['a2 74', /more than 16 pixels/],
    ['83 84 11', /more than 16 pixels/],
    ['03 f4 11', /needs a length/],
    ['18 f1', /palette color/],
    ['10 '.repeat(17), /at most 16 runs/],
    ['0x83 84', /two-digit hex/],
    ['1010', /two-digit hex/],
  ];
  for (const [source, message] of invalid) {
    assert.throws(() => decodeSprite(decoder, source), message, source);
  }
  const {results} = decoder.invoke([0x83, ...Array(15).fill(0), 1]);
  assert.deepEqual(results.map(result => Number(result.unsigned)), [4, ...Array(16).fill(0)]);
});

test('oversized pastes send only the first extra run count to the font', async () => {
  const decoder = await loadDecoder();
  const observed = [];
  const spy = {
    invoke(args) {
      observed.push(args);
      return decoder.invoke(args);
    },
  };
  assert.throws(() => decodeSprite(spy, '10 '.repeat(100_000) + 'unread suffix'), /at most 16 runs/);
  assert.deepEqual(observed, [[...Array(16).fill(0x10), 17]]);
});

test('the decoder rejects incomplete shaping and can run again', async () => {
  const decoder = await loadDecoder();
  const disabled = {invoke: args => decoder.invoke(args, false)};

  assert.throws(() => decodeSprite(disabled, '83 84'), {name: 'IncompleteShaping'});
  assert.deepEqual(decodeSprite(decoder, '83 84'),
    [...Array(8).fill(0xff62bbff), ...Array(8).fill(0xffbff2ff)]);
});
