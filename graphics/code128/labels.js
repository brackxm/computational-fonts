// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
const format = document.querySelector('#format');
const mode = document.querySelector('#mode');
const fileInput = document.querySelector('#file');
const fileStatus = document.querySelector('#file-status');
const column = document.querySelector('#column');
const columnField = document.querySelector('#column-field');
const columns = document.querySelector('#columns');
const columnsField = document.querySelector('#columns-field');
const stock = document.querySelector('#stock');
const slot = document.querySelector('#slot');
const slotField = document.querySelector('#slot-field');
const guides = document.querySelector('#guides');
const guidesField = document.querySelector('#guides-field');
const stockHint = document.querySelector('#stock-hint');
const captions = document.querySelector('#captions');
const captionsField = document.querySelector('#captions-field');
const source = document.querySelector('#source');
const hint = document.querySelector('#hint');
const printButton = document.querySelector('#print');
const status = document.querySelector('#status');
const sheet = document.querySelector('#sheet');
// Allow up to three UTF-8 bytes per decoded UTF-16 code unit and an optional BOM.
const MAX_CSV_FILE_BYTES = MAX_LABEL_SOURCE * 3 + 3;
// The font uses 20 units per module, 1280 for bar height, and 2048 per em.
const LOGISTICS_MODULE_MM = .5;
const LOGISTICS_WIDTH_MM = 91;
const LOGISTICS_FONT_MM = LOGISTICS_MODULE_MM * 2048 / 20;
const LOGISTICS_BAR_HEIGHT_MM = LOGISTICS_FONT_MM * 1280 / 2048;
let headers = [];
let deferredColumn;
let ready = false;
let importing = false;
let importRevision = 0;
let previewNeedsRefresh = false;
let parsedInput;
let validatedBatch;
let renderedLabels = [];
let renderedLayout = null;

function hideLabels(message) {
  status.textContent = message;
  printButton.disabled = true;
  // Keep the last validated preview available when the user corrects the input.
  sheet.hidden = true;
}

function discardLabels(message) {
  hideLabels(message);
  sheet.replaceChildren();
  renderedLabels = [];
  renderedLayout = null;
}

function updateColumns(next, {isNewFile = false, hasRows = true} = {}) {
  columnField.hidden = !next.length || !hasRows;
  const sameHeaders = next === headers || (next.length === headers.length && next.every((name, i) => name === headers[i]));
  if (!isNewFile && sameHeaders && deferredColumn === undefined) return;
  const selectedIndex = deferredColumn ?? (column.value === '' ? -1 : Number(column.value));
  const nextIndex = !isNewFile && sameHeaders ? selectedIndex : chooseBarcodeColumn(headers, selectedIndex, next);
  if (!hasRows) {
    headers = next;
    deferredColumn = nextIndex;
    return;
  }

  const options = document.createDocumentFragment();
  options.append(new Option('Choose a column', ''));
  for (const [index, name] of next.entries()) {
    options.append(new Option(csvColumnLabel(name, index), String(index)));
  }
  column.replaceChildren(options);
  headers = next;
  deferredColumn = undefined;
  column.value = nextIndex === -1 ? '' : String(nextIndex);
}

function parseSource(text, isCsv) {
  if (parsedInput?.text === text && parsedInput.isCsv === isCsv) return parsedInput.data;
  const data = isCsv ? parseLabelCsv(text) : parseLabelLines(text);
  // Accepted CSV may have a leading BOM in addition to the data limit.
  parsedInput = !data.error || text.length <= MAX_LABEL_SOURCE ? {text, isCsv, data} : undefined;
  return data;
}

function setPreviewScale() {
  const density = Math.max(1, window.devicePixelRatio || 1);
  sheet.style.setProperty('--min-preview-size', `${BARCODE_MEASURE_SIZE / density}px`);
  updatePreviewTabStops();
}

function updatePreviewTabStops() {
  if (sheet.hidden) return;
  const plain = sheet.dataset.stock === 'plain';
  if (plain) sheet.removeAttribute('tabindex');
  for (const preview of plain ? sheet.querySelectorAll('.label') : [sheet]) {
    updateScrollTabStop(preview);
  }
}

