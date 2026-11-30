// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

// This harness only serializes inputs and decodes shaped registers. It never
// interprets language instructions or evaluates source programs in the browser.
export class FontExecutionError extends Error {
  constructor(kind, message) {
    super(message);
    this.name = kind;
  }
}

export function parseInteger(text) {
  const value = String(text).trim();
  const match = /^([+-]?)(0x[\da-f]+|0b[01]+|\d+)$/i.exec(value);
  if (!match || value.length > 1024) {
    throw new Error('Enter a whole number in decimal, hexadecimal (0x), or binary (0b).');
  }
  return (match[1] === '-' ? -1n : 1n) * BigInt(match[2]);
}

export function registerLayout(manifest) {
  const invalid = () => { throw new Error('Invalid or unsupported font ABI manifest.'); };
  if (!manifest || !['wasm-gsub-registers-v1', 'wasm-gsub-registers-v2'].includes(manifest.abi) ||
      !Array.isArray(manifest.parameter_types) || !Array.isArray(manifest.result_types) ||
      !Array.isArray(manifest.results) || !Array.isArray(manifest.tape) ||
      !manifest.flags || typeof manifest.flags !== 'object' || Array.isArray(manifest.flags) ||
      !/^[a-f\d]{64}$/.test(manifest.font_sha256)) invalid();
  const types = [...manifest.parameter_types, ...manifest.result_types];
  // The shared register ABI also serves Verilog's arbitrary 1–64-bit ports.
  if (types.some(type => typeof type !== 'string' || !/^i([1-9]|[1-5][0-9]|6[0-4])$/.test(type)) ||
      manifest.results.length !== manifest.result_types.length ||
      manifest.tape.length > 32766) invalid();
  const marked = manifest.abi === 'wasm-gsub-registers-v2';
  let glyph = 2, previous = -1;
  const wires = new Map();
  const layout = manifest.tape.map(entry => {
    if (!Number.isSafeInteger(entry.wire) || entry.wire <= previous ||
        !['argument', 'constant', 'gate'].includes(entry.kind)) invalid();
    previous = entry.wire;
    if (entry.kind === 'argument' && (!Number.isInteger(entry.argument) || entry.argument < 0 ||
        entry.argument >= manifest.parameter_types.length || !Number.isInteger(entry.bit) ||
        entry.bit < 0 || entry.bit >= Number(manifest.parameter_types[entry.argument].slice(1)))) invalid();
    if (entry.kind === 'constant' && ![0, 1].includes(entry.constant)) invalid();
    const cell = {entry, zero: glyph++, one: glyph++};
    if (entry.kind === 'gate' && !marked) cell.uninitialized = glyph++;
    wires.set(entry.wire, cell);
    return cell;
  });
  if (marked) glyph++;
  if (glyph >= 65535) invalid();
  manifest.results.forEach((bits, i) => {
    if (!Array.isArray(bits) || bits.length !== Number(manifest.result_types[i].slice(1)) ||
        bits.some(wire => !wires.has(wire))) invalid();
  });
  if (Object.entries(manifest.flags).some(([name, wire]) =>
      !/^(trap|limit)\.[a-z_]+$/.test(name) || !wires.has(wire))) invalid();
  return layout;
}

const floatCarriers = new Map([['half', 'i16'], ['float', 'i32'], ['double', 'i64']]);

function floatAnnotations(entries, carriers, indexKey) {
  const types = new Map();
  if (entries === undefined) return types;
  const invalid = () => { throw new Error('Invalid floating-point entry ABI annotation.'); };
  if (!Array.isArray(entries) || entries.length > carriers.length) invalid();
  for (const annotation of entries) {
    if (!annotation || typeof annotation !== 'object' || Array.isArray(annotation)) invalid();
    const index = annotation[indexKey];
    if (!Number.isInteger(index) || index < 0 || index >= carriers.length || types.has(index) ||
        floatCarriers.get(annotation.type) !== carriers[index]) invalid();
    if (indexKey === 'argument' ? typeof annotation.name !== 'string' :
        !Array.isArray(annotation.path) || Array.from(annotation.path).some(element =>
          !Number.isSafeInteger(element) || element < 0)) invalid();
    types.set(index, annotation.type);
  }
  return types;
}

