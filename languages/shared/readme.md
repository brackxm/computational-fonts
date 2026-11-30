# Shared font circuits and shaping runtimes

WebAssembly, Verilog and LLVM IR compile to the same Boolean circuits and OpenType
glyph-register format. This folder contains their common implementation:

```text
languages/shared/
├── fontcircuit/            # Repository-local Python package
│   ├── gsub/circuit.py    # Boolean wires, operations and font emission
│   ├── gsub/tables.py     # Packed GSUB/GDEF serialization
│   ├── runtime.py         # Input encoding, shaping and output validation
│   └── harfbuzz.py        # System HarfBuzz binding
├── playground/
│   ├── runtime.mjs        # Browser register encoding and validation
│   └── worker.mjs         # HarfBuzz shaping worker used by both playgrounds
├── vendor/harfbuzzjs/      # Pinned browser engine and upstream licenses
└── tests/                 # Shared-package integration checks
```

The language packages expose `languages/shared` on Python's import path when
loaded, so their existing repository-local build and run commands work from any
working directory. All three frontends import `fontcircuit` directly. Standalone
callers can set `PYTHONPATH=languages/shared` from the repository root:

```sh
PYTHONPATH=languages/shared python3 -m fontcircuit.runtime program.ttf 123 77
```

The `wasmfont.runtime`, `wasmfont.harfbuzz` and `wasmfont.gsub` modules forward
existing imports to this package. They contain no separate backend or runtime.
Language frontends own source parsing, lowering, execution bounds and
port/function metadata. The shared runtime serializes inputs and decodes
shaped bits without interpreting source.

The emitter uses `wasm-gsub-registers-v1` whenever its three glyphs per gate
fit the font's glyph and glyph-name limits. Larger circuits can use
`wasm-gsub-registers-v2`, which allocates two glyphs per wire and one shared
completion marker. Each GSUB gate write inserts the marker after the bit it
computed. Gate lookups skip markers when reading operands. Both native and
browser runtimes require a marker immediately after every computed gate
before returning results. Fonts that fit v1 keep their original encoding.
[OpenType multiple substitution](https://learn.microsoft.com/en-us/typography/opentype/spec/gsub#lookup-type-2-multiple-substitution-subtable)

The GSUB serializer shares identical rule sets, coverages and class definitions
between chained contextual subtables. Headers precede their shared blocks in
bounded offset windows sized by their distinct stored blocks, keeping every
16-bit reference forward and in range. The two v1 write lookups share one
scratch coverage. Automatic layout selection compares separate and coalesced gate
subtables at each policy's smallest feasible batch size and keeps the smaller
serialized GSUB/GDEF pair. Singleton groups also compare glyph-based and
class-based rules, retaining the smaller encoding. Backtrack class zero is the
implicit wildcard; class one rejects uninitialized operands. Sparse class
definitions choose Format 1 or 2 by their actual size. Compatibility exceptions
retain glyph-based rules.

This reduces font bytes while preserving glyph IDs, gate evaluation order,
operand visibility, truth tables, execution bounds and the ABI. The language
builders use the same packing pass, including for the bundled playground fonts.

LLVM, WebAssembly and Verilog additionally opt into `fontbuild.compact_layout`
when building in this repository. It compares bounded extension-subtable sharing
against the serializer's exact raw bytes and keeps only a smaller encoding
within its twofold sanitizer-work ceiling. It compares bounded 60,000- and
65,000-byte windows and both ordinary and original header layouts, retaining
the smallest valid representation. The original header policy preserves all
header bytes except extension payload addresses, including the compiler's
existing placement across offset windows. The circuit emitter defaults to its
original layout; copied language directories without `fontbuild` also retain it.

LLVM and WebAssembly opt into an additional native repacking comparison using
their pinned uharfbuzz build dependency. It runs after bounded sharing and
retains the table on failure, missing native support, excessive compression or
no reduction in padded SFNT storage. Verilog retains the pure-Python path.

Across the 56 bundled WebAssembly and Verilog fonts, block sharing reduces
the combined size from 106,231,740 to 28,803,092 bytes (72.9%). Examples:

| WebAssembly font | Before (bytes) | After (bytes) | Reduction |
| --- | ---: | ---: | ---: |
| `four_divs64` | 25,096,116 | 3,366,584 | 86.6% |
| `divmul64` | 6,552,468 | 1,816,168 | 72.3% |
| `expensive64` | 4,255,316 | 1,572,480 | 63.0% |
| `three_divs64` | 21,770,276 | 2,225,840 | 89.8% |

Python builds require FontTools; native execution additionally requires the
system HarfBuzz library. Each language documents its dependencies and tests.
The browser worker loads the pinned [HarfBuzzJS runtime](vendor/harfbuzzjs/)
from this folder, with no dependency on either language's folder.

From the repository root:

```sh
python3 -m pytest languages/shared/tests -q
node --test languages/wasm/tests/test_playground.mjs languages/verilog/tests/test_playground.mjs
```