function updatePreviewOptions() {
  const layout = sheet.dataset.stock;
  sheet.classList.toggle('guides', layout !== 'plain' && guides.checked);
  sheet.classList.toggle('hide-captions', layout !== 'logistics46' && !captions.checked);
  updatePreviewTabStops();
}

function makeLabel(item, isGS1) {
  const label = document.createElement('div');
  label.className = 'label';
  label.setAttribute('role', 'group');
  label.setAttribute('aria-label', 'Barcode label');
  const barcode = document.createElement('div');
  barcode.className = 'barcode';
  barcode.dir = 'ltr';
  barcode.setAttribute('role', 'img');
  barcode.setAttribute('aria-label', barcodeAccessibleName(item.caption, isGS1));
  const bars = document.createElement('span');
  bars.setAttribute('aria-hidden', 'true');
  bars.textContent = barcodeText(item.payload, isGS1);
  barcode.append(bars);
  const caption = document.createElement('div');
  caption.className = 'caption';
  caption.dir = 'ltr';
  caption.setAttribute('aria-hidden', 'true');
  caption.textContent = item.caption;
  label.append(barcode, caption);
  return {element: label, barcode, payload: item.payload, caption: item.caption, moduleCount: null};
}

function matchingLabels(items, previous) {
  const matches = items.map((item, index) => {
    const prior = previous[index];
    return prior?.payload === item.payload && prior.caption === item.caption ? prior : undefined;
  });
  // Keep the existing slot for duplicates before matching labels that moved.
  const available = new Map();
  const key = ({payload, caption}) => JSON.stringify([payload, caption]);
  for (const [index, label] of previous.entries()) {
    if (matches[index]) continue;
    const value = key(label);
    if (!available.has(value)) available.set(value, []);
    available.get(value).push(label);
  }
  if (!available.size) return matches;
  return matches.map((label, index) => label ?? available.get(key(items[index]))?.shift());
}

function cellsToKeep(grid, cells) {
  const positions = new Map(Array.from(grid.children, (element, index) => [element, index]));
  const retained = cells.filter(element => positions.has(element));
  const lengths = [];
  const predecessors = [];
  let longest = -1;
  // Keep the longest sequence that is already in order. A grid has at most 100 cells.
  for (const [index, element] of retained.entries()) {
    const position = positions.get(element);
    lengths[index] = 1;
    predecessors[index] = -1;
    for (let earlier = 0; earlier < index; earlier++) {
      if (lengths[earlier] >= lengths[index] && positions.get(retained[earlier]) < position) {
        lengths[index] = lengths[earlier] + 1;
        predecessors[index] = earlier;
      }
    }
    if (longest === -1 || lengths[index] > lengths[longest]) longest = index;
  }
  const keep = new Set();
  for (let index = longest; index !== -1; index = predecessors[index]) keep.add(retained[index]);
  return keep;
}

function placeGridCells(grid, cells, atomicMove) {
  const keep = cellsToKeep(grid, cells);
  let next = null;
  for (let index = cells.length - 1; index >= 0; index--) {
    const element = cells[index];
    if (!keep.has(element)) {
      if (atomicMove && element.isConnected) grid.moveBefore(element, next);
      else grid.insertBefore(element, next);
    }
    next = element;
  }
}

function placePlainLabels(atomicMove) {
  const cells = renderedLabels.map(({element}) => element);
  const existing = sheet.firstElementChild;
  if (existing) {
    placeGridCells(existing, cells, atomicMove);
    return;
  }
  const grid = document.createElement('div');
  grid.className = 'plain-grid';
  grid.append(...cells);
  sheet.append(grid);
}

