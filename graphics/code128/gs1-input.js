// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

const GS1_ENGINE = typeof module === 'undefined'
  ? (typeof GS1SyntaxEngine === 'undefined' ? null : GS1SyntaxEngine)
  : require('./vendor/gs1encoder/gs1encoder.js');
const MAX_GS1_DATA = 48;
// Union of the GS1 field alphabets. The syntax engine checks each AI's own set.
const gs1Characters = /^[A-Za-z0-9!"#%&'()*+,\-./:;<=>?_]+$/;
let gs1Initialization;
let gs1Engine;
let gs1Unavailable = false;

function loadGS1() {
  gs1Initialization ??= Promise.resolve().then(() => GS1_ENGINE?.create()).then(engine => {
    gs1Engine = engine;
    gs1Unavailable = !engine;
    return !gs1Unavailable;
  }, () => {
    gs1Unavailable = true;
    return false;
  });
  return gs1Initialization;
}

function prepareGS1(value) {
  const bracketed = value.startsWith('(');
  if (!bracketed && (value.length > MAX_GS1_DATA || !/^\d{2}/.test(value) ||
      !value.split('|').every(field => gs1Characters.test(field)))) {
    return {error: 'Enter up to 48 GS1 characters, starting with an AI. Use | only between data fields.'};
  }
  if (bracketed) {
    // Escaped literal parentheses cannot start AI markup.
    const markup = value.replace(/\\\(/g, 'X');
    if (value.length > MAX_GS1_DATA * 2 || !/^\(\d{2,4}\)/.test(markup) || !gs1Characters.test(markup)) {
      return {error: 'Use bracketed GS1 data such as (01)09506000134352, with up to 48 encoded characters.'};
    }
    if (/\((?=\d)(?!\d{2,4}\))/.test(markup)) {
      return {error: 'Close each AI after 2–4 digits. Use \\( for a literal opening parenthesis before digits.'};
    }
  }
  if (gs1Unavailable) return {error: 'The GS1 validator could not load.'};
  if (!gs1Engine) return {error: 'Loading the GS1 validator…', pending: true};

  try {
    if (bracketed) {
      // Preserve literal parentheses in existing inputs such as (10)LOT(A).
      gs1Engine.aiDataStr = value.replace(/\\\(|\((?!\d)/g, '\\(');
    } else {
      gs1Engine.dataStr = '^' + value.replaceAll('|', '^');
      // Regenerate the separators from parsed AIs. The engine is lenient
      // when reading an extra separator after a predefined-length AI.
      gs1Engine.aiDataStr = gs1Engine.aiDataStr;
    }
    const payload = gs1Engine.dataStr.slice(1).replaceAll('^', '|');
    if (payload.length > MAX_GS1_DATA) return {error: 'The encoded GS1 data must fit within 48 characters.'};
    if (!bracketed && value !== payload) {
      return {error: 'Use | only where an FNC1 separator is required. Try bracketed input to add separators automatically.'};
    }
    if (!payload.split('|').every(field => gs1Characters.test(field))) {
      return {error: 'This font cannot encode one or more characters in the GS1 data.'};
    }
    const hri = gs1Engine.hri;
    const ais = hri.map(field => field.slice(0, field.indexOf(')') + 1));
    if (new Set(ais).size !== ais.length) return {error: 'Each AI may appear only once in a label.'};
    return {payload, caption: hri.join(' ')};
  } catch (error) {
    return {error: error.message};
  }
}

if (typeof module !== 'undefined') module.exports = {loadGS1, prepareGS1};
