// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import * as hb from '../../shared/vendor/harfbuzzjs/index.mjs';
import {compileExpression, createExpressionCalculator, evaluateExpression} from '../playground/tiny-expression.mjs';

const bytes = await readFile(new URL('../fonts/tiny_expression.ttf', import.meta.url));
const manifest = JSON.parse(await readFile(new URL('../fonts/tiny_expression.json', import.meta.url), 'utf8'));

test('the browser compiles complete expressions into a program and four literals', () => {
  assert.deepEqual(compileExpression('(12 + 8) * 3 - 7'), [12, 8, 3, 7, 0x755220]);
  for (const [source, message] of [
    ['', /enter an integer/i],
    ['1.5 + 2', /use only integers/i],
    ['(2 ^ 3)', /use only integers/i],
    ['2 ** 3', /enter an integer/i],
    ['(1 + 2', /close each opening/i],
    ['(1 2)', /between operands/],
    ['1 + 2)', /unmatched closing parenthesis/],
    ['1 + 2 + 3 + 4 + 5', /up to three/],
    ['2 + 32768', /use integers/i],
    [' '.repeat(96) + '1', /96 characters/],
  ]) {
    assert.throws(() => compileExpression(source), message, source);
  }
});

test('the bundled font executes precedence, parentheses, and signed arithmetic', async () => {
  const calculator = await createExpressionCalculator(hb, bytes, manifest);
  for (const [source, answer] of [
    ['2 + 3 * 4', 14],
    ['(12 + 8) * 3 - 7', 53],
    ['(1+2)*(3+4)', 21],
    ['20-4-3', 13],
    ['24 / 6 / 2', 2],
    ['−17 ÷ +5', -3],
    ['17 / -5', -3],
    ['-32768 / 1', -32768],
    ['-32768', -32768],
    ['2 × −3', -6],
    ['7 - 7', 0],
  ]) {
    assert.equal(evaluateExpression(calculator, source), answer, source);
  }

  for (const [source, message] of [
    ['1 / (2 - 2)', /divide by zero/],
    ['32767 + 1 - 1', /intermediate result/],
    ['-32768 - 1', /intermediate result/],
    ['-32768 / -1', /intermediate result/],
    ['182 * 181', /intermediate result/],
    ['32767 + 1 + (1 / 0)', /intermediate result/],
  ]) {
    assert.throws(() => evaluateExpression(calculator, source), message, source);
  }

  // Forward register references and a nonzero reserved byte both clear the result.
  for (const program of [0x00f8f010, 0x01755220]) {
    const {results} = calculator.invoke([12, 8, 3, 7, program]);
    assert.equal(Number(results[0].unsigned), 0x30000);
  }
});

test('the browser rejects the wrong entry point or register layout', async () => {
  for (const changes of [{function: 'another_demo'}, {result_types: ['i16']}]) {
    await assert.rejects(createExpressionCalculator(hb, bytes, {...manifest, ...changes}), /does not describe/);
  }
});
