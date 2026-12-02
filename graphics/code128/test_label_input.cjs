// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
const assert = require('node:assert/strict');
const {before, test} = require('node:test');
const {barcodeText, barcodeAccessibleName, barcodeModules, hasNarrowPrintBars, prepareLabel, parseLabelLines,
  parseLabelCsv, csvColumnLabel, chooseBarcodeColumn, prepareLabelBatch} = require('./label-input.js');
const {loadGS1} = require('./gs1-input.js');

before(async () => assert.equal(await loadGS1(), true));

test('browser GS1 input uses glyph aliases and explicit FNC1 markers', () => {
  assert.equal(barcodeText('10A|211', true), '\uE100\uE231\uE230\uE241\uE101\uE232\uE231\uE231');
  assert.equal(barcodeText(']10A|211', false), ']10A|211');
});

test('accessible barcode names preserve significant spaces', () => {
  assert.equal(barcodeAccessibleName(' ', false), 'Code 128 barcode for 1 space');
  assert.equal(barcodeAccessibleName('  A  B\u00a0  ', false),
    'Code 128 barcode for 2 spaces A 2 spaces B 1 nonbreaking space, 2 spaces');
  assert.equal(barcodeAccessibleName('A B', false), 'Code 128 barcode for A B');
  assert.equal(barcodeAccessibleName('41 00', false), 'Code 128 barcode for 41 00');
  assert.equal(barcodeAccessibleName('(01) 09506000134352', true), 'GS1-128 barcode for (01) 09506000134352');
});

test('text captions name soft hyphens while the payload keeps the original character', () => {
  const payload = '\u00adLOT-A\u00ad01';
  const caption = '⟨SHY⟩LOT-A⟨SHY⟩01';
  assert.deepEqual(prepareLabel(payload, 'code128'), {payload, caption});
  assert.equal(barcodeAccessibleName(caption, false), 'Code 128 barcode for soft hyphen LOT-A soft hyphen 01');
  assert.deepEqual(prepareLabel('LOT-A01', 'code128'), {payload: 'LOT-A01'});
});

test('text captions distinguish nonbreaking and ordinary spaces', () => {
  const payload = 'A\u00a0\u00a0B \u00a0 ';
  const caption = 'A⟨NBSP⟩⟨NBSP⟩B ⟨NBSP⟩␣';
  assert.deepEqual(prepareLabel(payload, 'code128'), {payload, caption});
  assert.equal(barcodeAccessibleName(caption, false),
    'Code 128 barcode for A 2 nonbreaking spaces B 1 space, 1 nonbreaking space, 1 space');
  assert.deepEqual(prepareLabel('A B', 'code128'), {payload: 'A B'});
});

test('text captions mark each leading and trailing space, including all-space values', () => {
  for (const [payload, caption, spoken] of [
    ['  ID ', '␣␣ID␣', '2 spaces ID 1 space'],
    ['   ', '␣␣␣', '3 spaces'],
  ]) {
    assert.deepEqual(prepareLabel(payload, 'code128'), {payload, caption});
    assert.equal(barcodeAccessibleName(caption, false), `Code 128 barcode for ${spoken}`);
  }
  assert.deepEqual(prepareLabel('A  B', 'code128'), {payload: 'A  B'});
});

test('shaped widths must match the Code 128 module grid and the payload length', () => {
  assert.equal(barcodeModules(176, 6, false), 88);
  assert.equal(barcodeModules(263.984375, 4, false), 132);
  assert.equal(barcodeModules(352, 20, true), 176);
  for (const [width, length, isGS1] of [
    [0, 4, false], [263.5, 4, false], [134, 1, false],
    [132, 4, false], [198, 20, true], [352, 4, true],
  ]) {
    assert.equal(barcodeModules(width, length, isGS1), null);
  }
});

test('print density depends on the shaped width and the paper layout', () => {
  assert.equal(hasNarrowPrintBars(759, 185), false); // 128 digits in Set C.
  assert.equal(hasNarrowPrintBars(2871, 185), true); // 128 mixed bytes needing extra symbols.
  assert.equal(hasNarrowPrintBars(759, 86), true);
  assert.equal(hasNarrowPrintBars(176, 61.8, 50), false);
  assert.equal(hasNarrowPrintBars(176, 61.8, 40), true);
});

