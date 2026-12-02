# Code 128 and GS1-128 barcode font

Type `ASSET-004217` and apply **Code 128 Encoder** to get a scannable Code 128
barcode. The font calculates the checksum, inserts the start and stop patterns,
and leaves a ten-module quiet zone at each end. Editing the ID recalculates the
barcode. Copying it from the editable document gives you the original ID,
including its case and leading zeros.

[Browser playground](playground.html) · [Print label sheets](labels.html) ·
[Download the font](code128-font.ttf) ·
[Editable LibreOffice specimen](code128.odt)

## Print a batch of labels

Open [label sheets](labels.html), then paste one value per line or import a
UTF-8 CSV and select the barcode column. The page preserves data as text,
including leading zeros and spaces. Pick Code 128 text, Code 128 hex bytes
or GS1-128 for the whole batch. Select **Print labels** to print or save to
PDF. You can include a readable caption under each barcode.

Choose **US Letter · 30 labels (5160)** for a 3 × 10 sheet of 2⅝ × 1-inch
labels, or **4 × 6 in** for one label per page. The US Letter layout can
start at any slot on its first page, numbered left to right and top to
bottom. For either stock layout, use **Print alignment outlines** to check
placement on plain paper. Select the matching paper size, print at
**Actual size (100%)**, and turn off browser headers and footers. Short
labels may shorten long captions to fit, while the barcode retains the
complete value. Avery recommends feeding its label sheets through the printer
only once. See the [5160 template](https://www.avery.com/templates/5160) and
[Avery’s feeding guidance](https://www.avery.com/help/article/can-i-print-a-few-labels-and-save-the-label-sheet-for-future-printing).

For GS1-128 logistics sizing, choose **4 × 6 in · GS1-128 logistics sizing**.
It prints one barcode per page with 0.50 mm modules, 32 mm bars, ten-module
quiet zones, and the GS1 field text underneath. If a barcode including its
quiet zones needs more than 91 mm of width, the batch displays the offending
line and blocks printing. Use 4 × 6-inch paper at **Actual size (100%)**.
This preset supplies the barcode and its readable text for a logistics
workflow. See the [GS1 Logistic Label Guideline](https://ref.gs1.org/guidelines/logistic-label/#page=26)
for the rest of the label layout.

The page accepts up to 100 labels and keeps all labels off the print sheet
if any input value fails validation. Blank physical lines are skipped.
CSV fields can contain commas or quotes when they are quoted correctly.
The current preview stays visible while a CSV file is read, and printing pauses.
If the file cannot be read or parsed, the current label data stays in the editor.
While you fix a CSV syntax error in the editor, the page remembers your
selected barcode column. If a valid header change makes the selection
ambiguous, choose a column again before printing. Choose again when importing
a new file whose selected heading is blank or duplicated.
The column picker uses escapes such as `\n`, `\t`, and `\x20` to show
otherwise hidden line breaks, tabs, and significant spaces in headings.
For wider barcodes, use one column or landscape paper and scan a test label
from the target printer before printing the batch.
To scroll a wide label or sheet preview with the keyboard, press Tab to focus
it, then use the left and right arrow keys.

## Use in a label or document

- Apply the font to a dedicated field containing **1–128 characters**. Ordinary
  IDs can contain printable ASCII, including spaces, and Latin-1
  characters U+00A0–U+00FF. Keep the whole value in one left-to-right shaping
  run with consistent formatting. No checksum character or external encoder
  is needed.
- Enable **Contextual Alternates** (`calt`) in the editor if needed. Avoid letter
  spacing, justification, line wrapping and automatic punctuation replacement.
  LibreOffice Writer accepts `Code 128 Encoder:+calt` in the font selector
  when the font is installed. The specimen embeds the font.
- For printing, use black on white and start at **100 pt** (about 0.34 mm per
  module). Keep the blank space at both ends clear. Scan a sample from the
  final printer or PDF workflow before using the labels. Printing the
  playground prints the barcode and optional text below it, and scales the
  bars down to fit narrower paper. Long values can need wider labels,
  especially if they contain extended bytes or control characters.
  The browser tools flag layouts where the narrowest bars may cover fewer
  than two dots at 300 dpi. For plain paper the estimate uses portrait A4.
  If the screen preview scrolls, use a wider window or print the label to see
  the whole barcode at once.

The font chooses a **minimum-symbol encoding** across Code Sets A, B and C,
including code-set changes, one-character shifts, digit pairing and both
FNC4 modes. Leading zeros, case and ordinary spaces are data.
For a caption drawn by the font, enable **Stylistic Set 2** (`ss02`) alongside
`calt`. It draws printable text beneath the corresponding bars without
changing the barcode or its width. Control symbols have no font caption.
On screen, the playground uses this feature for ordinary text. Hex, GS1-128
and control-picture captions use separate text. Printed captions use separate
text in every mode so they stay readable when the barcode shrinks to fit.
Browser captions mark each leading or trailing space as `␣`, a soft hyphen
as `⟨SHY⟩`, and a nonbreaking space as `⟨NBSP⟩` in Code 128 text.

An overlong value or a value with unsupported characters in the same shaping
run stays plain. Applications can split text into several runs or normalize it
before shaping. Validate source data and scan a sample from the target
application before a batch print. The playground rejects pasted line breaks
and other unsupported inputs.

## GS1-128

Select **GS1-128** in the playground. Enter
`(01)09506000134352(10)BATCH(17)271231` to check the GTIN, lot and expiry.
The bundled [GS1 Syntax Engine](https://github.com/gs1/gs1-syntax-engine)
checks both input formats against its embedded Application Identifier
dictionary, including formats, check digits, dates, and required or
incompatible combinations. It inserts FNC1 where the GS1 rules require it.
For example, the bracketed input also accepts `(01)09506000134352(3103)001234`
for a GTIN and net weight. Enter numeric AIs in complete parentheses.
Use `\(` for a literal opening parenthesis before a digit in a field value.

For prepared data, enter the compact string
`010950600013435210BATCH|17271231`. Use `|` wherever an FNC1 separator is
required. Both forms share a 48-character encoded input limit, including
separators. The font inserts the leading FNC1 and encodes the separators.
Captions show the parsed AIs in parentheses in either input format.

In an editor that supports stylistic sets, enable **Stylistic Set 1**
(`ss01`) as well as `calt`, prefix the data with `]`, and use `|` for each
separator. The browser tools use the font's private-use byte aliases
and explicit GS1 and FNC1 glyphs so the barcode shapes as a single run.
In a single shaping run, `U+E100` and `U+E101` also work without `ss01`.
With the default font settings, a literal `]` or `|` stays ordinary Code 128 data.

## Control and extended bytes

| Input text | Encoded value |
|---|---|
| Control Pictures U+2400–U+241F (`␀` through `␟`) | Bytes 00–1F through Code Set A |
| U+2421 (`␡`) | DEL (7F) |
| U+E180–U+E19F | Bytes 80–9F through Code Set A and FNC4 |
| Latin-1 U+00A0–U+00FF | Bytes A0–FF through automatic FNC4 |
| U+E102 or U+E103 | Explicit FNC2 or FNC3 symbol |

The font selects Start A when it gives the shortest encoding, as with `␀␁A`.
It can also switch from B or C to A and stay there for a run of controls,
as with `xyz␀␁␂` or `12345678␀␁␂`. In `xyz␁xyz` it uses a one-character
SHIFT to encode the isolated control and then resumes Set B.

The font can enter or leave persistent extended-byte mode with a double FNC4,
use a single FNC4 for one byte in the opposite range, or hold the latch
across a Code Set C digit run when that makes a shorter symbol.
For example, 20 consecutive Latin-1 bytes at the end take 22 data symbols
instead of 40. [Code 128 function characters](https://ref.gs1.org/standards/genspecs/23.0.0/#page=287)

The playground accepts the visible control pictures and Latin-1 text. Use
the private-use characters directly in the font in an editor that keeps them
in the same shaping run. Scanners may interpret function symbols and render
control or extended bytes according to their configuration.

For raw byte data, select **Code 128 · hex bytes** in the playground or label
sheet. Enter one to 128 bytes as hex pairs, such as `41 00 80 FF` or
`410080ff`. Spaces and tabs between bytes are optional. For CSV, put one hex
value in each cell of the selected barcode column. The caption displays the
bytes in uppercase hex. The browser maps each pair to the font's
U+E200–U+E2FF range so mixed byte values shape together.

## How it works

The glyphs follow the symbol widths in the
[GS1 General Specifications, figure 5.4.3.2-1](https://ref.gs1.org/standards/genspecs/24.0.0/#page=287).
GSUB first checks the input. A reverse pass assigns each position the
minimum suffix cost for every code set, both FNC4 states and a pending
digit pair. The builder stores the cost **differences** in a finite table.
A forward pass picks the cheapest start and then follows those costs,
emitting the data and any needed switches, shifts or functions. A GS1
start always emits its mandatory FNC1 before the data.
Each emitted symbol contributes its value times its position, modulo 103.
A contextual lookup adds those weights from left to right. The final state
becomes the checksum pattern, followed by the stop pattern and trailing
quiet zone. Intermediate states have no width or ink.

## Build and test

From the repository root, with Python 3.10 or later:

```sh
python3 -m pip install fonttools uharfbuzz
python3 graphics/code128/build.py
python3 specimens/build.py --project graphics/code128
python3 -m unittest discover -s graphics/code128 -p 'test_*.py'
node --test graphics/code128/test_gs1_input.cjs
node --test graphics/code128/test_label_input.cjs
```

The checked-in GS1 browser bundle is generated from the official
`gs1encoder-1.4.1.tgz` npm archive with
`python3 graphics/code128/bundle_gs1.py /path/to/gs1encoder-1.4.1.tgz`.
The generator checks the archive's published integrity hash. The finished
pages work from disk without contacting npm.

`--output PATH` builds the font at a different location. The bundled TTF
retains the pinned Roboto Regular outlines for plain text and original bar
outlines for the barcode. See the [third-party notices](../../THIRD_PARTY_NOTICES.md).
