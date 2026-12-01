// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
import { RegisterFont } from '../../shared/playground/runtime.mjs';

const tilePixels = 16;
const pixelRegisters = Array(tilePixels).fill('i32');
const decodeErrors = [
  null,
  'Use at most 16 runs.',
  'Every run needs a length from 1 to F.',
  'Use a palette color from 0 to 7.',
  'The runs end before filling 16 pixels.',
  'The runs expand to more than 16 pixels.',
];

class SpriteInputError extends Error {}

const unavailableTile = 'Tile unavailable.';

// Registers store RGBA with red in the least significant byte.
function packRgb(hex) {
  const rgb = Number.parseInt(hex.slice(1), 16);
  const red = rgb >>> 16;
  const green = rgb >>> 8 & 255;
  const blue = rgb & 255;
  return red | green << 8 | blue << 16;
}

function setTileDescription(canvas, text) {
  const description = document.getElementById(canvas.getAttribute('aria-describedby') ?? '');
  if (description && description.textContent !== text) description.textContent = text;
}

function clearTile(context) {
  const {canvas} = context;
  context.clearRect(0, 0, canvas.width, canvas.height);
  setTileDescription(canvas, unavailableTile);
}

function paint(context, pixels) {
  const {canvas} = context;
  const image = context.createImageData(canvas.width, canvas.height);
  const {data} = image;
  const colors = [];
  for (const [index, rgba] of pixels.entries()) {
    const offset = index * 4;
    const alpha = rgba >>> 24;
    data[offset] = rgba & 255;
    data[offset + 1] = rgba >>> 8 & 255;
    data[offset + 2] = rgba >>> 16 & 255;
    data[offset + 3] = alpha;
    if (alpha === 0) {
      colors.push('transparent');
    } else {
      const channels = data.subarray(offset, offset + (alpha === 255 ? 3 : 4));
      const hex = Array.from(channels, channel => channel.toString(16).padStart(2, '0')).join('');
      colors.push(`#${hex}`);
    }
  }
  context.putImageData(image, 0, 0);
  const rows = [];
  for (let start = 0; start < colors.length; start += canvas.width) {
    rows.push(`Row ${rows.length + 1}, ${colors.slice(start, start + canvas.width).join(', ')}.`);
  }
  setTileDescription(canvas, rows.join(' '));
}

function registersMatch(types, expected) {
  return Array.isArray(types) && types.length === expected.length &&
    expected.every((type, index) => types[index] === type);
}

export async function createPixelArtFilter(hb, bytes, manifest) {
  if (manifest?.function !== 'pixel_art_filter' ||
      !registersMatch(manifest.parameter_types, [...pixelRegisters, 'i32', 'i32']) ||
      !registersMatch(manifest.result_types, pixelRegisters)) {
    throw new Error('The font bundle does not describe the 4 × 4 pixel-art filter.');
  }
  return RegisterFont.create(hb, bytes, manifest);
}

export async function createSpriteDecoder(hb, bytes, manifest) {
  if (manifest?.function !== 'sprite_decode' ||
      !registersMatch(manifest.parameter_types, [...Array(tilePixels).fill('i8'), 'i32']) ||
      !registersMatch(manifest.result_types, ['i32', ...pixelRegisters])) {
    throw new Error('The font bundle does not describe the 4 × 4 sprite decoder.');
  }
  return RegisterFont.create(hb, bytes, manifest);
}

function spriteDecoderArguments(text) {
  const runs = [];
  // Three characters are enough to reject an overlong token. One extra
  // complete run is enough for the font to report an excessive count.
  for (const [token] of text.matchAll(/\S{1,3}/g)) {
    if (!/^[0-9a-f]{2}$/i.test(token)) {
      throw new SpriteInputError('Separate two-digit hex runs with spaces or newlines.');
    }
    runs.push(Number.parseInt(token, 16));
    if (runs.length > tilePixels) break;
  }
  // The host packs tokens. The font decides whether the runs fill a tile.
  const bytes = Array.from({length: tilePixels}, (_, index) => runs[index] ?? 0);
  return [...bytes, runs.length];
}

function decodeSpriteRuns(decoder, args) {
  const {results} = decoder.invoke(args);
  const code = Number(results[0].unsigned);
  if (code !== 0) {
    if (decodeErrors[code]) throw new SpriteInputError(decodeErrors[code]);
    throw new Error('The sprite decoder returned an unknown status.');
  }
  return results.slice(1).map(result => Number(result.unsigned));
}

export function decodeSprite(decoder, text) {
  return decodeSpriteRuns(decoder, spriteDecoderArguments(text));
}