test('pasted label values keep their original spelling and source line', () => {
  const {records} = parseLabelLines('000123\n\n item A \r\nitem B\r007');
  assert.deepEqual(records, [
    {cells: ['000123'], line: 1}, {cells: [' item A '], line: 3},
    {cells: ['item B'], line: 4}, {cells: ['007'], line: 5},
  ]);
  assert.deepEqual(prepareLabelBatch(records, 0, 'code128').labels.map(label => label.payload),
    ['000123', ' item A ', 'item B', '007']);
});

test('CSV accepts a BOM, quoted delimiters and quotes, and embedded newlines', () => {
  const data = parseLabelCsv('\uFEFFname,id,description\r\n\"Item \"\"large\"\", blue\",000123,\"First\r\nsecond\"\r\nItem 2,\"A,B\",\r\n');
  assert.deepEqual(data.headers, ['name', 'id', 'description']);
  assert.deepEqual(data.records, [
    {cells: ['Item "large", blue', '000123', 'First\r\nsecond'], line: 2},
    {cells: ['Item 2', 'A,B', ''], line: 4},
  ]);
  assert.deepEqual(prepareLabelBatch(data.records, 1, 'code128').labels.map(label => label.payload),
    ['000123', 'A,B']);
  assert.match(prepareLabelBatch(data.records, 2, 'code128').error, /^Line 2:/);
});

test('CSV size limit excludes the leading BOM', () => {
  const prefix = 'id,notes\nEXACT-LIMIT,';
  const notes = '備'.repeat(128 * 1024 - prefix.length);
  const csv = prefix + notes;
  const data = parseLabelCsv('\ufeff' + csv);
  assert.deepEqual(data.headers, ['id', 'notes']);
  assert.equal(data.records[0].cells[1], notes);
  assert.match(parseLabelCsv('\ufeff' + csv + 'X').error, /too large/);
  assert.match(parseLabelCsv('\ufeff\ufeff' + csv).error, /too large/);
});

test('malformed CSV and explicitly empty values stop the batch', () => {
  assert.match(parseLabelCsv('id,note\n123').error, /line 2 has 1 columns/i);
  assert.match(parseLabelCsv('id\n"123"more').error, /unexpected quote/);
  assert.match(parseLabelCsv('id\n"123').error, /never closes/);
  const {records} = parseLabelCsv('id\n000123\n""\n005');
  assert.deepEqual(prepareLabelBatch(records, 0, 'code128'),
    {error: 'Line 3: Use 1–128 supported characters on one line.'});
  assert.match(prepareLabelBatch(records, 8, 'gs1').error, /Select a column/);
});

test('CSV rejects NUL characters from UTF-16 data misread as UTF-8', () => {
  const decoded = new TextDecoder('utf-8', {fatal: true}).decode(Buffer.from('id\n123456', 'utf16le'));
  assert.match(parseLabelCsv(decoded).error, /NUL.+UTF-8/);
  assert.match(parseLabelCsv('barcode\n"00\0FF"').error, /NUL/);
  const {records} = parseLabelCsv('barcode\n00 FF');
  assert.equal(prepareLabelBatch(records, 0, 'hex').labels[0].caption, '00 FF');
});

test('CSV column labels keep otherwise identical headings visibly distinct', () => {
  assert.equal(csvColumnLabel('Serial Number', 0), '1 · Serial Number');
  assert.equal(csvColumnLabel('Serial\nNumber', 0), '1 · Serial\\nNumber');
  assert.equal(csvColumnLabel('Serial\tNumber', 0), '1 · Serial\\tNumber');
  assert.equal(csvColumnLabel(' Serial  Number ', 0), '1 · \\x20Serial\\x20\\x20Number\\x20');
  assert.equal(csvColumnLabel('\ufeffserial', 0), '1 · \\uFEFFserial');
  assert.equal(csvColumnLabel('\\uFEFFserial', 0), '1 · \\\\uFEFFserial');
  assert.equal(csvColumnLabel('', 1), 'Column 2');
});

test('CSV column selection requires an unambiguous heading', () => {
  assert.equal(chooseBarcodeColumn([], -1, ['note', 'barcode']), 1);
  assert.equal(chooseBarcodeColumn([], -1, ['description']), 0);
  assert.equal(chooseBarcodeColumn([], -1, ['note', 'description']), -1);
  assert.equal(chooseBarcodeColumn([], -1, ['id', 'barcode']), -1);
  assert.equal(chooseBarcodeColumn(['id', 'alternate'], 1, ['alternate', 'id']), 0);
  assert.equal(chooseBarcodeColumn(['id', 'alternate'], 1, ['id', 'renamed']), -1);
  assert.equal(chooseBarcodeColumn(['id', 'alternate'], 1, ['alternate', 'id', 'alternate']), -1);
  assert.equal(chooseBarcodeColumn(['id', 'alternate', 'alternate'], 1, ['id', 'alternate']), -1);
  assert.equal(chooseBarcodeColumn(['id', ''], 1, ['', 'id']), -1);
});

