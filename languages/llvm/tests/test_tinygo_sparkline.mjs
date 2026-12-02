// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import * as hb from '../../shared/vendor/harfbuzzjs/index.mjs';
import {createSparklineFont, packReadings} from '../playground/tinygo-sparkline.mjs';

const llvm = new URL('../fonts/tinygo_sparkline', import.meta.url);
const wasm = new URL('../../wasm/playground/assets/tinygo-sparkline', import.meta.url);

async function openFont(url, backend) {
  const [bytes, manifest] = await Promise.all([
    readFile(new URL(`${url.href}.ttf`)),
    readFile(new URL(`${url.href}.json`), 'utf8').then(JSON.parse),
  ]);
  return createSparklineFont(hb, bytes, manifest, backend);
}

function reference(readings) {
  const rows = readings.map(celsius => 7 - Math.min(7, Math.max(0, Math.round((celsius + 20) / 10))));
  let mask = 0n;
  for (const [column, current] of rows.entries()) {
    const previous = rows[column - 1] ?? current;
    for (let row = 0; row < 8; row++) {
      if (row >= Math.min(previous, current) && row <= Math.max(previous, current)) {
        mask |= 1n << BigInt(8 * column + row);
      }
    }
  }
  return mask;
}

test('packs exactly eight signed temperatures into two words', () => {
  assert.deepEqual(packReadings(' −10 0 20 10\n30 40   20 30 '), [0x006400c80000ff9cn, 0x012c00c80190012cn]);
  assert.deepEqual(packReadings('-0.1 0.1 -3276.8 3276.7 0 0 0 0'), [0x7fff80000001ffffn, 0n]);
  assert.deepEqual(packReadings('.5 −.5 +.5 10. 0 0 0 0'), packReadings('0.5 -0.5 0.5 10 0 0 0 0'));
  assert.throws(() => packReadings('1 2 3'), /exactly eight/);
  assert.throws(() => packReadings('0 0 0 0 0 0 0 0.05'), /one decimal/);
  assert.throws(() => packReadings('0 0 0 0 0 0 0 .'), /one decimal/);
  assert.throws(() => packReadings('3276.8 0 0 0 0 0 0 0'), /3276.7/);
});

test('the LLVM and Wasm fonts draw the same connected 8 × 8 sparkline', async () => {
  const [llvmFont, wasmFont, module] = await Promise.all([
    openFont(llvm, 'llvm'),
    openFont(wasm, 'wasm'),
    readFile(new URL(`${wasm.href}.wasm`)).then(bytes => WebAssembly.compile(bytes)),
  ]);
  const native = new WebAssembly.Instance(module);
  assert.deepEqual(WebAssembly.Module.imports(module), []);
  const warming = [-20, -10, 0, 10, 20, 30, 40, 50];
  assert.equal(reference(warming), 0x03060c183060c080n);
  for (const readings of [
    warming,
    [...warming].reverse(),
    [-10, 0, 20, 10, 30, 40, 20, 30],
    [0, 0, 0, 0, 0, 0, 0, 0],
    [-3276.8, 3276.7, -15.1, -15, 44.9, 45, 50, -20],
    [0.1, -0.1, 15, 15.1, -5.1, -5, 5, 4.9],
  ]) {
    const words = packReadings(readings.join(' '));
    const expected = reference(readings);
    for (const font of [llvmFont, wasmFont]) {
      assert.equal(BigInt(font.invoke(words).results[0].unsigned), expected, readings.join(', '));
    }
    assert.equal(BigInt.asUintN(64, native.exports.run(...words)), expected);
  }
});
