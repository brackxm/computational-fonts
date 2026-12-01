// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
import {RegisterFont} from '../../shared/playground/runtime.mjs';

const operators = new Map([
  ['+', {code: 0, precedence: 1}],
  ['-', {code: 1, precedence: 1}],
  ['*', {code: 2, precedence: 2}],
  ['/', {code: 3, precedence: 2}],
]);
const literalCount = 4;
const instructionCount = 3;
const zeroRegister = 7;
const integerToken = /^[0-9]+$/;
const missingOperator = 'Use +, −, ×, or ÷ between operands.';
const statuses = [
  null,
  'Cannot divide by zero.',
  'An intermediate result is outside −32768 to 32767.',
];

class ExpressionError extends Error {}

function instruction(code, left, right) {
  return code | left << 2 | right << 5;
}

export function compileExpression(source) {
  if (source.length > 96) throw new ExpressionError('Use at most 96 characters.');
  const normalized = source.replaceAll('−', '-').replaceAll('×', '*').replaceAll('÷', '/');
  if (/[^0-9+*/()\s-]/.test(normalized)) {
    throw new ExpressionError('Use only integers, parentheses, and the operators +, −, ×, and ÷.');
  }
  const tokens = normalized.match(/[0-9]+|[^\s]/g) ?? [];
  const literals = [];
  const instructions = [];
  let position = 0;

  function parseOperand() {
    if (tokens[position] === '(') {
      position++;
      const register = parseExpression(1);
      if (position === tokens.length) throw new ExpressionError('Close each opening parenthesis.');
      if (tokens[position++] !== ')') throw new ExpressionError(missingOperator);
      return register;
    }

    const signToken = tokens[position];
    if (signToken === '+' || signToken === '-') position++;
    const sign = signToken === '-' ? -1 : 1;
    const token = tokens[position++];
    if (!integerToken.test(token)) throw new ExpressionError('Enter an integer or a parenthesized expression.');
    const value = Number(token) * sign;
    if (value < -32768 || value > 32767) throw new ExpressionError('Use integers from −32768 to 32767.');
    if (literals.length === literalCount) throw new ExpressionError('Use up to three arithmetic operations.');
    literals.push(value === 0 ? 0 : value);
    return literals.length - 1;
  }

  function parseExpression(minimumPrecedence) {
    let left = parseOperand();
    let operator = operators.get(tokens[position]);
    while (operator && operator.precedence >= minimumPrecedence) {
      position++;
      const right = parseExpression(operator.precedence + 1);
      instructions.push(instruction(operator.code, left, right));
      left = literalCount + instructions.length - 1;
      operator = operators.get(tokens[position]);
    }
    return left;
  }

  let result = parseExpression(1);
  if (tokens[position] === ')') throw new ExpressionError('Remove the unmatched closing parenthesis.');
  if (position !== tokens.length) throw new ExpressionError(missingOperator);
  while (instructions.length < instructionCount) {
    // Fill the remaining slots with copies so register 6 holds the answer.
    instructions.push(instruction(0, result, zeroRegister));
    result = literalCount + instructions.length - 1;
  }
  while (literals.length < literalCount) literals.push(0);
  const program = instructions.reduce((word, encoded, index) => word | encoded << (8 * index), 0);
  return [...literals, program];
}

export async function createExpressionCalculator(hb, bytes, manifest) {
  const expected = ['i16', 'i16', 'i16', 'i16', 'i32'];
  const parameters = manifest?.parameter_types;
  if (manifest?.function !== 'tiny_expression' ||
      !Array.isArray(parameters) || parameters.length !== expected.length ||
      !expected.every((type, index) => type === parameters[index]) ||
      !Array.isArray(manifest.result_types) || manifest.result_types.length !== 1 ||
      manifest.result_types[0] !== 'i32') {
    throw new Error('The font bundle does not describe the expression calculator.');
  }
  return RegisterFont.create(hb, bytes, manifest);
}

export function evaluateExpression(calculator, source) {
  const {results} = calculator.invoke(compileExpression(source));
  const packed = Number(results[0].unsigned);
  const status = packed >>> 16;
  if (status !== 0) {
    if (statuses[status]) throw new ExpressionError(statuses[status]);
    throw new Error('The calculator font rejected the compiled expression.');
  }
  return packed << 16 >> 16;
}

async function loadCalculatorAsset(extension, label, read, signal) {
  try {
    const url = new URL(`../fonts/tiny_expression.${extension}`, import.meta.url);
    const response = await fetch(url, {signal});
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return await read(response);
  } catch (cause) {
    throw new Error(`Could not load the calculator ${label}.`, {cause});
  }
}

async function loadExpressionCalculator() {
  const controller = new AbortController();
  const {signal} = controller;
  try {
    const [hb, bytes, manifest] = await Promise.all([
      import('../../shared/vendor/harfbuzzjs/index.mjs'),
      loadCalculatorAsset('ttf', 'font', response => response.arrayBuffer(), signal),
      loadCalculatorAsset('json', 'manifest', response => response.json(), signal),
    ]);
    return createExpressionCalculator(hb, bytes, manifest);
  } finally {
    controller.abort();
  }
}

export async function startExpressionCalculator() {
  const form = document.querySelector('#calculator');
  const fieldset = form.querySelector('fieldset');
  const input = form.querySelector('#expression');
  const output = form.querySelector('#result');

  function report(message, failed = false) {
    output.toggleAttribute('data-error', failed);
    if (output.value !== message) output.value = message;
  }

  const calculator = await loadExpressionCalculator();
  let composing = false;

  function calculate() {
    input.removeAttribute('aria-invalid');
    try {
      report(String(evaluateExpression(calculator, input.value)));
    } catch (error) {
      if (error instanceof ExpressionError) input.setAttribute('aria-invalid', 'true');
      report(error.name === 'IncompleteShaping' ? 'HarfBuzz could not finish this calculation.' : error.message, true);
    }
  }

  form.addEventListener('submit', event => {
    event.preventDefault();
    // Enter can submit the form while the input method still owns the draft.
    if (!composing) calculate();
  });
  input.addEventListener('compositionstart', () => {
    composing = true;
  });
  input.addEventListener('compositionend', () => {
    composing = false;
  });
  input.addEventListener('input', () => {
    input.removeAttribute('aria-invalid');
    report('Ready to calculate.');
  });
  for (const example of form.querySelectorAll('button[data-expression]')) {
    example.addEventListener('click', () => {
      input.value = example.dataset.expression;
      calculate();
    });
  }
  fieldset.disabled = false;
  calculate();
}