function placeStockLabels(slots, start, atomicMove) {
  const offset = start - 1;
  const occupied = offset + renderedLabels.length;
  const pageCount = Math.ceil(occupied / slots);
  for (let pageIndex = 0; pageIndex < pageCount; pageIndex++) {
    let page = sheet.children[pageIndex];
    if (!page) {
      page = document.createElement('div');
      page.className = 'paper';
      sheet.append(page);
    }
    const unusedSlots = new Map();
    for (const cell of page.children) {
      if (cell.dataset.slot) unusedSlots.set(cell.dataset.slot, cell);
    }
    const cells = Array.from({length: slots}, (_, position) => {
      const label = renderedLabels[pageIndex * slots + position - offset];
      if (label) return label.element;

      const slotNumber = String(position + 1);
      const existing = unusedSlots.get(slotNumber);
      if (existing) {
        unusedSlots.delete(slotNumber);
        return existing;
      }
      const placeholder = document.createElement('span');
      placeholder.className = 'empty-slot';
      placeholder.dataset.slot = slotNumber;
      placeholder.setAttribute('aria-hidden', 'true');
      return placeholder;
    });
    for (const placeholder of unusedSlots.values()) placeholder.remove();
    placeGridCells(page, cells, atomicMove);
  }

  // Leave outgoing labels connected until their destination pages can move them.
  while (sheet.children.length > pageCount) sheet.lastElementChild.remove();
}

function setLabelFit({barcode, moduleCount}, isLogistics) {
  if (isLogistics || moduleCount === null) return;
  const widthInEms = moduleCount * 2 / BARCODE_MEASURE_SIZE;
  barcode.style.setProperty('--fit-size', `calc(var(--fit-width) / ${widthInEms})`);
}

function updateLabels(items, slots, start, isGS1, isLogistics) {
  const layout = {stock: stock.value, mode: mode.value, start};
  const sameMode = renderedLayout?.mode === layout.mode;
  const reuse = sameMode && renderedLayout.stock === layout.stock;
  const previous = sameMode ? renderedLabels : [];
  const matches = matchingLabels(items, previous);
  const moved = reuse && (renderedLayout.start !== start || matches.some((label, index) => label && label !== previous[index]));
  const atomicMove = typeof sheet.moveBefore === 'function';
  const restore = moved && !atomicMove;
  const focused = restore && sheet.contains(document.activeElement) ? document.activeElement : null;
  const scrollPositions = [];
  if (restore) {
    for (const {element} of previous) {
      const scrollLeft = element.scrollLeft;
      if (scrollLeft) scrollPositions.push([element, scrollLeft]);
    }
  }
  const moduleCounts = new Map(previous.map(({payload, moduleCount}) => [payload, moduleCount]));
  const toMeasure = new Map();
  const toFit = [];
  let created = false;
  renderedLabels = items.map((item, index) => {
    const match = matches[index];
    if (reuse && match) return match;
    const label = makeLabel(item, isGS1);
    created = true;
    // At the measurement size, a barcode has the same width on every paper layout.
    const moduleCount = moduleCounts.get(item.payload);
    if (moduleCount != null) {
      label.moduleCount = moduleCount;
      setLabelFit(label, isLogistics);
    } else {
      if (toMeasure.has(item.payload)) {
        label.barcode.hidden = true;
      } else {
        label.barcode.style.fontSize = `${BARCODE_MEASURE_SIZE}px`;
        toMeasure.set(item.payload, label);
      }
      toFit.push(label);
    }
    return label;
  });
  if (!reuse || moved || created || previous.length !== renderedLabels.length) {
    if (!reuse) {
      sheet.replaceChildren();
    } else {
      const retained = new Set(matches);
      for (const label of previous) {
        if (!retained.has(label)) label.element.remove();
      }
    }
    if (slots) placeStockLabels(slots, start, atomicMove);
    else placePlainLabels(atomicMove);
  }
  renderedLayout = layout;
  sheet.hidden = false;

  // Measure one copy of each new barcode before fitting every copy.
  for (const {barcode, payload} of toMeasure.values()) {
    moduleCounts.set(payload, barcodeModules(barcode.getBoundingClientRect().width, payload.length, isGS1));
  }
  for (const label of toFit) {
    label.moduleCount = moduleCounts.get(label.payload);
    label.barcode.style.removeProperty('font-size');
    setLabelFit(label, isLogistics);
    label.barcode.hidden = false;
  }
  if (focused?.isConnected && document.activeElement !== focused) focused.focus({preventScroll: true});
  for (const [element, scrollLeft] of scrollPositions) {
    if (element.isConnected) element.scrollLeft = scrollLeft;
  }
}