test('batch GS1 uses the same assisted and compact input paths as a single label', () => {
  const {records} = parseLabelLines('(01)09506000134352(10)LOT(17)271231\n0109506000134352');
  assert.deepEqual(prepareLabelBatch(records, 0, 'gs1').labels.map(label => label.payload), [
    '010950600013435210LOT|17271231', '0109506000134352',
  ]);
  assert.match(prepareLabel('(01)09506000134353', 'gs1').error, /check digit/);
});

test('batch validation reuses values with current CSV line numbers and the same mode', () => {
  const sources = parseLabelLines('0034\n0001').records;
  const previous = {mode: 'code128', ...prepareLabelBatch(sources, 0, 'code128')};
  const {records} = parseLabelCsv('note,barcode\nFirst,0001\n\nSecond,0034\nThird,0001');
  const text = prepareLabelBatch(records, 1, 'code128', previous);
  assert.deepEqual(text.labels.map(({payload, line}) => [payload, line]), [
    ['0001', 2], ['0034', 4], ['0001', 5],
  ]);
  const hex = prepareLabelBatch(records, 1, 'hex', previous);
  assert.deepEqual(hex.labels.map(({caption}) => caption), ['00 01', '00 34', '00 01']);
  const invalid = parseLabelCsv('note,barcode\nFirst,0001\n\nSecond,NOT HEX').records;
  assert.match(prepareLabelBatch(invalid, 1, 'hex', {mode: 'hex', ...hex}).error, /^Line 4: Enter/);
});

test('large inputs and batches hit explicit limits', () => {
  assert.match(parseLabelCsv('A'.repeat(131073)).error, /too large/);
  assert.match(parseLabelLines('A'.repeat(131073)).error, /too large/);
  const {records} = parseLabelLines('ID\n'.repeat(101));
  assert.match(prepareLabelBatch(records, 0, 'code128').error, /at most 100/);
});

test('hex values preserve the full byte range and normalize the caption', () => {
  assert.deepEqual(prepareLabel(' 4100\t80 ff ', 'hex'),
    {payload: '\uE241\uE200\uE280\uE2FF', caption: '41 00 80 FF'});
  const expected = Array.from({length: 256}, (_, i) => String.fromCharCode(0xE200 + i)).join('');
  for (let start = 0; start < 256; start += 128) {
    const text = Array.from({length: 128}, (_, i) => (start + i).toString(16).padStart(2, '0')).join(' ');
    assert.equal(prepareLabel(text, 'hex').payload, expected.slice(start, start + 128));
  }
  for (const invalid of ['', '0x41', '4 1', '123', 'GG', '41\n42', '41\n', '00'.repeat(129)]) {
    assert.ok(prepareLabel(invalid, 'hex').error, JSON.stringify(invalid));
  }
});

test('hex CSV uses the selected column and identifies invalid values by line', () => {
  const {records} = parseLabelCsv('name,barcode\nFirst,0000\nSecond,"41 FF"');
  assert.deepEqual(prepareLabelBatch(records, 1, 'hex').labels.map(({payload, caption}) => [payload, caption]),
    [['\uE200\uE200', '00 00'], ['\uE241\uE2FF', '41 FF']]);
  assert.match(prepareLabelBatch(records, 0, 'hex').error, /^Line 2: Enter 1–128 hex bytes/);
});

test('text accepts 128 characters and rejects 129 in single and batch input', () => {
  const payload = 'Aé␁0'.repeat(32);
  assert.equal(prepareLabel(payload, 'code128').payload, payload);
  assert.match(prepareLabel(payload + 'A', 'code128').error, /1–128/);
  const {records} = parseLabelCsv(`barcode\n${payload}\n${payload}A`);
  assert.equal(prepareLabelBatch(records.slice(0, 1), 0, 'code128').labels[0].payload, payload);
  assert.match(prepareLabelBatch(records, 0, 'code128').error, /^Line 3: Use 1–128/);
});