function encodeHalf(value, view) {
  if (typeof view.setFloat16 === 'function') {
    view.setFloat16(0, value);
    return view.getUint16(0);
  }
  const sign = value < 0 || Object.is(value, -0) ? 0x8000 : 0;
  const magnitude = Math.abs(value);
  if (Number.isNaN(magnitude)) return 0x7e00;
  if (magnitude >= 65520) return sign | 0x7c00;
  // Scaling by the binary16 unit is exact in binary64. Use the encoded
  // binary64 exponent so values adjacent to a power of two use the right unit.
  view.setFloat64(0, magnitude);
  const exponent = (view.getUint16(0) >>> 4) - 1023;
  const units = magnitude * 2 ** (10 - Math.max(exponent, -14));
  const whole = Math.floor(units);
  const fraction = units - whole;
  const rounded = whole + Number(fraction > 0.5 || (fraction === 0.5 && (whole & 1) !== 0));
  return sign | ((Math.max(exponent + 14, 0) << 10) + rounded);
}

function decodeHalf(bits, view) {
  if (typeof view.getFloat16 === 'function') {
    view.setUint16(0, bits);
    return view.getFloat16(0);
  }
  const sign = (bits & 0x8000) === 0 ? 1 : -1;
  const exponent = (bits >>> 10) & 0x1f;
  const fraction = bits & 0x3ff;
  if (exponent === 31) return fraction === 0 ? sign * Infinity : NaN;
  return sign * (exponent === 0 ? fraction * 2 ** -24 : (1024 + fraction) * 2 ** (exponent - 25));
}

export class RegisterFont {
  static async create(hb, bytes, manifest) {
    const layout = registerLayout(manifest);
    if (!globalThis.crypto?.subtle) throw new Error('Open the playground on localhost or HTTPS to verify fonts.');
    const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
    const hash = [...digest].map(value => value.toString(16).padStart(2, '0')).join('');
    if (hash !== manifest.font_sha256) throw new Error('The font does not match its ABI manifest. Load the matching TTF and JSON files.');
    return new RegisterFont(hb, bytes, manifest, layout);
  }

  constructor(hb, bytes, manifest, layout) {
    this.hb = hb;
    this.manifest = manifest;
    this.layout = layout;
    this.blob = new hb.Blob(bytes);
    this.face = new hb.Face(this.blob);
    this.font = new hb.Font(this.face);
    this.buffer = new hb.Buffer();
    this.completionGlyph = manifest.abi === 'wasm-gsub-registers-v2' ? 2 + 2 * layout.length : null;
    this.shapedLength = layout.length + (this.completionGlyph === null ? 0 :
      layout.filter(({entry}) => entry.kind === 'gate').length);
    // emit_font assigns supplementary PUA characters and glyph IDs
    // in tape order. Check both the cmap and glyph names before trusting it.
    for (const {entry, zero, one, uninitialized} of layout) {
      for (const [value, gid] of [[0, zero], [1, one], ['u', uninitialized]]) {
        if (gid === undefined) continue;
        if (this.font.nominalGlyph(0xf0000 + gid - 2) !== gid ||
            this.font.glyphName(gid) !== `w${entry.wire}_${value}`) {
          throw new Error('The font register layout does not match its ABI manifest. Rebuild the font.');
        }
      }
    }
    if (this.completionGlyph !== null &&
        (this.font.nominalGlyph(0xf0000 + this.completionGlyph - 2) !== this.completionGlyph ||
         this.font.glyphName(this.completionGlyph) !== 'gate.done')) {
      throw new Error('The font completion marker does not match its ABI manifest. Rebuild the font.');
    }
  }