function renderSheet() {
  if (!ready) return;
  if (importing) {
    previewNeedsRefresh = true;
    return;
  }
  previewNeedsRefresh = false;
  hint.textContent = mode.value === 'hex'
    ? `Use up to 100 labels. Enter up to ${MAX_CODE128_LENGTH} hex bytes per value, such as 41 00 80 FF.`
    : mode.value === 'gs1'
      ? 'Use up to 100 labels. Enter bracketed GS1 fields, such as (01)09506000134352, or compact GS1 data with | separators.'
      : `Use up to 100 labels and ${MAX_CODE128_LENGTH} characters per value. Spaces, case and leading zeros are preserved.`;
  const isLetterStock = stock.value === 'letter30';
  const isLogistics = stock.value === 'logistics46';
  const isPlain = stock.value === 'plain';
  const slots = isPlain ? 0 : isLetterStock ? 30 : 1;
  const start = isLetterStock ? slot.valueAsNumber : 1;
  columnsField.hidden = !isPlain;
  slotField.hidden = !isLetterStock;
  guidesField.hidden = isPlain;
  captionsField.hidden = isLogistics;
  stockHint.hidden = isPlain;
  stockHint.textContent = isLetterStock
    ? 'Slots run left to right, then top to bottom. Print at actual size (100%) on US Letter. Follow your stock’s instructions for feeding sheets.'
    : 'Select 4 × 6-inch paper in your printer settings and print at actual size (100%).';

  // Keep the CSV selection current even when a paper setting blocks printing.
  const isCsv = format.value === 'csv';
  const data = parseSource(source.value, isCsv);
  if (isCsv && data.error) columnField.hidden = true;
  else updateColumns(data.headers ?? [], {hasRows: !isCsv || data.records.length > 0});

  if (isLogistics) {
    stockHint.textContent += ` This preset uses 0.50 mm modules and ${LOGISTICS_BAR_HEIGHT_MM} mm bars with GS1 text underneath.`;
    if (mode.value !== 'gs1') {
      hideLabels('Select GS1-128 for this paper layout.');
      return;
    }
  }
  const invalidSlot = isLetterStock && (!Number.isInteger(start) || start < 1 || start > slots);
  slot.setAttribute('aria-invalid', String(invalidSlot));
  if (invalidSlot) {
    hideLabels('Choose a starting slot from 1 to 30.');
    return;
  }
  if (data.error) {
    hideLabels(data.error);
    return;
  }
  if (isCsv && !data.records.length) {
    hideLabels('Add at least one barcode value.');
    return;
  }
  if (isCsv && column.value === '') {
    hideLabels('Choose the CSV column to encode.');
    return;
  }
  const result = prepareLabelBatch(data.records, isCsv ? Number(column.value) : 0, mode.value, validatedBatch);
  if (result.error) {
    hideLabels(result.error);
    return;
  }
  validatedBatch = {mode: mode.value, labels: result.labels};

  const count = Number(columns.value);
  const isGS1 = mode.value === 'gs1';
  sheet.style.setProperty('--columns', count);
  sheet.style.setProperty('--logistics-width', `${LOGISTICS_WIDTH_MM}mm`);
  if (isLogistics) sheet.style.setProperty('--print-font-size', `${LOGISTICS_FONT_MM}mm`);
  else sheet.style.removeProperty('--print-font-size');
  sheet.dataset.stock = stock.value;
  updateLabels(result.labels, slots, start, isGS1, isLogistics);

  for (const [i, {moduleCount}] of renderedLabels.entries()) {
    const line = result.labels[i].line;
    if (moduleCount === null) {
      discardLabels(`Line ${line}: The browser could not shape this barcode. Reload the page to update the font.`);
      return;
    }
    if (isLogistics) {
      const printedWidth = moduleCount * LOGISTICS_MODULE_MM;
      if (printedWidth > LOGISTICS_WIDTH_MM) {
        discardLabels(`Line ${line}: The barcode needs ${printedWidth} mm at logistics print size. This layout fits ${LOGISTICS_WIDTH_MM} mm.`);
        return;
      }
    }
  }

  // Match the horizontal padding and four-pixel fit allowance in the print CSS.
  const cellWidthMm = isLetterStock ? 2.475 * 25.4 : isPlain
    ? (A4_PRINTABLE_WIDTH_MM - (count - 1) * 7) / count - 6 : 3.6 * 25.4 - 6;
  const isDense = !isLogistics && renderedLabels.some(({moduleCount}) =>
    hasNarrowPrintBars(moduleCount, cellWidthMm - 4 * 25.4 / 96, isLetterStock ? 50 : 100));
  const printSuggestion = !isPlain ? ' Use wider stock or scan a test label.'
    : count === 2 ? ' Try one column.' : ' Try landscape or wider paper.';
  const assumedPaper = isPlain ? ' on portrait A4' : '';
  const denseMessage = ` At ${PRINT_REFERENCE_DPI} dpi${assumedPaper}, some bars may be under two dots wide.${printSuggestion}`;
  const pages = slots ? Math.ceil((result.labels.length + start - 1) / slots) : 0;
  const pageMessage = pages ? ` on ${pages} ${pages === 1 ? 'page' : 'pages'}` : '';
  status.textContent = `${result.labels.length} ${result.labels.length === 1 ? 'label' : 'labels'} ready${pageMessage}.`
    + (isDense ? denseMessage : '');
  printButton.disabled = false;
  updatePreviewOptions();
}

