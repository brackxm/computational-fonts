// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

const MAX_CODE128_LENGTH = 128; // Matches MAX_LENGTH in build.py.
const labelCode128 = /^[\x20-\x7e\xA0-\xFF\u2400-\u241f\u2421]+$/;
const MAX_LABELS = 100;
const MAX_LABEL_SOURCE = 128 * 1024;
const BARCODE_MEASURE_SIZE = 204.8;
const A4_PRINTABLE_WIDTH_MM = 210 - 24; // Portrait A4 with the print margins from both pages.
const PRINT_REFERENCE_DPI = 300;
const BYTE_ALIAS_BASE = 0xE200; // Matches the browser byte alphabet in build.py.
const EDGE_SPACE_CAPTION = '␣';
const NONBREAKING_SPACE_CAPTION = '⟨NBSP⟩';
const SOFT_HYPHEN_CAPTION = '⟨SHY⟩';
const CSV_HEADING_ESCAPES = {
  '\\': '\\\\',
  '\f': '\\f',
  '\n': '\\n',
  '\r': '\\r',
  '\t': '\\t',
  '\u00a0': '\\u00A0',
  '\u00ad': '\\u00AD',
  '\ufeff': '\\uFEFF',
};
const gs1ForLabel = typeof module === 'undefined' ? prepareGS1 : require('./gs1-input.js').prepareGS1;

function barcodeText(payload, isGS1) {
  if (!isGS1) return payload;
  // Use one private-use run and the font's explicit GS1 and FNC1 glyphs.
  return '\uE100' + Array.from(payload, character => character === '|'
    ? '\uE101' : String.fromCharCode(BYTE_ALIAS_BASE + character.charCodeAt(0))).join('');
}

function barcodeAccessibleName(caption, isGS1) {
  if (isGS1) return `GS1-128 barcode for ${caption}`;
  const text = caption.replaceAll(EDGE_SPACE_CAPTION, ' ').replaceAll(NONBREAKING_SPACE_CAPTION, '\u00a0');
  // Accessible names flatten whitespace, including all-space data.
  const spoken = text.replace(/[ \u00a0]+/g, (spacing, start) => {
    if (spacing === ' ' && start > 0 && start < text.length - 1) return ' ';
    const groups = spacing.match(/ +|\u00a0+/g).map(group => {
      const unit = group[0] === ' ' ? 'space' : 'nonbreaking space';
      return `${group.length} ${unit}${group.length === 1 ? '' : 's'}`;
    });
    return ` ${groups.join(', ')} `;
  });
  return `Code 128 barcode for ${spoken.replaceAll(SOFT_HYPHEN_CAPTION, ' soft hyphen ').trim()}`;
}

function barcodeModules(width, payloadLength, isGS1) {
  // At BARCODE_MEASURE_SIZE each module is two CSS pixels. Quiet zones,
  // start, checksum and stop total 55 modules. Data symbols add 11 each.
  const modules = Math.round(width / 2);
  const symbols = (modules - 55) / 11;
  const minSymbols = Math.ceil(payloadLength / 2) + Number(isGS1);
  // Plain Code 128 can need a SHIFT and FNC4 for a byte. GS1 can always
  // encode its data in Set B with a leading FNC1.
  const maxSymbols = isGS1 ? payloadLength + 1 : payloadLength * 3;
  if (!Number.isInteger(symbols) || symbols < minSymbols || symbols > maxSymbols ||
      Math.abs(width - modules * 2) > .1) return null;
  return modules;
}

function hasNarrowPrintBars(moduleCount, availableWidthMm, maxFontPt = 100) {
  const fittedWidthMm = availableWidthMm / moduleCount;
  const cappedWidthMm = maxFontPt / 72 * 25.4 / (BARCODE_MEASURE_SIZE / 2);
  return Math.min(fittedWidthMm, cappedWidthMm) * PRINT_REFERENCE_DPI / 25.4 < 2;
}

function updateScrollTabStop(element) {
  if (!element.hidden && element.scrollWidth > element.clientWidth) element.tabIndex = 0;
  else element.removeAttribute('tabindex');
}

function observePreviewWidth(preview, onWidthChange) {
  if (typeof ResizeObserver !== 'function') return;
  // Scrollbars can change the preview width without resizing the window.
  let width;
  new ResizeObserver(([entry]) => {
    if (entry.contentRect.width === width) return;
    width = entry.contentRect.width;
    onWidthChange();
  }).observe(preview);
}

function prepareHex(value) {
  const hex = value.replace(/^[ \t]+|[ \t]+$/g, '');
  const groups = hex.split(/[ \t]+/);
  const digits = groups.join('');
  if (digits.length > MAX_CODE128_LENGTH * 2 || !groups.every(group => /^(?:[\da-f]{2})+$/i.test(group))) {
    return {error: `Enter 1–${MAX_CODE128_LENGTH} hex bytes on one line, such as 41 00 80 FF.`};
  }
  const pairs = digits.match(/../g);
  const payload = pairs.map(pair => String.fromCharCode(BYTE_ALIAS_BASE + parseInt(pair, 16))).join('');
  return {payload, caption: pairs.join(' ').toUpperCase()};
}

