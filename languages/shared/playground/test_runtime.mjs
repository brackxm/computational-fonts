// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import * as hb from '../vendor/harfbuzzjs/index.mjs';
import {RegisterFont} from './runtime.mjs';

const assets = new URL('../../llvm/fonts/', import.meta.url);

async function loadFont(name, annotations) {
  const [bytes, json] = await Promise.all([
    readFile(new URL(`${name}.ttf`, assets)),
    readFile(new URL(`${name}.json`, assets), 'utf8'),
  ]);
  const manifest = JSON.parse(json);
  if (annotations) manifest.entry_abi = {...manifest.entry_abi, ...annotations};
  return RegisterFont.create(hb, bytes, manifest);
}

const doubleRoundtrip = {
  float_parameters: [{argument: 0, name: 'bits', type: 'double'}],
  float_results: [
    {result: 0, path: [0], type: 'half'},
    {result: 1, path: [1], type: 'float'},
    {result: 2, path: [2], type: 'double'},
  ],
};

test('typed mixed registers execute arithmetic and preserve the raw result fields', async () => {
  const font = await loadFont('clang_floating_ldexp', {
    float_parameters: [{argument: 0, name: '0', type: 'float'}],
    float_results: [{result: 0, path: [], type: 'float'}],
  });
  const [result] = font.invokeTyped([1.5, '0x2']).results;
  const [raw] = font.invoke(['1069547520', 2]).results;
  assert.deepEqual(result, {...raw, type: 'float', value: 6});
  assert.equal(font.invokeTyped([1.5, -2n]).results[0].value, 0.375);
  assert.equal(font.invokeTyped([1.5, 2]).results[0].value, 6);
  assert.equal(font.invokeTyped([2 ** 128, 0]).results[0].value, Infinity);
  assert.equal(font.invokeTyped([2 ** -149, 0]).results[0].value, 2 ** -149);
  assert.throws(() => font.invokeTyped(['1.5', 2]), /Floating-point registers require a Number/);
  for (const invalid of [0.5, Infinity, 2 ** 53, true]) {
    assert.throws(() => font.invokeTyped([1.5, invalid]), /Integer registers require/);
  }
  assert.throws(() => font.invokeTyped([1.5]), /Wrong argument count/);
  assert.throws(() => font.invokeTyped([1.5, 2], false), {name: 'IncompleteShaping'});
});

test('typed half, single, and double results retain raw bits and IEEE special values', async () => {
  const font = await loadFont('fp16_roundtrip', doubleRoundtrip);
  const results = font.invokeTyped([1 + 2 ** -11 + 2 ** -25]).results;
  assert.deepEqual(results.map(r => r.type), ['half', 'float', 'double']);
  assert.deepEqual(results.map(r => r.value), Array(3).fill(1 + 2 ** -10));
  assert.deepEqual(results.map(r => r.hex), ['0x3c01', '0x3f802000', '0x3ff0040000000000']);
  for (const value of [-0, Infinity, -Infinity, NaN]) {
    for (const result of font.invokeTyped([value]).results) assert.equal(result.value, value);
  }
});

test('binary16 inputs and results round exactly with or without native Float16 accessors', async () => {
  const input = await loadFont('clang_half_ir', {
    float_parameters: [{argument: 1, name: '1', type: 'half'}],
    float_results: [{result: 0, path: [], type: 'double'}],
  });
  const output = await loadFont('fp16_roundtrip', doubleRoundtrip);
  const cases = [
    [0, 0], [-0, -0], [2 ** -25, 0], [-(2 ** -25), -0],
    [2 ** -25 + 2 ** -77, 2 ** -24], [2 ** -14 - 2 ** -25, 2 ** -14],
    [1 + 2 ** -11, 1], [1 + 2 ** -11 + 2 ** -25, 1 + 2 ** -10],
    [65520 - 2 ** -37, 65504], [65520, Infinity], [-65520, -Infinity],
    [Infinity, Infinity], [-Infinity, -Infinity], [NaN, NaN],
  ];
  const verify = () => {
    for (const [value, expected] of cases) {
      assert.equal(input.invokeTyped([0n, value, 1]).results[0].value, expected);
      assert.equal(output.invokeTyped([value]).results[0].value, expected);
    }
  };
  verify();
  const prototype = DataView.prototype;
  const descriptors = ['getFloat16', 'setFloat16'].map(name =>
    [name, Object.getOwnPropertyDescriptor(prototype, name)]);
  try {
    for (const [name] of descriptors) Object.defineProperty(prototype, name, {value: undefined, configurable: true});
    verify();
  } finally {
    for (const [name, descriptor] of descriptors) {
      if (descriptor) Object.defineProperty(prototype, name, descriptor);
      else delete prototype[name];
    }
  }
});

test('typed calls validate annotations without changing legacy register decoding', async () => {
  const font = await loadFont('fp16_roundtrip');
  const getRaw = () => font.invoke([0x3ff0000000000000n]).results;
  const original = getRaw();
  assert.deepEqual(font.invokeTyped([0x3ff0000000000000n]).results, original);
  const parameter = {argument: 0, name: 'bits', type: 'double'};
  const result = {result: 0, path: [0], type: 'half'};
  const invalid = [null, [], {float_parameters: null}, {float_results: {}},
    {float_parameters: [parameter, parameter]}, {float_results: [result, result]},
    {float_parameters: [{...parameter, argument: 1}]}, {float_results: [{...result, result: -1}]},
    {float_parameters: [{...parameter, type: 'float'}]}, {float_results: [{...result, type: 'fp128'}]},
    {float_parameters: [{...parameter, name: []}]}, {float_results: [{...result, path: [-1]}]},
  ];
  for (const annotations of invalid) {
    font.manifest.entry_abi = annotations;
    assert.throws(() => font.invokeTyped([0x3ff0000000000000n]), /Invalid floating-point entry ABI/);
    assert.deepEqual(getRaw(), original);
  }
});