function finishImport() {
  importing = false;
  fileInput.value = '';
  sheet.removeAttribute('aria-busy');
}

function editSource() {
  importRevision++;
  finishImport();
  fileStatus.textContent = '';
  renderSheet();
}

fileInput.addEventListener('change', async () => {
  const file = fileInput.files[0];
  if (!file) return;
  const revision = ++importRevision;
  importing = true;
  fileStatus.textContent = 'Reading CSV…';
  sheet.setAttribute('aria-busy', 'true');
  printButton.disabled = true;
  let imported;
  try {
    if (file.size > MAX_CSV_FILE_BYTES) throw new Error('The CSV is too large.');
    const bytes = await file.arrayBuffer();
    if (revision !== importRevision) return;
    const decoded = new TextDecoder('utf-8', {fatal: true, ignoreBOM: true}).decode(bytes);
    // Keep the file marker if removing it would expose a literal U+FEFF
    // at the start of the header to the parser. Match textarea line endings.
    const normalized = decoded.replace(/^\ufeff(?!\ufeff)/, '').replace(/\r\n?/g, '\n');
    const data = parseLabelCsv(normalized);
    if (data.error || !data.records.length) {
      throw new Error(data.error ?? 'The CSV needs at least one data row.');
    }
    imported = {text: normalized, isCsv: true, data};
  } catch (error) {
    if (revision !== importRevision) return;
    const message = error instanceof TypeError ? 'Use a CSV file saved as UTF-8.' : error.message;
    fileStatus.textContent = `${message} The current label data is still in the editor.`;
  }
  if (revision !== importRevision) return;
  finishImport();
  if (imported) {
    fileStatus.textContent = '';
    source.value = imported.text;
    format.value = 'csv';
    parsedInput = imported;
    updateColumns(imported.data.headers, {isNewFile: true});
  }
  if (imported || previewNeedsRefresh) renderSheet();
  else printButton.disabled = sheet.hidden;
});

for (const control of [mode, column, columns]) control.addEventListener('change', renderSheet);
for (const control of [guides, captions]) control.addEventListener('change', updatePreviewOptions);
stock.addEventListener('change', () => {
  if (stock.value === 'logistics46') mode.value = 'gs1';
  renderSheet();
});
slot.addEventListener('input', renderSheet);
source.addEventListener('input', editSource);
format.addEventListener('change', editSource);
printButton.addEventListener('click', () => window.print());
window.addEventListener('resize', setPreviewScale);

observePreviewWidth(sheet, updatePreviewTabStops);

document.fonts.load(`${BARCODE_MEASURE_SIZE}px Code128`).then(fonts => {
  if (!fonts.length) throw new Error('Font unavailable');
  ready = true;
  setPreviewScale();
  renderSheet();
  loadGS1().then(() => {
    if (mode.value === 'gs1') renderSheet();
  });
}).catch(() => discardLabels('The barcode font could not load.'));