function prepareLabel(value, mode) {
  if (typeof value !== 'string') return {error: 'Select a column with a barcode value.'};
  if (mode === 'gs1') return gs1ForLabel(value);
  if (mode === 'hex') return prepareHex(value);
  if (value.length > MAX_CODE128_LENGTH || !labelCode128.test(value)) {
    return {error: `Use 1–${MAX_CODE128_LENGTH} supported characters on one line.`};
  }
  const caption = value
    .replace(/^ +| +$/g, spaces => EDGE_SPACE_CAPTION.repeat(spaces.length))
    .replaceAll('\u00a0', NONBREAKING_SPACE_CAPTION)
    .replaceAll('\u00ad', SOFT_HYPHEN_CAPTION);
  return caption === value ? {payload: value} : {payload: value, caption};
}

function parseLabelLines(text) {
  if (text.length > MAX_LABEL_SOURCE) return {error: 'The input is too large.'};
  return {
    records: text.split(/\r\n|\n|\r/).flatMap((value, i) =>
      value === '' ? [] : [{cells: [value], line: i + 1}]),
  };
}

function parseLabelCsv(text) {
  const dataStart = text.startsWith('\ufeff') ? 1 : 0;
  if (text.length - dataStart > MAX_LABEL_SOURCE) return {error: 'The CSV is too large.'};
  text = text.slice(dataStart);
  if (text.includes('\0')) return {error: 'The CSV contains NUL characters. Save it as UTF-8.'};
  const rows = [];
  let cells = [];
  let cell = '';
  let quoted = false;
  let closed = false;
  let rowStart = 0;
  let line = 1;
  let rowLine = 1;
  const finishCell = () => {
    cells.push(cell);
    cell = '';
    closed = false;
  };
  const finishRow = end => {
    if (end > rowStart) {
      finishCell();
      rows.push({cells, line: rowLine});
    }
    cells = [];
  };

  for (let i = 0; i < text.length; i++) {
    const character = text[i];
    if (character === '\r' || character === '\n') {
      const end = i;
      if (character === '\r' && text[i + 1] === '\n') i++;
      if (quoted) {
        cell += text.slice(end, i + 1);
      } else {
        finishRow(end);
        rowStart = i + 1;
        rowLine = line + 1;
      }
      line++;
    } else if (quoted) {
      if (character !== '"') {
        cell += character;
      } else if (text[i + 1] === '"') {
        cell += '"';
        i++;
      } else {
        quoted = false;
        closed = true;
      }
    } else if (character === ',') {
      finishCell();
    } else if (character === '"' && cell === '' && !closed) {
      quoted = true;
    } else if (closed || character === '"') {
      return {error: `CSV line ${line} has an unexpected quote or text after a closing quote.`};
    } else {
      cell += character;
    }
  }
  if (quoted) return {error: `CSV line ${rowLine} starts a quoted field that never closes.`};
  finishRow(text.length);
  const header = rows.shift();
  if (!header) return {error: 'Add a CSV header and at least one data row.'};
  const mismatch = rows.find(row => row.cells.length !== header.cells.length);
  if (mismatch) {
    return {error: `CSV line ${mismatch.line} has ${mismatch.cells.length} columns. The header has ${header.cells.length}.`};
  }
  return {headers: header.cells, records: rows};
}

function csvColumnLabel(name, index) {
  if (!name) return `Column ${index + 1}`;
  // Native options collapse repeated spaces and line breaks.
  const visible = name.replace(/[\\\f\n\r\t\u00a0\u00ad\ufeff]|^ +| {2,}| +$/g, characters =>
    characters[0] === ' ' ? '\\x20'.repeat(characters.length) : CSV_HEADING_ESCAPES[characters]);
  return `${index + 1} · ${visible}`;
}

function chooseBarcodeColumn(headers, selectedIndex, nextHeaders) {
  if (headers.length) {
    const name = headers[selectedIndex];
    if (!name?.trim() || headers.indexOf(name) !== headers.lastIndexOf(name)) return -1;
    const index = nextHeaders.indexOf(name);
    return index === nextHeaders.lastIndexOf(name) ? index : -1;
  }
  if (nextHeaders.length === 1) return 0;
  const isBarcode = name => /^(id|asset[-_ ]?id|barcode)$/i.test(name.trim());
  const index = nextHeaders.findIndex(isBarcode);
  return index !== -1 && !nextHeaders.slice(index + 1).some(isBarcode) ? index : -1;
}

function prepareLabelBatch(records, column, mode, previous) {
  if (!records.length) return {error: 'Add at least one barcode value.'};
  if (records.length > MAX_LABELS) return {error: `Use at most ${MAX_LABELS} labels per sheet batch.`};
  const prepared = new Map(previous && previous.mode === mode
    ? previous.labels.map(label => [label.source, label])
    : []);
  const labels = [];
  for (const row of records) {
    const source = row.cells[column];
    const result = prepared.get(source) ?? prepareLabel(source, mode);
    if (result.pending) return result;
    if (result.error) return {error: `Line ${row.line}: ${result.error}`};
    const label = {source, line: row.line, payload: result.payload, caption: result.caption ?? source};
    labels.push(label);
    prepared.set(source, label);
  }
  return {labels};
}

if (typeof module !== 'undefined') {
  module.exports = {barcodeText, barcodeAccessibleName, barcodeModules, hasNarrowPrintBars, prepareLabel,
    parseLabelLines, parseLabelCsv, csvColumnLabel, chooseBarcodeColumn, prepareLabelBatch};
}
