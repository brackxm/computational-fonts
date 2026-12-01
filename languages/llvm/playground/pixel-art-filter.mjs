// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
import { RegisterFont } from '../../shared/playground/runtime.mjs';

// Registers store RGBA with red in the least significant byte.
function packRgb(hex) {
  const rgb = Number.parseInt(hex.slice(1), 16);
  const red = rgb >>> 16;
  const green = rgb >>> 8 & 255;
  const blue = rgb & 255;
  return red | green << 8 | blue << 16;
}

const sprite = [
  null,      '#ffdb95', '#f08a62', null,
  '#554780', '#fff2bf', '#ffbb62', '#a14668',
  '#2d6279', '#67c8bb', '#dc6580', '#523e7c',
  null,      '#4a9d9a', '#546895', null,
].map(color => color === null ? 0 : (0xff000000 | packRgb(color)) >>> 0);

function paint(context, pixels) {
  const image = context.createImageData(context.canvas.width, context.canvas.height);
  for (const [index, rgba] of pixels.entries()) {
    const offset = index * 4;
    image.data[offset] = rgba & 255;
    image.data[offset + 1] = rgba >>> 8 & 255;
    image.data[offset + 2] = rgba >>> 16 & 255;
    image.data[offset + 3] = rgba >>> 24;
  }
  context.putImageData(image, 0, 0);
}

export async function createPixelArtFilter(hb, bytes, manifest) {
  const isI32List = (types, count) =>
    Array.isArray(types) && types.length === count && types.every(type => type === 'i32');
  if (manifest?.function !== 'pixel_art_filter' ||
      !isI32List(manifest.parameter_types, sprite.length + 2) ||
      !isI32List(manifest.result_types, sprite.length)) {
    throw new Error('The font bundle does not describe the 4 × 4 pixel-art filter.');
  }
  return RegisterFont.create(hb, bytes, manifest);
}

export async function startPixelArtFilter() {
  const original = document.querySelector('#original').getContext('2d');
  const filtered = document.querySelector('#filtered').getContext('2d');
  if (!original || !filtered) throw new Error('Canvas rendering is unavailable.');

  const threshold = document.querySelector('#threshold');
  const thresholdValue = document.querySelector('#threshold-value');
  const tint = document.querySelector('#tint');
  const tintValue = document.querySelector('#tint-value');
  const status = document.querySelector('#status');

  paint(original, sprite);

  const [hb, bytes, manifest] = await Promise.all([
    import('../../shared/vendor/harfbuzzjs/index.mjs'),
    fetch(new URL('../fonts/pixel_art_filter.ttf', import.meta.url)).then(response => {
      if (!response.ok) throw new Error('Could not load the font.');
      return response.arrayBuffer();
    }),
    fetch(new URL('../fonts/pixel_art_filter.json', import.meta.url)).then(response => {
      if (!response.ok) throw new Error('Could not load the font manifest.');
      return response.json();
    }),
  ]);
  const font = await createPixelArtFilter(hb, bytes, manifest);
  const readyMessage = `${sprite.length} pixels filtered in one shaping call.`;
  let frame = 0;

  function render() {
    thresholdValue.value = threshold.value;
    tintValue.value = tint.value.toUpperCase();
    try {
      const {results} = font.invoke([...sprite, Number(threshold.value), packRgb(tint.value)]);
      paint(filtered, results.map(result => Number(result.unsigned)));
      if (status.textContent !== readyMessage) {
        status.removeAttribute('data-error');
        status.textContent = readyMessage;
      }
    } catch (error) {
      filtered.clearRect(0, 0, filtered.canvas.width, filtered.canvas.height);
      status.dataset.error = '';
      status.textContent = error.message;
    }
  }

  function scheduleRender() {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(render);
  }

  threshold.addEventListener('input', scheduleRender);
  tint.addEventListener('input', scheduleRender);
  tint.addEventListener('change', scheduleRender);
  threshold.disabled = false;
  tint.disabled = false;
  render();
}