  invoke(inputs, enabled = true) {
    const {hb, manifest, layout, buffer} = this;
    if (inputs.length !== manifest.parameter_types.length) throw new Error('Wrong argument count.');
    const args = inputs.map(parseInteger);
    const codepoints = layout.map(({entry, zero, one, uninitialized}) => {
      const bit = entry.kind === 'argument' ? Number((args[entry.argument] >> BigInt(entry.bit)) & 1n) : entry.constant;
      const gid = entry.kind === 'gate' ? (uninitialized ?? zero) : bit ? one : zero;
      return 0xf0000 + gid - 2;
    });
    buffer.reset();
    buffer.addCodePoints(codepoints);
    buffer.setDirection(hb.Direction.LTR);
    buffer.guessSegmentProperties();
    const start = performance.now();
    hb.shape(this.font, buffer, [new hb.Feature('calt', Number(enabled))]);
    const milliseconds = performance.now() - start;
    const glyphs = buffer.getGlyphInfos();
    if (glyphs.length !== this.shapedLength) {
      throw new FontExecutionError('IncompleteShaping', 'Shaping changed the register tape length.');
    }
    const bits = new Map();
    let position = 0;
    layout.forEach(({entry, zero, one}) => {
      const gid = glyphs[position++].codepoint;
      if (gid !== zero && gid !== one) {
        throw new FontExecutionError('IncompleteShaping', `Register ${entry.wire} is uninitialized. Enable font computation and use a compatible font.`);
      }
      if (this.completionGlyph !== null && entry.kind === 'gate' &&
          glyphs[position++].codepoint !== this.completionGlyph) {
        throw new FontExecutionError('IncompleteShaping', `Register ${entry.wire} is missing its completion marker.`);
      }
      const bit = Number(gid === one);
      if (entry.kind === 'constant' && bit !== entry.constant) throw new FontExecutionError('IncompleteShaping', 'A constant register was changed.');
      bits.set(entry.wire, bit);
    });
    for (const [name, wire] of Object.entries(manifest.flags)) {
      if (bits.get(wire)) {
        const [kind, detail] = name.split('.');
        throw new FontExecutionError(kind === 'trap' ? 'WasmTrap' : 'ExecutionBoundExceeded', detail);
      }
    }
    const results = manifest.results.map((wires, i) => {
      const binary = wires.map(wire => bits.get(wire)).reverse().join('');
      const unsigned = BigInt('0b' + binary);
      const width = Number(manifest.result_types[i].slice(1));
      return {type: manifest.result_types[i], unsigned: unsigned.toString(),
        signed: BigInt.asIntN(width, unsigned).toString(),
        hex: '0x' + unsigned.toString(16).padStart(Math.ceil(width / 4), '0'), binary};
    });
    return {results, milliseconds, registers: layout.length};
  }

  invokeTyped(inputs, enabled = true) {
    const manifest = this.manifest;
    if (!Array.isArray(inputs) || inputs.length !== manifest.parameter_types.length) {
      throw new Error('Wrong argument count.');
    }
    const abi = manifest.entry_abi;
    if (abi !== undefined && (!abi || typeof abi !== 'object' || Array.isArray(abi))) {
      throw new Error('Invalid floating-point entry ABI annotation.');
    }
    const parameters = floatAnnotations(abi?.float_parameters, manifest.parameter_types, 'argument');
    const results = floatAnnotations(abi?.float_results, manifest.result_types, 'result');
    const view = new DataView(new ArrayBuffer(8));
    const args = Array.from(inputs, (input, index) => {
      const type = parameters.get(index);
      if (type === undefined) {
        if (typeof input !== 'bigint' && typeof input !== 'string' && !Number.isSafeInteger(input)) {
          throw new TypeError('Integer registers require a BigInt, integer string, or safe integer Number.');
        }
        return input;
      }
      if (typeof input !== 'number') throw new TypeError('Floating-point registers require a Number.');
      if (type === 'half') return encodeHalf(input, view);
      if (type === 'float') {
        view.setFloat32(0, input);
        return view.getUint32(0);
      }
      view.setFloat64(0, input);
      return view.getBigUint64(0);
    });
    const execution = this.invoke(args, enabled);
    execution.results = execution.results.map((result, index) => {
      const type = results.get(index);
      if (type === undefined) return result;
      let value;
      if (type === 'half') {
        value = decodeHalf(Number(result.unsigned), view);
      } else if (type === 'float') {
        view.setUint32(0, Number(result.unsigned));
        value = view.getFloat32(0);
      } else {
        view.setBigUint64(0, BigInt(result.unsigned));
        value = view.getFloat64(0);
      }
      return {...result, type, value};
    });
    return execution;
  }
}
