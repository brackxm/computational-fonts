// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
import {RegisterFont, registerLayout} from '../../shared/playground/runtime.mjs';

const backends = {
  llvm: {label: 'LLVM', path: '../fonts/tinygo_sparkline'},
  wasm: {label: 'Wasm', path: '../../wasm/playground/assets/tinygo-sparkline'},
};

class ReadingError extends Error {}

export function packReadings(text) {
  if (text.length > 256) throw new ReadingError('Use at most 256 characters.');
  const readings = text.replaceAll('−', '-').match(/\S+/g) ?? [];
  if (readings.length !== 8) throw new ReadingError('Enter exactly eight temperature readings.');
  const words = [0n, 0n];
  for (const [index, reading] of readings.entries()) {
    if (!/^[+-]?(?:[0-9]+(?:\.[0-9]?)?|\.[0-9])$/.test(reading)) {
      throw new ReadingError('Use degrees Celsius with up to one decimal place.');
    }
    const tenths = Math.round(Number(reading) * 10);
    if (tenths < -32768 || tenths > 32767) {
      throw new ReadingError('Use readings from −3276.8 to 3276.7 °C.');
    }
    words[index >> 2] |= BigInt.asUintN(16, BigInt(tenths)) << BigInt((index & 3) * 16);
  }
  return words;
}

function requireSparklineManifest(manifest, backend) {
  const entry = backend === 'llvm' ? manifest?.function : manifest?.export;
  if (entry !== 'run' || !Array.isArray(manifest.parameter_types) ||
      manifest.parameter_types.join(',') !== 'i64,i64' || !Array.isArray(manifest.result_types) ||
      manifest.result_types.join(',') !== 'i64') {
    throw new Error('The font bundle does not describe the sparkline.');
  }
  return manifest;
}

export async function createSparklineFont(hb, bytes, manifest, backend) {
  return RegisterFont.create(hb, bytes, requireSparklineManifest(manifest, backend));
}

async function fetchAsset(path, read, options) {
  const url = new URL(path, import.meta.url);
  const response = await fetch(url, options);
  if (!response.ok) throw new Error(`Could not load ${url.pathname.split('/').pop()}.`);
  return read(response);
}

function paintMask(context, mask) {
  context.clearRect(0, 0, 8, 8);
  context.fillStyle = '#9ee5bb';
  const temperatures = [];
  let previousRow;
  for (let x = 0; x < 8; x++) {
    const column = Number(mask >> BigInt(x * 8) & 255n);
    let top, bottom;
    for (let y = 0; y < 8; y++) {
      if (column & (1 << y)) {
        context.fillRect(x, y, 1, 1);
        top ??= y;
        bottom = y;
      }
    }
    if (top === undefined) throw new Error('The sparkline font returned an empty column.');
    // Each span joins the previous sample to the current one.
    const row = top === previousRow ? bottom : top;
    temperatures.push(50 - row * 10);
    previousRow = row;
  }
  return temperatures;
}

export async function startSparkline() {
  const form = document.querySelector('#sparkline');
  const source = form.querySelector('#samples');
  const selector = form.querySelector('#backend');
  const controls = form.querySelector('fieldset');
  const retry = form.querySelector('#retry-backend');
  const status = document.querySelector('#status');
  const statusMessage = document.querySelector('#status-message');
  const result = document.querySelector('#mask');
  const description = document.querySelector('#plot-description');
  const context = document.querySelector('#plot').getContext('2d');
  if (!context) throw new Error('Canvas rendering is unavailable.');

  let font, controller;
  let submittedSource = source.defaultValue;
  let contextLost = false;

  function report(message, failed = false) {
    status.toggleAttribute('data-error', failed);
    if (statusMessage.textContent !== message) statusMessage.textContent = message;
  }

  function clearPlot() {
    context.clearRect(0, 0, 8, 8);
    result.value = '';
    if (description.textContent) description.textContent = '';
  }

  function draw() {
    submittedSource = source.value;
    source.removeAttribute('aria-invalid');
    try {
      const words = packReadings(submittedSource);
      if (contextLost || context.isContextLost?.()) {
        clearPlot();
        report('Waiting for the canvas to recover…');
        return;
      }
      const {results} = font.invoke(words);
      const mask = BigInt(results[0].unsigned);
      const temperatures = paintMask(context, mask);
      const summary = `Plotted temperatures in degrees Celsius are ${temperatures.join(', ')}.`;
      if (description.textContent !== summary) description.textContent = summary;
      result.value = `Pixel mask ${results[0].hex}`;
      report(`Drawn with the ${backends[selector.value].label} font.`);
    } catch (error) {
      clearPlot();
      if (error instanceof ReadingError) source.setAttribute('aria-invalid', 'true');
      report(error.name === 'IncompleteShaping' ? 'HarfBuzz could not finish drawing the sparkline.' : error.message, true);
    }
  }

  function drawSubmittedSource() {
    if (source.value === submittedSource) draw();
    else report('Ready to draw.');
  }

  async function loadBackend(reload = false) {
    controller?.abort();
    controller = new AbortController();
    const {signal} = controller;
    const fetchOptions = reload ? {signal, cache: 'reload'} : {signal};
    const backend = selector.value;
    const {label, path} = backends[backend];
    font = undefined;
    controls.disabled = true;
    retry.hidden = true;
    source.removeAttribute('aria-invalid');
    clearPlot();
    report(`Loading the ${label} font…`);
    try {
      const [hb, bytes, manifest] = await Promise.all([
        import('../../shared/vendor/harfbuzzjs/index.mjs'),
        fetchAsset(`${path}.ttf`, response => response.arrayBuffer(), fetchOptions),
        fetchAsset(`${path}.json`, response => response.json(), fetchOptions).then(manifest => {
          requireSparklineManifest(manifest, backend);
          registerLayout(manifest);
          return manifest;
        }),
      ]);
      if (signal.aborted) return;
      const loaded = await RegisterFont.create(hb, bytes, manifest);
      if (signal.aborted) return;
      font = loaded;
      controls.disabled = false;
      drawSubmittedSource();
    } catch (error) {
      if (signal.aborted) return;
      controller.abort();
      report(error.message, true);
      retry.hidden = false;
    }
  }

  context.canvas.addEventListener('contextlost', () => {
    contextLost = true;
    if (result.value) {
      clearPlot();
      report('Waiting for the canvas to recover…');
    }
  });
  context.canvas.addEventListener('contextrestored', () => {
    contextLost = false;
    if (font) drawSubmittedSource();
  });

  form.addEventListener('submit', event => {
    event.preventDefault();
    if (font) draw();
  });
  source.addEventListener('input', () => {
    source.removeAttribute('aria-invalid');
    clearPlot();
    if (font) report('Ready to draw.');
  });
  for (const sample of form.querySelectorAll('button[data-samples]')) {
    sample.addEventListener('click', () => {
      source.value = sample.dataset.samples;
      draw();
    });
  }
  selector.addEventListener('change', () => loadBackend());
  retry.addEventListener('click', () => {
    selector.focus();
    loadBackend(true);
  });
  selector.disabled = false;
  await loadBackend();
}