async function loadFontAssets(name, description) {
  const [font, manifest] = await Promise.all([
    fetch(new URL(`../fonts/${name}.ttf`, import.meta.url)),
    fetch(new URL(`../fonts/${name}.json`, import.meta.url)),
  ]);
  if (!font.ok || !manifest.ok) throw new Error(`Could not load the ${description} font bundle.`);
  return Promise.all([font.arrayBuffer(), manifest.json()]);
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
  const source = document.querySelector('#sprite-runs');
  const sourceError = document.querySelector('#sprite-error');
  const reset = document.querySelector('#reset-sprite');
  if (!source || !sourceError || !reset) throw new Error('Reload the page to use the current sprite preview.');

  const [hb, filterAssets, decoderAssets] = await Promise.all([
    import('../../shared/vendor/harfbuzzjs/index.mjs'),
    loadFontAssets('pixel_art_filter', 'pixel-art filter'),
    loadFontAssets('sprite_decoder', 'sprite decoder'),
  ]);
  const [filter, decoder] = await Promise.all([
    createPixelArtFilter(hb, ...filterAssets),
    createSpriteDecoder(hb, ...decoderAssets),
  ]);
  let sprite, decodedSource, decodedArgs, paintedFilter;
  let composingSource = false;
  let needsOriginalPaint = false;
  const lostCanvases = new Set();
  let frame = 0;

  function report(message, failed = false) {
    status.toggleAttribute('data-error', failed);
    if (status.textContent !== message) status.textContent = message;
  }

  function updateSprite() {
    decodedSource = undefined;
    source.removeAttribute('aria-invalid');
    sourceError.textContent = '';
    try {
      const args = spriteDecoderArguments(source.value);
      if (!decodedArgs || args.some((value, index) => value !== decodedArgs[index])) {
        sprite = decodeSpriteRuns(decoder, args);
        decodedArgs = args;
        needsOriginalPaint = true;
      }
    } catch (error) {
      sprite = undefined;
      decodedArgs = undefined;
      clearTile(original);
      if (error instanceof SpriteInputError) {
        decodedSource = source.value;
        source.setAttribute('aria-invalid', 'true');
        sourceError.textContent = error.message;
      }
      throw error;
    }
    decodedSource = source.value;
  }

  function render() {
    thresholdValue.value = threshold.value;
    tintValue.value = tint.value.toUpperCase();
    let stage = 'sprite decoder';
    try {
      if (!composingSource && source.value !== decodedSource) updateSprite();
      if (!sprite) return;
      const originalLost = lostCanvases.has(original) || original.isContextLost?.();
      const filteredLost = lostCanvases.has(filtered) || filtered.isContextLost?.();
      if (needsOriginalPaint && !originalLost) {
        clearTile(original);
        paint(original, sprite);
        needsOriginalPaint = false;
      }
      const filterThreshold = Number(threshold.value);
      const filterTint = packRgb(tint.value);
      const needsFilterPaint = paintedFilter?.sprite !== sprite || paintedFilter.threshold !== filterThreshold ||
        paintedFilter.tint !== filterTint;
      if (originalLost || filteredLost) {
        if (!filteredLost && paintedFilter && needsFilterPaint) {
          paintedFilter = undefined;
          clearTile(filtered);
        }
        report('Waiting for the preview canvases to recover…');
        return;
      }
      if (needsFilterPaint) {
        stage = 'pixel-art filter';
        const {results} = filter.invoke([...sprite, filterThreshold, filterTint]);
        paint(filtered, results.map(result => Number(result.unsigned)));
        paintedFilter = {sprite, threshold: filterThreshold, tint: filterTint};
      }
      report(`${tilePixels} pixels decoded and filtered.`);
    } catch (error) {
      paintedFilter = undefined;
      clearTile(filtered);
      const message = error.name === 'IncompleteShaping'
        ? `HarfBuzz could not finish the ${stage}. Change an input to retry.`
        : error.message;
      report(message, true);
    }
  }

  function scheduleRender() {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(render);
  }

  for (const context of [original, filtered]) {
    context.canvas.addEventListener('contextlost', () => {
      lostCanvases.add(context);
      setTileDescription(context.canvas, unavailableTile);
      scheduleRender();
    });
    context.canvas.addEventListener('contextrestored', () => {
      lostCanvases.delete(context);
      if (context === original) needsOriginalPaint = true;
      else paintedFilter = undefined;
      scheduleRender();
    });
  }

  threshold.addEventListener('input', scheduleRender);
  tint.addEventListener('input', scheduleRender);
  tint.addEventListener('change', scheduleRender);
  source.addEventListener('compositionstart', () => {
    composingSource = true;
  });
  source.addEventListener('compositionend', () => {
    composingSource = false;
    scheduleRender();
  });
  source.addEventListener('input', event => {
    if (!composingSource && !event.isComposing) scheduleRender();
  });
  reset.addEventListener('click', () => {
    if (composingSource) source.blur();
    source.value = source.defaultValue;
    scheduleRender();
  });
  threshold.disabled = false;
  tint.disabled = false;
  source.disabled = false;
  reset.disabled = false;
  render();

  const editorFragment = `#${source.id}`;
  const focused = document.activeElement;
  if (location.hash === editorFragment &&
      (focused === document.body || focused?.getAttribute('href') === editorFragment)) {
    source.focus({preventScroll: true});
  }
}
