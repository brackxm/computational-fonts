// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
import {RegisterFont, registerLayout} from '../../shared/playground/runtime.mjs';

const frameBytes = 12;
const statusMessages = [
  null,
  'The first byte must be A5.',
  null, // Checksum mismatches include the expected byte.
  'This decoder supports protocol version 1.',
  'The frame uses reserved flag bits.',
  'Relative humidity must be between 0 and 100%.',
];

class FrameInputError extends Error {}

export function packTelemetryFrame(source) {
  if (source.length > 256) throw new FrameInputError('Use at most 256 characters.');
  const groups = source.match(/\S+/g) ?? [];
  if (groups.some(group => !/^(?:[0-9a-f]{2})+$/i.test(group))) {
    throw new FrameInputError('Use two hex digits per byte. Add whitespace only between bytes.');
  }
  const hex = groups.join('');
  if (hex.length !== frameBytes * 2) throw new FrameInputError('Enter exactly 12 bytes.');
  const bytes = Uint8Array.from(hex.match(/../g), byte => Number.parseInt(byte, 16));
  const view = new DataView(bytes.buffer);
  return [view.getUint32(0, true), view.getUint32(4, true), view.getUint32(8, true)];
}

function requireTelemetryManifest(manifest) {
  function isWordList(types, count) {
    return Array.isArray(types) && types.length === count &&
      Array.from(types).every(type => type === 'i32');
  }
  if (manifest?.function !== 'telemetry_decode' ||
      !isWordList(manifest.parameter_types, 3) || !isWordList(manifest.result_types, 8)) {
    throw new Error('The font bundle does not describe the telemetry decoder.');
  }
  return manifest;
}

export async function createTelemetryDecoder(hb, bytes, manifest) {
  return RegisterFont.create(hb, bytes, requireTelemetryManifest(manifest));
}

export function decodeTelemetry(decoder, source) {
  const words = packTelemetryFrame(source);
  const {results} = decoder.invoke(words);
  const [decodeStatus, checksum, flags, sensor, sequence, temperature, humidity, voltage] = results;
  const status = Number(decodeStatus.unsigned);
  if (status === 2) {
    const received = hexByte(words[2] >>> 24);
    const expected = hexByte(Number(checksum.unsigned));
    throw new FrameInputError(`Checksum mismatch. Last byte ${received}. Computed checksum ${expected}.`);
  }
  if (status !== 0) {
    if (statusMessages[status]) throw new FrameInputError(statusMessages[status]);
    throw new Error('The decoder returned an unknown status.');
  }
  return {
    flags: Number(flags.unsigned),
    sensor: Number(sensor.unsigned),
    sequence: Number(sequence.unsigned),
    temperature: Number(temperature.signed),
    humidity: Number(humidity.unsigned),
    voltage: Number(voltage.unsigned),
  };
}

function hexByte(value) {
  return value.toString(16).padStart(2, '0').toUpperCase();
}

async function loadAsset(extension, label, read, signal) {
  try {
    const url = new URL(`../fonts/binary_telemetry.${extension}`, import.meta.url);
    const response = await fetch(url, {signal});
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return await read(response);
  } catch (cause) {
    throw new Error(`Could not load the telemetry ${label}.`, {cause});
  }
}

async function loadDecoder() {
  const controller = new AbortController();
  const {signal} = controller;
  try {
    const [hb, bytes, manifest] = await Promise.all([
      import('../../shared/vendor/harfbuzzjs/index.mjs'),
      loadAsset('ttf', 'font', response => response.arrayBuffer(), signal),
      loadAsset('json', 'manifest', response => response.json(), signal).then(manifest => {
        requireTelemetryManifest(manifest);
        // Check the layout independently so an invalid manifest can stop a pending font download.
        registerLayout(manifest);
        return manifest;
      }),
    ]);
    return RegisterFont.create(hb, bytes, manifest);
  } finally {
    controller.abort();
  }
}

export async function startTelemetryDecoder() {
  const form = document.querySelector('#telemetry');
  const fieldset = form.querySelector('fieldset');
  const source = form.querySelector('#frame');
  const status = document.querySelector('#decode-status');
  const readings = document.querySelector('#readings');
  const fields = Object.fromEntries([...readings.querySelectorAll('[data-reading]')].map(
    field => [field.dataset.reading, field],
  ));
  const decoder = await loadDecoder();

  function report(message, failed = false) {
    status.toggleAttribute('data-error', failed);
    if (status.textContent !== message) status.textContent = message;
  }

  function decode() {
    source.removeAttribute('aria-invalid');
    try {
      const {sensor, sequence, temperature, humidity, voltage, flags} = decodeTelemetry(decoder, source.value);
      const sensorId = `0x${hexByte(sensor)}`;
      fields.sensor.textContent = sensorId;
      fields.sequence.textContent = String(sequence);
      fields.temperature.textContent = `${(temperature / 10).toFixed(1)} °C`;
      fields.humidity.textContent = `${(humidity / 10).toFixed(1)}%`;
      fields.voltage.textContent = `${(voltage / 1000).toFixed(3)} V`;
      const activeFlags = [];
      if (flags & 1) activeFlags.push('Low battery');
      if (flags & 2) activeFlags.push('Sensor fault');
      fields.flags.textContent = activeFlags.join(', ') || 'None';
      readings.hidden = false;
      report(`Checksum valid for sensor ${sensorId}, sequence ${sequence}.`);
    } catch (error) {
      readings.hidden = true;
      if (error instanceof FrameInputError) source.setAttribute('aria-invalid', 'true');
      report(error.name === 'IncompleteShaping' ? 'HarfBuzz could not finish decoding this frame.' : error.message, true);
    }
  }

  form.addEventListener('submit', event => {
    event.preventDefault();
    decode();
  });
  function markEdited() {
    source.removeAttribute('aria-invalid');
    readings.hidden = true;
    report('Ready to decode.');
  }

  source.addEventListener('input', markEdited);
  for (const example of form.querySelectorAll('button[data-frame]')) {
    example.addEventListener('click', () => {
      source.value = example.dataset.frame;
      decode();
    });
  }
  fieldset.disabled = false;
  if (source.value === source.defaultValue) decode();
  else markEdited();
}
