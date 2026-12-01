// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import * as hb from '../../shared/vendor/harfbuzzjs/index.mjs';
import {createTelemetryDecoder, decodeTelemetry, packTelemetryFrame} from '../playground/binary-telemetry.mjs';

const bytes = await readFile(new URL('../fonts/binary_telemetry.ttf', import.meta.url));
const manifest = JSON.parse(await readFile(new URL('../fonts/binary_telemetry.json', import.meta.url), 'utf8'));
const normal = 'A5 10 2A 02 01 ED 00 E6 01 E4 0C 59';
const hex = frame => Buffer.from(frame).toString('hex');
const normalBytes = [...Buffer.from(normal.replaceAll(' ', ''), 'hex')];

function checksum(payload) {
  // Compute the polynomial remainder by long division, independently of the C loop.
  let remainder = BigInt(`0x${hex(payload)}00`);
  for (let bit = payload.length * 8 + 7; bit >= 8; bit--) {
    if ((remainder >> BigInt(bit)) & 1n) remainder ^= 0x107n << BigInt(bit - 8);
  }
  return Number(remainder);
}

test('hex input preserves byte boundaries and packs little-endian words', () => {
  const expected = [0x022a10a5, 0xe600ed01, 0x590ce401];
  assert.deepEqual(packTelemetryFrame(normal), expected);
  assert.deepEqual(packTelemetryFrame(' a5102a02\n01 ed00e6\t01e40c59 '), expected);
  assert.deepEqual(packTelemetryFrame(hex(normalBytes)), expected);
  for (const [source, message] of [
    ['', /exactly 12 bytes/],
    [`${normal} 01`, /exactly 12 bytes/],
    [normal.slice(3), /exactly 12 bytes/],
    [normal.replace('A5', 'A 5'), /two hex digits/],
    [normal.replace('A5', '0xA5'), /two hex digits/],
    [normal.replace('A5', 'AG'), /two hex digits/],
    [' '.repeat(257), /256 characters/],
  ]) {
    assert.throws(() => packTelemetryFrame(source), message, source);
  }
});

test('the bundled font decodes little-endian fields and sign-extends temperature', async () => {
  const decoder = await createTelemetryDecoder(hb, bytes, manifest);
  assert.deepEqual(decodeTelemetry(decoder, normal),
    {flags: 0, sensor: 42, sequence: 258, temperature: 237, humidity: 486, voltage: 3300});
  assert.deepEqual(decodeTelemetry(decoder, 'A5 11 07 FF FF 82 FF E8 03 BE 0A 6B'),
    {flags: 1, sensor: 7, sequence: 65535, temperature: -126, humidity: 1000, voltage: 2750});
  assert.deepEqual(decodeTelemetry(decoder, 'A5 12 FF 01 80 00 00 00 00 C2 0B 05'),
    {flags: 2, sensor: 255, sequence: 32769, temperature: 0, humidity: 0, voltage: 3010});

  const frame = [0xa5, 0x13, 0, 0, 0, 0, 0x80, 1, 0, 0xff, 0xff];
  assert.deepEqual(decodeTelemetry(decoder, hex([...frame, checksum(frame)])),
    {flags: 3, sensor: 0, sequence: 0, temperature: -32768, humidity: 1, voltage: 65535});
});

test('the font rejects every single-bit error and returns the computed checksum', async () => {
  const decoder = await createTelemetryDecoder(hb, bytes, manifest);
  assert.equal(checksum(Buffer.from('123456789')), 0xf4);
  for (let byte = 0; byte < normalBytes.length; byte++) {
    for (let bit = 0; bit < 8; bit++) {
      const damaged = normalBytes.slice();
      damaged[byte] ^= 1 << bit;
      const {results} = decoder.invoke(packTelemetryFrame(hex(damaged)));
      const expectedStatus = byte === 0 ? 1 : 2;
      assert.deepEqual(results.map(result => Number(result.unsigned)),
        [expectedStatus, checksum(damaged.slice(0, -1)), 0, 0, 0, 0, 0, 0], `byte ${byte}, bit ${bit}`);
    }
  }
  assert.throws(() => decodeTelemetry(decoder, normal.slice(0, -2) + '58'),
    {message: 'Checksum mismatch. Last byte 58. Computed checksum 59.'});
  assert.throws(() => decodeTelemetry(decoder, normal.replace('2A', '2B')),
    {message: 'Checksum mismatch. Last byte 59. Computed checksum 20.'});
});

test('semantic checks run after the checksum passes', async () => {
  const decoder = await createTelemetryDecoder(hb, bytes, manifest);
  for (const [byte, value, message] of [
    [1, 0x20, /protocol version 1/],
    [1, 0x14, /reserved flag/],
    [1, 0x18, /reserved flag/],
    [8, 0x04, /humidity must be/],
  ]) {
    const frame = normalBytes.slice(0, -1);
    frame[byte] = value;
    assert.throws(() => decodeTelemetry(decoder, hex([...frame, checksum(frame)])), message);
  }
});

test('the browser rejects a font with the wrong entry point or register layout', async () => {
  for (const changes of [{function: 'another_demo'}, {result_types: manifest.result_types.slice(1)}]) {
    await assert.rejects(createTelemetryDecoder(hb, bytes, {...manifest, ...changes}), /does not describe/);
  }
});
