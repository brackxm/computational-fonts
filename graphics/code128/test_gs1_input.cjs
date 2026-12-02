// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
const assert = require('node:assert/strict');
const {before, test} = require('node:test');
const {loadGS1, prepareGS1} = require('./gs1-input.js');

const gtin = '(01)09506000134352';
const sscc = '(00)106141411234567897';

before(async () => assert.equal(await loadGS1(), true));

test('bracketed fields insert FNC1 after non-predefined-length AIs', () => {
  assert.deepEqual(prepareGS1(gtin + '(10)BATCH(17)271231'), {
    payload: '010950600013435210BATCH|17271231',
    caption: '(01) 09506000134352 (10) BATCH (17) 271231',
  });
  assert.equal(prepareGS1(gtin + '(17)271231(10)LOT(A)').payload, '01095060001343521727123110LOT(A)');
  assert.equal(prepareGS1(gtin + '(10)LOT\\(12)').payload, '010950600013435210LOT(12)');
  // A fixed-width AI can still require FNC1 when its length is not predefined.
  assert.equal(prepareGS1(gtin + '(402)00000000000000000(20)12').payload,
    '010950600013435240200000000000000000|2012');
});

test('the official dictionary covers four-digit AIs and order numbers', () => {
  assert.equal(prepareGS1(gtin + '(3103)001234(400)PO123').payload,
    '01095060001343523103001234400PO123');
  assert.equal(prepareGS1(sscc + '(02)09506000134352(37)12').payload,
    '0010614141123456789702095060001343523712');
});

test('part identifiers can use the number sign where their AI permits it', () => {
  const raw = '80100614141PART#42|80111';
  const expected = {payload: raw, caption: '(8010) 0614141PART#42 (8011) 1'};
  assert.deepEqual(prepareGS1('(8010)0614141PART#42(8011)1'), expected);
  assert.deepEqual(prepareGS1(raw), expected);
  assert.match(prepareGS1(gtin + '(10)LOT#42').error, /CSET 82/);
});

test('malformed numeric AI brackets do not become lot data', () => {
  for (const suffix of ['(17', '(1)', '(17000)', '(1A)', '(1\\(2)']) {
    assert.match(prepareGS1(gtin + '(10)LOT' + suffix).error, /Close each AI/, suffix);
  }
  assert.equal(prepareGS1(gtin + '(10)LOT\\(1)').payload, '010950600013435210LOT(1)');
  assert.equal(prepareGS1('010950600013435210LOT(17').payload, '010950600013435210LOT(17');
});

test('bracketed input checks field formats, dates, associations and check digits', () => {
  for (const [value, expected] of [
    [gtin + '(3103)12A456', /3103/],
    [gtin + '(3103)1234', /3103/],
    [gtin + '(17)230229', /17/],
    [gtin + '(17)260001', /17/],
    [gtin + '(10)', /parse AI data/],
    [gtin + '(10)B|ATCH', /bracketed/],
    [gtin + '(10)BATCH(10)BATCH', /only once/],
    [gtin + '(03)09506000134352', /03/],
    [gtin + '(9999)DATA', /9999/],
    ['(01)09506000134353', /check digit/i],
    ['(02)09506000134352(37)1', /required AIs/i],
    ['(21)123', /required AIs/i],
    [gtin + '(10)' + 'A'.repeat(20) + '(21)' + '7'.repeat(20), /within 48/],
  ]) {
    assert.match(prepareGS1(value).error, expected, value);
  }
  assert.equal(prepareGS1(gtin + '(17)240229').payload, '010950600013435217240229');
  assert.equal(prepareGS1(gtin + '(15)260200').payload, '010950600013435215260200');
});

test('compact mode checks AI data and accepts only required separators', () => {
  const prepared = '010950600013435210BATCH|17271231';
  assert.deepEqual(prepareGS1(prepared), prepareGS1(gtin + '(10)BATCH(17)271231'));
  assert.equal(prepareGS1('9900').payload, '9900');
  for (const invalid of ['', '|0100', '01X|', '01X||1020', 'G10100', '01X\n0100', '99' + '1'.repeat(47),
    '0109506000134352|17271231', '0109506000134353', '010950600013435210LOT|102', '21000', '9999\0X']) {
    assert.ok(prepareGS1(invalid).error, invalid);
  }
});

test('the 48-character GS1 limit applies to both input formats', () => {
  const data = '1'.repeat(46);
  const payload = '99' + data;
  assert.equal(prepareGS1(payload).payload, payload);
  assert.equal(prepareGS1('(99)' + data).payload, payload);
  assert.ok(prepareGS1(payload + '1').error);
  assert.match(prepareGS1('(99)' + data + '1').error, /within 48/);
});
