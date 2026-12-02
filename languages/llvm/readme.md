# LLVM IR to executable OpenType

This compiler translates a bounded subset of LLVM IR into the shared
GSUB Boolean-circuit backend. Python encodes argument bits and uninitialized
scratch glyphs, HarfBuzz executes ordered substitutions, and the decoder reads
the computed result. The same font accepts different runtime inputs without
recompilation. No complete-program input/output enumeration is used.

This is a working compiler for the subset below, **not general LLVM
compatibility**. Examples include actual Clang and Rust LLVM IR and bitcode,
441 executable fonts, paired manifests and benchmark results.

## TinyGo temperature sparkline

The [sparkline preview](sparkline.html) plots eight temperatures and lets you
switch between the LLVM and Wasm fonts. Both are compiled from the [same TinyGo
program](../shared/examples/tinygo-sparkline/main.go). The font clips the input
to −20–50 °C, rounds to the nearest 10 °C with ties toward the warmer row, and
fills the vertical span between each sample and its predecessor. The browser
packs the inputs and paints the returned mask on an 8 × 8 canvas.

The entry point `run` takes two 64-bit words. Each word packs four signed
16-bit temperatures in tenths of a degree Celsius, earliest in the low bits.
The result is a 64-bit pixel mask. Its low byte is the leftmost column, and
bit 0 of each byte is the top row.

Regenerate the assets from the repository root with the same TinyGo 0.45.0,
Go 1.27.4, and pinned Python environment as the [TinyGo telemetry
example](#tinygo-telemetry-example).

~~~sh
tinygo_sparkline=$(mktemp -d)
for format in ll wasm; do
  tinygo build -target=wasm-unknown -gc=none -scheduler=none -panic=trap \
    -no-debug -opt=2 -o "$tinygo_sparkline/sparkline.$format" \
    ./languages/shared/examples/tinygo-sparkline/main.go
done
cp "$tinygo_sparkline/sparkline.ll" languages/llvm/examples/tinygo-sparkline.ll
/tmp/llvmfont-env/bin/python languages/llvm/build.py \
  languages/llvm/examples/tinygo-sparkline.ll --function run -o languages/llvm/fonts/tinygo_sparkline.ttf
"$(tinygo env TINYGOROOT)/bin/wasm-opt" "$tinygo_sparkline/sparkline.wasm" \
  --remove-exports '--pass-arg=remove-exports@fmin*' \
  --remove-exports '--pass-arg=remove-exports@fmax*' \
  --remove-empty-function-exports --remove-unused-module-elements \
  -o languages/wasm/examples/tinygo-sparkline.wasm
/tmp/llvmfont-env/bin/python languages/wasm/build_playground.py --example tinygo-sparkline
~~~

## Binary telemetry decoder

The [browser telemetry decoder](telemetry.html) reads a 12-byte demo sensor
frame. Enter two hex digits per byte. Spaces and line breaks between bytes are
optional. For example, `A5 10 2A 02 01 ED 00 E6 01 E4 0C 59` reports sensor
`0x2A`, sequence 258, temperature 23.7 °C, humidity 48.6%, and voltage 3.300 V.
On a checksum mismatch, the decoder shows the received last byte and the
checksum computed from the preceding bytes. The mismatch can come from an
altered payload or an altered checksum byte.

| Byte offsets | Field | Encoding |
|---|---|---|
| 0 | Marker | `A5` |
| 1 | Version and flags | Version 1 in the high nibble. Bits 0 and 1 flag low battery and sensor fault. Bits 2 and 3 must be zero. |
| 2 | Sensor ID | Unsigned byte |
| 3–4 | Sequence | Unsigned 16-bit integer, little-endian |
| 5–6 | Temperature | Signed 16-bit integer, little-endian, in tenths of a degree Celsius |
| 7–8 | Relative humidity | Unsigned 16-bit integer, little-endian, in tenths of a percent (0–1000) |
| 9–10 | Supply voltage | Unsigned 16-bit integer, little-endian, in millivolts |
| 11 | CRC-8 | Bytes 0–10, MSB first, polynomial `0x07`, initial value 0, final XOR 0 |

The browser packs the bytes into three little-endian 32-bit words. One HarfBuzz
call returns eight 32-bit registers in order: status, computed checksum, flags,
sensor ID, sequence, signed temperature, humidity, and voltage. Status 0 means
success. Status values 1–5 indicate the first failure in this order: wrong
marker, checksum mismatch, unsupported version, reserved flags, or out-of-range
humidity. The six reading registers are zero on error.

Serve the repository over localhost or HTTPS. To regenerate the IR with Clang
22 and rebuild the font with the pinned LLVM test environment, run the
following from the repository root.

~~~sh
(cd languages/llvm/examples && clang --target=x86_64-unknown-linux-gnu -O2 \
  -S -emit-llvm binary-telemetry.c -o binary-telemetry.ll)
/tmp/llvmfont-env/bin/python languages/llvm/build.py \
  languages/llvm/examples/binary-telemetry.ll -o languages/llvm/fonts/binary_telemetry.ttf
~~~

### TinyGo telemetry example

The [shared Go example](../shared/examples/tinygo-telemetry.go) validates the same
frame format and compiles through both the LLVM and Wasm backends. Its entry
point `run` takes three little-endian 32-bit words. Its 64-bit result packs
status, computed CRC-8, temperature, humidity, and sequence from low to high
bits, with widths 8, 8, 16, 16, and 16. The three reading fields are zero on
error. Read temperature as a signed 16-bit value. For the sample frame above
the result is `0x0102_01e6_00ed_59_00`.

~~~sh
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/tinygo_telemetry.ttf 0x022a10a5 0xe600ed01 0x590ce401
# 72622631361009920
~~~

To regenerate both examples, use the official Linux amd64 release of TinyGo
0.45.0 with Go 1.27.4 and the pinned LLVM Python environment from Quick start.
Run these commands from the repository root. The Go source uses TinyGo's
`//export` directive to give the standalone function the same scalar ABI on
both backends.

~~~sh
tinygo_examples=$(mktemp -d)
for format in ll wasm; do
  tinygo build -target=wasm-unknown -gc=none -scheduler=none -panic=trap \
    -no-debug -opt=2 -o "$tinygo_examples/telemetry.$format" \
    ./languages/shared/examples/tinygo-telemetry.go
done
cp "$tinygo_examples/telemetry.ll" languages/llvm/examples/tinygo-telemetry.ll
/tmp/llvmfont-env/bin/python languages/llvm/build.py \
  languages/llvm/examples/tinygo-telemetry.ll --function run --max-steps 24 \
  -o languages/llvm/fonts/tinygo_telemetry.ttf

"$(tinygo env TINYGOROOT)/bin/wasm-opt" "$tinygo_examples/telemetry.wasm" \
  --remove-exports '--pass-arg=remove-exports@fmin*' \
  --remove-exports '--pass-arg=remove-exports@fmax*' \
  --remove-empty-function-exports --remove-unused-module-elements \
  -o languages/wasm/examples/tinygo-telemetry.wasm
/tmp/llvmfont-env/bin/python languages/wasm/build_playground.py --example tinygo-telemetry
~~~

The Wasm build discards the runtime's unused floating-point helper exports and
the empty `_initialize` export. The bundled module has no imports. The Wasm
font backs the 12-byte stack frame at address 65524 and gives the CRC loop
12 iterations. The LLVM compiler uses a 24-block limit.

## Tiny expression calculator

The [browser calculator](calculator.html) accepts signed 16-bit integers and
up to three operations using `+`, `-`, `*`, and `/`. Multiplication and
division bind more tightly than addition and subtraction. Parentheses group
operations, and division truncates toward zero. The font reports division by
zero and overflow at any intermediate step. For example, `(12 + 8) * 3 - 7`
returns `53`.

The browser parses and orders the operations. A single HarfBuzz call evaluates
the whole program in the font. The font takes four signed 16-bit literals and
a packed 32-bit instruction word. The low three bytes each contain an operator
(0–3 for addition, subtraction, multiplication, and division) in bits 0–1, the
left register in bits 2–4, and the right register in bits 5–7. Registers 0–3
hold the literals, registers 4–6 receive the corresponding instruction
results, and register 7 is zero. The high byte of the instruction word is
reserved and must be zero. The browser pads short programs with additions of
zero, so register 6 holds the answer.

The result packs the signed answer in the low 16 bits and the status in the
high 16 bits. Status 0 means success. Status values 1–3 indicate division by
zero, overflow, or an invalid instruction word. The answer bits are zero on
error.

Serve the repository over localhost or HTTPS. To regenerate the IR with Clang
22 and rebuild the font with the pinned LLVM test environment, run the
following from the repository root.

~~~sh
(cd languages/llvm/examples && clang --target=x86_64-unknown-linux-gnu -O2 \
  -S -emit-llvm tiny-expression.c -o tiny-expression.ll)
/tmp/llvmfont-env/bin/python languages/llvm/build.py \
  languages/llvm/examples/tiny-expression.ll -o languages/llvm/fonts/tiny_expression.ttf
~~~

## Sprite decoder and pixel-art filter

In the [browser preview](playground.html), edit the runs for a 4 × 4 RGBA
sprite and compare the decoded tile with its filtered output. The browser
packs each two-digit hex token into a byte. The decoder font checks the run
count, lengths, and palette indices, then expands the runs in row order.
The filter font tints pixels at or above the luminance threshold, converts
the remaining pixels to grayscale, and preserves each input alpha byte.
Threshold and tint changes reuse the last decoded tile.

Each byte has a run length in the high nibble (1–15) and a palette index in
the low nibble (0–7). Color 0 is transparent. Runs can cross rows. For example,
`83 84` fills the tile with eight amber pixels followed by eight cream
pixels. The decoder takes 16 byte registers followed by the number of used
registers and returns a status followed by 16 packed RGBA pixels. Status 0
means success. Status values 1–5 report too many runs, a zero length, an
invalid palette index, an underfilled tile, or an overfilled tile, respectively.
Pixel results are zero on error.

From the repository root, run `python3 -m http.server --bind 127.0.0.1 8000`
and open `http://localhost:8000/languages/llvm/playground.html`. The preview
loads the bundled HarfBuzz WASM, fonts, and manifests over HTTP on localhost
or HTTPS.

To regenerate the IR from C using Clang 22 and rebuild the bundled fonts with
the pinned LLVM test environment:

~~~sh
(cd languages/llvm/examples && clang --target=x86_64-unknown-linux-gnu -O2 \
  -S -emit-llvm pixel-art-filter.c -o pixel-art-filter.ll)
(cd languages/llvm/examples && clang --target=x86_64-unknown-linux-gnu -O2 \
  -S -emit-llvm sprite-decoder.c -o sprite-decoder.ll)
/tmp/llvmfont-env/bin/python languages/llvm/build.py \
  languages/llvm/examples/pixel-art-filter.ll -o languages/llvm/fonts/pixel_art_filter.ttf
/tmp/llvmfont-env/bin/python languages/llvm/build.py --max-memory-bytes 128 \
  languages/llvm/examples/sprite-decoder.ll -o languages/llvm/fonts/sprite_decoder.ttf
~~~

## Quick start

Use Python 3.10–3.14 with a llvmlite 0.46 wheel available for your platform.
Tested: Python 3.12, LLVM 20.1.8, FontTools 4.63, HarfBuzz 15.
A system HarfBuzz shared library is required (macOS: `brew install harfbuzz`;
Debian/Ubuntu: `apt install libharfbuzz0b`).

For LLVM 22 text or bitcode using `ptrtoaddr` constant expressions,
create a separate virtual environment, install the requirements
below, then install `llvmlite==0.50.0` in that environment. This wheel supplies
the LLVM 22 reader. The pinned LLVM 20 environment reproduces the bundled
examples assembled with LLVM 20. With LLVM 22, the compiler preserves legacy
lifetime sizes in text IR and string-table bitcode before the reader can
upgrade the declarations.
[llvmlite LLVM 22 compatibility](https://llvmlite.readthedocs.io/en/v0.49.0/user-guide/llvm22.html)
[LLVM 22 lifetime auto-upgrade](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.0/llvm/lib/IR/AutoUpgrade.cpp)

From the repository root:

~~~sh
python3.12 -m venv /tmp/llvmfont-env
/tmp/llvmfont-env/bin/pip install -r languages/llvm/requirements.txt

/tmp/llvmfont-env/bin/python languages/llvm/build.py \
  languages/llvm/examples/max.ll -o /tmp/max.ttf
/tmp/llvmfont-env/bin/python languages/llvm/run.py /tmp/max.ttf -5 -2 --signed
# -2
/tmp/llvmfont-env/bin/python languages/llvm/run.py /tmp/max.ttf 123 77
# 123

/tmp/llvmfont-env/bin/python languages/llvm/build.py \
  languages/llvm/examples/clang.bc --function indexed -o /tmp/indexed.ttf
/tmp/llvmfont-env/bin/python languages/llvm/run.py /tmp/indexed.ttf 2 100
# 111

/tmp/llvmfont-env/bin/python languages/llvm/build.py \
  languages/llvm/examples/rust.bc --function rust_mix -o /tmp/rust.ttf
/tmp/llvmfont-env/bin/python languages/llvm/run.py /tmp/rust.ttf 2 3
# 643

# Optimized Clang: lifetimes, memcpy from an immutable global, dynamic indices.
/tmp/llvmfont-env/bin/python languages/llvm/build.py \
  languages/llvm/examples/clang-intrinsics.bc --function copied_array -o /tmp/copy.ttf
/tmp/llvmfont-env/bin/python languages/llvm/run.py /tmp/copy.ttf 2 100
# 110

# Optimized Rust: checked arithmetic returns the wrapped result plus bit 32.
/tmp/llvmfont-env/bin/python languages/llvm/build.py \
  languages/llvm/examples/rust-intrinsics.bc --function rust_checked_add -o /tmp/checked.ttf
/tmp/llvmfont-env/bin/python languages/llvm/run.py /tmp/checked.ttf 4294967295 1
# 4294967296

# Saturation, global side effects across calls, and copied pointer arrays.
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/rust_sat_add.ttf 4294967295 1
# 4294967295
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/clang_global_calls.ttf 1 100
# 108
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/rust_pointer_copy.ttf 1 100
# 101

# Runtime callback selection and constructor-initialized state.
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/rust_dispatch.ttf 2 10 3
# 31
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/clang_constructors.ttf 5
# 27

# Alias-aware tables and Rust's metadata-constrained callbacks.
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/alias_table.ttf 1 50
# 37
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/rust_merged_aliases.ttf 0 35
# 42

# Clang struct returns and by-value struct arguments.
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/clang_triple.ttf 10 3
# 13 9 7
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/clang_byval.ttf 13 9 7
# 26

# Byte swap or bit reversal selected from the runtime input.
/tmp/llvmfont-env/bin/python languages/llvm/build.py \
  languages/llvm/examples/clang-bits.bc --function hinted_mix32 -o /tmp/bits.ttf
/tmp/llvmfont-env/bin/python languages/llvm/run.py /tmp/bits.ttf 0x01234567
# 1732584193
/tmp/llvmfont-env/bin/python languages/llvm/run.py /tmp/bits.ttf 0x01234566
# 1721943168

# Optimized Rust reference loads: non-null, alignment and noundef metadata.
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/rust_reference_contract.ttf 1 100
# 129
# The same range-checking font accepts 0/1/254/255; other values report poison.
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/range_guard.ttf 255
# 255

# Bounded C99 variable-length arrays compiled by Clang.
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/clang_vla.ttf 3 100
# 107
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/dynamic_stack.ttf 8 100
# 100

# Raise the per-allocation cap when a program needs a larger bounded array.
/tmp/llvmfont-env/bin/python languages/llvm/build.py \
  languages/llvm/examples/dynamic-stack.ll --max-dynamic-alloca-bytes 32 \
  -o /tmp/stack.ttf
/tmp/llvmfont-env/bin/python languages/llvm/run.py /tmp/stack.ttf 17 7
# 7
~~~

Keep the `.json` manifest beside each `.ttf`. Its digest binds the ABI to that
exact font. These machine fonts use invisible glyph registers, not decimal text
or visible output. `run.py` only serializes bits, shapes once, validates the
tape and decodes integers. Without GSUB, scratch/output glyphs remain
uninitialized and decoding fails.

Default output is unsigned bit patterns. `--signed` displays two's-complement
integers; LLVM integer types themselves are signless. Arguments are reduced
modulo their declared width by the shared encoder. Aggregate results are
flattened in element order. Default entry parameters include individual integers
and the flattened integer fields of `byval` or `byref` parameters. An `sret` entry's hidden result
pointer is supplied by the font and its stored fields become the outputs.

Integers wider than 64 bits use two register arguments/results, least-significant
part first. An `i128` value is `(low64, high64)`; `i65` is `(low64, high1)`.
This also applies to wide fields inside flattened `byval` or `byref` inputs and aggregate/
`sret` outputs. Manifests record the mapping in `entry_abi.wide_parameters` and
`wide_results`, with argument/result indices, original LLVM types and aggregate
result paths. Registers remain at most 64 bits, so Python and browser HarfBuzz
use the existing shared runtime. Reconstruct a wide result as `low | (high << 64)`;
`--signed` interprets each register separately. Whole-value signed decoding must
use the original LLVM width after reconstruction.

~~~sh
# i128 addition: (2^64 - 1) + 1 -> low=0, high=1.
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/clang_wide_add.ttf 18446744073709551615 0 1 0
# 0 1
~~~

Fixed-vector parameters and results use lane order. A `<4 x i8>` argument
becomes four `i8` input registers; wide lanes use the same low/high convention.
Manifests describe direct vector inputs in `entry_abi.vector_parameters` and
vector outputs, including nested fields, in `vector_results`. Byval/sret vector
fields follow the same lane order. The runtime continues to receive scalar
registers and all lane computations execute through GSUB.

### Floating-point entry values

Build with `--float-entry` or pass `float_entry=True` to `build` or `compile_ir`
to expose LLVM `half`, `float`, and `double` directly at the entry boundary.
This supports scalars, fixed-vector lanes, and fields flattened from `byval`,
`sret`, and aggregate results. The manifest lists the floating register
indices and LLVM types in `entry_abi.float_parameters` and
`entry_abi.float_results`. The carriers are `i16`, `i32`, and `i64` IEEE bit
patterns.

`--float-entry` also exposes `bfloat`, `x86_fp80`, `fp128`, and
`ppc_fp128` as exact integer registers. `bfloat` uses an `i16` register.
The wider formats use least-significant-first registers, with a 16-bit upper
register for `x86_fp80` and a 64-bit upper register for the 128-bit formats.
The integer representation of `ppc_fp128` follows the module's byte order.
Use integer arguments and results for these formats.

~~~sh
/tmp/llvmfont-env/bin/python languages/llvm/build.py --float-entry \
  languages/llvm/examples/floating-entry.ll -o /tmp/floating-entry.ttf
/tmp/llvmfont-env/bin/python languages/llvm/run.py --typed \
  /tmp/floating-entry.ttf 1.5 2.5 -0.0 0.5 7
# 2.0 4.0 -0.0 0.5 7
~~~

`NativeFont.invoke_typed(*args)` accepts Python numbers for floating registers
and integers for integer registers. The browser's `RegisterFont.invokeTyped`
accepts JavaScript numbers in floating slots and exposes decoded numbers as
`value` on floating results. Both accept flattened inputs in register order.
Typed calls round to the register's IEEE format and preserve signed zero and
infinities. Use `invoke` or omit `--typed` to pass and recover exact bits,
including NaN payloads. With `--typed --signed`, signed display applies to
integer results. Use `--` before argument values such as `-inf` if the CLI
would otherwise parse them as options.

~~~sh
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/vector_shuffle.ttf 1 2 3 4
# 5 5 5 5
~~~

Python API:

~~~python
import sys
sys.path.insert(0, "languages/llvm")
from llvmfont import build, Limits
from fontcircuit.runtime import NativeFont

build("define i32 @f(i32 %a) { %r = add i32 %a, 1\nret i32 %r }",
      "/tmp/f.ttf", limits=Limits(max_steps=16))
with NativeFont("/tmp/f.ttf") as font:
    assert font.invoke(41) == 42
~~~

`build`/`compile_ir` accept IR strings, textual/bitcode bytes, or `Path` objects.
A plain string always means source text. `compile_ir` exposes the circuit for
tests and further backend work.

## Supported LLVM subset

| Area | Implemented behavior |
| --- | --- |
| Input | LLVM-verified `.ll` and `.bc` using llvmlite; opaque pointers |
| Integers | Every scalar width from `i1` through `i128`, plus `i256` values in fixed-arity IR |
| Floating bit payloads | IEEE binary16/binary32/binary64 values, scalar and vector `llvm.fabs`, `llvm.copysign`, `llvm.is.fpclass` and `fneg`, storage, bitcasts, and integer entry wrappers. `x86_fp80` supports classification, comparisons, and canonicalization. |
| Floating min/max | Scalar and vector `llvm.minimum`, `maximum`, `minnum`, `maxnum`, `minimumnum` and `maximumnum` for bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128` |
| Floating extrema reductions | Fixed and scalable bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128` `llvm.vector.reduce.fmin`, `fmax`, `fminimum`, and `fmaximum` |
| Ordered floating reductions | Fixed and scalable bfloat, binary16, binary32, binary64, `x86_fp80`, and binary128 `llvm.vector.reduce.fadd` and `fmul` with a scalar start value |
| Floating rounding | Scalar and vector `llvm.floor`, `ceil`, `trunc`, `round`, `roundeven`, `rint` and `nearbyint` for bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128` |
| Integer-result rounding | Scalar and vector `llvm.lround`, `llround`, `lrint`, and `llrint` from bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128` to signed integers |
| Floating arithmetic | Scalar and vector `fadd`, `fsub`, `fmul`, `fdiv`, `llvm.fma`, `llvm.fmuladd`, and `llvm.sqrt` for bfloat, binary16, binary32, binary64, `x86_fp80`, and binary128. Ordinary operations round to nearest with ties to even. |
| Floating integer powers | Scalar and vector bfloat, binary16, binary32, binary64, `x86_fp80`, and binary128 `llvm.powi` with a signed scalar i1–i128 exponent, subject to circuit limits |
| Floating decomposition and scaling | Scalar and vector bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128` `llvm.frexp` and `llvm.ldexp` with signed exponents and matching lane counts |
| Floating canonicalization | Scalar and vector bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128` `llvm.canonicalize` with static input and output denormal modes |
| Floating remainder | Exact scalar and vector bfloat, binary16, and binary32 `frem`. Binary64, `x86_fp80`, and binary128 accept a literal divisor or two operands directly widened from binary32. These profiles also apply to constrained and VP forms. |
| Floating conversion | Scalar and vector `fpext`, `fptrunc`, and `llvm.fptrunc.round` among bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128` where the cast changes the storage width |
| Binary16 storage conversion | Scalar `llvm.convert.to.fp16` and `llvm.convert.from.fp16` between i16 binary16 payloads and binary32 or binary64 |
| LLVM `half` values | Scalar and vector binary16 constants, storage, bitcasts, `fneg`, `llvm.fabs`, `llvm.copysign`, `llvm.is.fpclass`, `fcmp`, and precision casts between `half` and `float` or `double` |
| LLVM `bfloat` values | Scalar and vector comparisons, classification, sign operations, and precision casts with `float` and `double`. Constrained and vector-predicated forms cover comparisons and precision casts. |
| Floating entry ABI | Opt-in scalar and fixed-vector `half`, `float` and `double` inputs and results, including flattened `byval`, `byref`, `sret` and result fields |
| Constrained floating-point operations | Binary16/binary32/binary64 arithmetic, remainder, square root, fused multiply-add, comparisons, precision and integer casts, integral rounding, extrema, exponent scaling, and integer powers with masked IEEE exception flags. Binary128 includes addition, subtraction, multiplication, division, fused multiply-add, square root, and integer powers. |
| Floating-point contracts | Scalar and vector bfloat, binary16, binary32, binary64, binary128, `x86_fp80`, and `ppc_fp128` `nofpclass` on functions and supported calls. `nnan`, `ninf`, and `nsz` on supported formats for `fneg`, `fadd`, `fsub`, `fmul`, `fdiv`, `frem`, `fcmp`, `fpext`, `fptrunc`, constrained integer-to-float casts, and constrained rounding that returns floating-point values. |
| Integer/float casts | Scalar and vector `sitofp`, `uitofp` (including `nneg`), `fptosi` and `fptoui` between supported integer widths and bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, or `ppc_fp128` |
| Saturating float-to-integer | Scalar and vector `llvm.fptosi.sat` and `llvm.fptoui.sat` from bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, or `ppc_fp128` to supported integer widths |
| Arithmetic | `add`, `sub`, `mul`, `udiv`, `sdiv`, `urem`, `srem` |
| Bits | `and`, `or` (including `disjoint`), `xor`, `shl`, `lshr`, `ashr` |
| Comparison | All ten integer `icmp` predicates, pointer equality and virtual-pointer ordering, `samesign` for integer and pointer comparisons, and all sixteen `fcmp` predicates for scalar or vector binary16, binary32, and binary64 values |
| Conversion | `trunc`, `zext`, `sext`; `trunc nsw/nuw` and `zext nneg`; integer/floating-bit scalar/vector `bitcast` with equal total bit width |
| Values | SSA, integer/null/zero/undef/poison constants, literal aggregates and vectors, vector splats, byte strings, fixed-vector constant extraction and insertion, `freeze`, `select` |
| Vectors | Fixed and [scalable vectors with an exact entry scale](#scalable-vectors-with-an-exact-entry-scale), up to 16 actual lanes. Elementwise arithmetic, comparisons, conversions, `select`, `extractelement`, `insertelement`, and constant `shufflevector`. |
| Pointer vectors | Internal fixed default-space pointer vectors; lane operations, equality, selects/phis, memory, GEPs and finite indirect dispatch after extraction |
| Control | Blocks, conditional/unconditional `br`, `switch`, function-local `blockaddress`/`indirectbr`, `callbr` for supported `asm goto` templates, parallel `phi`, `ret`, `unreachable` |
| Functions | Closed calls with matching LLVM signatures, bounded recursion, and same-depth `musttail` transfers. Supports typed arguments and results, void returns, register-preserving conventions, and explicit x86-64 conventions. |
| Inline assembly | Register-only x86-64 and AArch64 templates through `call`, `invoke`, and `callbr`, with tied and independent integer outputs |
| Indirect calls | Signature/CC-checked dispatch over a bounded, closed set of address-taken definitions and supported library declarations; parameters, returns, selects, phis and pointer memory |
| Exceptions | Itanium C++ `invoke`, `landingpad`, and `resume` with cleanup, typed catches, catch-all, filters, rethrow, `std::exception_ptr` ownership, and exception-object destruction |
| Variadic calls | Closed-module direct and indirect dispatch with an explicit variadic call signature. Supports `va_start`, `va_arg`, `va_copy`, and `va_end` for target-neutral IR, x86-64 System V on Linux, macOS and FreeBSD, Windows x64 and ARM64, Linux AArch64, Arm AAPCS32, Lanai, m68k, MIPS and PowerPC32 ELF, Linux PowerPC64 including big endian, Linux s390x, SPARC ELF, Linux RV64, Apple arm64, Linux i386, Windows x86, wasm32 and wasm64, RV32 ELF, LoongArch ELF, and Hexagon ELF |
| Function tables | Constant/mutable function-pointer tables and globals, copied callbacks, global/data-pointer identity separation, guarded side effects |
| Aliases | Defined function/data aliases, including `weak`, `linkonce` and ODR aliases, alias chains, interior data GEP aliases, aliased entries and constructors; shared storage/code identity |
| ELF ifuncs | Load-time resolution of closed indirect functions before constructors, with resolved addresses in calls, aliases, tables, and entry symbols |
| Definition linkage | Retained `weak`, `linkonce`, `weak_odr` and `linkonce_odr` functions and globals, and zero-initialized `common` globals |
| Weak references | Unresolved `extern_weak` function and data addresses resolve to null in the closed module. Calls and memory accesses through them use the ordinary runtime diagnostics. |
| COMDATs | Retained `any`, `nodeduplicate`, `largest`, `samesize` and `exactmatch` groups, including associated constructors and named, implicit and quoted group keys |
| Callback metadata | `!callees` restricts compatible targets, deduplicating aliases; executed violations produce an invalid-call diagnostic |
| Constructors | Priority-ordered `llvm.global_ctors`; recognized immutable ELF/Mach-O initializer-section cells/arrays; initialization before entry on every shape |
| Module cleanup | Descending-priority `llvm.global_dtors`, immutable ELF `.fini_array[.N]` and Mach-O finalizer cells/arrays; cleanup after the entry result is captured |
| C/C++ exit callbacks | Bounded `__cxa_atexit`, `__cxa_finalize`, `atexit`; reverse registration order, DSO filtering, repeated/reentrant finalization and callbacks registered during cleanup |
| Thread cleanup | `__cxa_thread_atexit`/`__cxa_thread_atexit_impl`; reverse registration order before ordinary exit callbacks and module destructors, using the current shape's TLS instance |
| Aggregates | Nested structures/arrays; `insertvalue`/`extractvalue`; aggregate load/store; flattened results |
| Aggregate ABI | `sret(T)` result buffers, `byval(T)` private copies, `byref(T)` caller storage, and `inalloca(T)` and `preallocated(T)` outgoing argument slots, with direct/indirect ABI matching and flattened entry adapters |
| Memory | Constant entry-block `alloca`, bounded variable-count and non-entry allocas, zero-byte allocations, ordinary `load`/`store`, dynamic byte addressing, aliasing, pointer `select`/`phi`, caller memory passed to callees |
| C++ initialization | Direct/finite-indirect `__cxa_guard_acquire/release/abort` for aligned 8-byte guards in the closed single-thread model |
| C++ allocation | Itanium 64-bit scalar/array `new` and `delete`, sized and aligned forms, zero-size nonnull storage, matching size/alignment/family checks |
| Nothrow/placement | Nothrow scalar/array and aligned operators with bounded null failure; imported non-allocating placement new/delete; readonly `std::nothrow` tag |
| Heap storage | Standard `malloc`, `calloc`, `realloc`, `free`; bounded fresh allocations that survive internal returns, copied pointer payloads and checked frees |
| Atomic memory | Scalar atomic load/store and exchange, fixed-vector atomic load/store, integer/pointer `cmpxchg`, integer RMW, floating scalar and fixed-vector RMW, and fences in the closed single-thread-per-shape model |
| Stack scopes | `llvm.stacksave.p0`/`stackrestore.p0`, nested scopes, token `select`/`phi` and pointer-memory round trips within one invocation |
| Addressing | Scalar/vector `getelementptr`, data-layout index widths on 64-bit pointers, named/packed structs, array indices, LLVM ABI size/padding, `inbounds`, `nuw`, `nusw`, and constant GEP expressions with `inrange` use promises |
| Immutable globals | Defined constant integers, nested arrays/structures, byte strings and zero initializers; checked writes |
| Mutable globals | Defined integer, aggregate and pointer storage; ordered writes shared across calls/loops in one fresh module instance |
| Thread-local storage | Defined TLS globals, including integer/aggregate/pointer initializers; `llvm.threadlocal.address.p0`; one fresh instance per shape |
| Virtual pointers (opt-in) | Pointer/integer casts, numeric comparisons, data-layout byte order, and scalar or vector index-width `llvm.ptrmask` with allocation provenance |
| Pointer memory | Typed pointer load/store, pointer fields/arrays, nulls, global relocations (including cyclic graphs), full copies through `memcpy`/`memmove`, internal pointer returns |
| Intrinsics | `llvm.smin/smax/umin/umax`, `ctpop`, `ctlz`, `cttz`, `abs`, `fshl`, `fshr`, `clmul`, and `bitreverse`. `bswap` supports positive multiples of 16 bits through i128. |
| Three-way comparisons | Scalar, fixed-vector, and scalable-vector `llvm.scmp` and `llvm.ucmp` with independently chosen result widths i2–i128, exact -1/0/1 results, and per-lane poison |
| Integer vector intrinsics | Fixed and scalable forms of the supported elementwise bit/min/max, overflow and saturation intrinsics and `llvm.vector.reduce.{add,mul,and,or,xor,smin,smax,umin,umax}`. |
| Partial reductions | Fixed and scalable `llvm.vector.partial.reduce.add` for i1–i128 and `llvm.vector.partial.reduce.fadd` for bfloat, binary16, binary32, binary64, `x86_fp80`, and binary128. The older experimental integer spelling also works. |
| Vector structure | Fixed and scalable `llvm.vector.reverse`, `splice`, `splice.left`, `splice.right`, `insert`, `extract`, and interleave/deinterleave factors 2–8 for integer, default-space pointer, bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128` lanes. Integer `llvm.stepvector` and `llvm.get.active.lane.mask`. |
| Loop dependence masks | Fixed and scalable `llvm.loop.dependence.raw.mask` and `llvm.loop.dependence.war.mask` with integer addresses or virtual pointers, constant byte strides, and address wrapping checks. |
| Vector scale and chunk lengths | `llvm.vscale` with a provable exact scale. `llvm.experimental.get.vector.length` for unsigned i1–i128 counts and factors 1–16, including scalable queries with an exact scale or a count guaranteed to fit the minimum capacity. |
| Vector search | Fixed and scalable integer `llvm.experimental.cttz.elts` and `llvm.vp.cttz.elts`, masked integer `llvm.experimental.vector.match` with a fixed lookup vector, and `llvm.experimental.vector.extract.last.active` for integer, pointer, bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128` lanes. |
| Matrices | Fixed integer, bfloat, binary16, binary32, binary64, `x86_fp80`, and binary128 transpose, multiplication, and column-major load/store with volatile flags, checked shapes, padded columns, runtime strides, and per-output poison. `ppc_fp128` supports transposition and column-major memory. |
| Vector predication | Fixed and scalable integer `llvm.vp.*` arithmetic, bit operations, min/max, saturation, conversions, comparisons and reductions. Fixed and scalable binary16/binary32/binary64 arithmetic, fused multiply-add, square root, signs, comparison, classification, min/max, casts, integral rounding, selection and reductions. Integer and pointer selection, pointer comparisons and opt-in pointer casts also support scalable shapes. |
| Runtime termination | `llvm.trap`, `llvm.ubsantrap` with constant i8 code, and standard direct/indirect `abort()`; shape-local termination crosses call frames and constructors |
| Pointer/SSA identities | `llvm.launder.invariant.group.p0`, `llvm.strip.invariant.group.p0`, and `llvm.ssa.copy` for supported scalars, vectors, and aggregates |
| Annotations | Scalar i1–i128 `llvm.annotation.iW.p0`, default-space `llvm.ptr.annotation.p0.p0` and `llvm.var.annotation.p0.p0`; identity values and inert local markers |
| Inert hints | `llvm.prefetch.p0` with validated constant hints; `llvm.donothing`; `llvm.sideeffect` retains optimizer-visible loop effects; single-value `llvm.fake.use` liveness hints |
| Linker relocations | LLVM 22 `llvm.reloc.none` records requested linker symbols in the manifest |
| Constant queries | `llvm.is.constant` for supported integer, pointer, floating bit, fixed-vector and aggregate operands; manifest IR constants are classified before circuit lowering |
| Check controls | `llvm.allow.runtime.check` and `llvm.allow.ubsan.check` enable checks; `llvm.experimental.widenable.condition` chooses the default true value |
| Optimizer hints | Integer `llvm.expect`/`expect.with.probability`; guarded boolean `llvm.assume` |
| Alias-scope declarations | `llvm.experimental.noalias.scope.decl`; verified single-scope/domain metadata, declaration dominance checks and conservative execution |
| Assume bundles | `nonnull`, `noundef`, constant `align` (with optional constant offset), `dereferenceable` and `dereferenceable_or_null` |
| Checked arithmetic | All six `llvm.[su]{add,sub,mul}.with.overflow` intrinsics at supported widths, returning `{integer,i1}` |
| Fixed point | Scalar, fixed-vector, and scalable-vector `llvm.[su]{mul,div}.fix` and `.fix.sat` with constant i32 scales, widened circuits, and explicit overflow and divide-by-zero faults |
| Saturation | `llvm.[su]{add,sub,shl}.sat` at supported scalar widths, including poison for oversized shift amounts |
| Bulk memory | `llvm.memcpy`, `memmove`, `memset`, `memcpy.inline`, and `memset.inline` in the default address space with i1–i128 byte counts and volatile flags |
| Pattern fills | `llvm.experimental.memset.pattern` for supported integer, floating, pointer, fixed-vector, and aggregate payloads in default-space storage, with i1–i128 element counts and volatile flags |
| Atomic bulk memory | Element-wise unordered atomic `memcpy`, `memmove`, and `memset` with power-of-two element sizes, explicit alignment, and positive i1–i128 byte counts |
| Masked memory | `llvm.masked.load/store` and `expandload/compressstore` for 1–16 lanes of i8/i16/i32/i64/i128, pointers, bfloat, binary16, binary32, binary64, binary128, and `ppc_fp128` with no scalar allocation padding. `x86_fp80` uses ten-byte packed lanes. |
| Indexed memory | `llvm.masked.gather/scatter` for 1–16 lanes of i1–i128, default-space pointers, bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128`. Guarded scalar accesses support odd integer widths and padded scalar stride. |
| Fault-only-first loads | `llvm.vp.load.ff` for fixed and scalable contiguous vectors. Returns the loaded vector and the length reached before an unreadable enabled lane. |
| Histograms | Fixed and scalable masked `llvm.experimental.vector.histogram.add`, `uadd.sat`, `umax`, and `umin` with scalar i1–i128 counters and duplicate-bucket updates. |
| Strided VP memory | `llvm.experimental.vp.strided.load/store` for fixed and scalable integer, default-space pointer, bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128` vectors. Signed runtime byte strides, negative traversal, broadcasts and overlapping stores. |
| Vector compaction | `llvm.experimental.vector.compress` for fixed and scalable integer, pointer, bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128` vectors. Lane-ordered packing with passthrough suffixes. |
| Experimental VP lane operations | `llvm.experimental.vp.splat`, `reverse`, and `splice` for fixed and scalable integer, default-space pointer, bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128` vectors. |
| Object bounds | `llvm.objectsize.i32.p0`/`i64.p0`; static min/max and unknown sentinels; dynamic allocation extents and offsets |
| Fortified memory | Standard `__memcpy_chk`, `__memmove_chk`, `__memset_chk` declarations with `ccc` and pointer-width `size_t` |
| Fortified strings | Standard `__strcpy_chk`, `__stpcpy_chk`, `__strncpy_chk`, `__stpncpy_chk`, `__strcat_chk`, `__strncat_chk`; checked destination sizes and guarded writes |
| Byte library | Standard `memcpy/memmove/memset`, `memcmp/bcmp`, `memchr/memrchr/memmem`, `strlen/strnlen`, `strcmp/strncmp`, `strchr/strrchr/strchrnul/strstr`, `strspn/strcspn/strpbrk`, `strcpy/stpcpy/strncpy/stpncpy`, `strcat/strncat` declarations with bounded glyph-memory operations, `ccc`, and pointer-width `size_t` |
| Lifetimes | `llvm.lifetime.start/end.p0` for proven local alloca bases, including bounded variable counts and non-entry allocations; whole-object sizes |
| Immutable regions | `llvm.invariant.start/end.p0`; constant sizes or `-1`, opaque direct-use descriptors and matching end validation |
| Attributes | Integer parameter/return `range`, `noundef`; pointer parameter/return `nonnull`, `align`, `dereferenceable`, `dereferenceable_or_null` |
| Result metadata | Integer load/direct/indirect call `!range` unions; pointer load `!nonnull`, `!align`, `!dereferenceable`, `!dereferenceable_or_null`; load `!noundef` |
| Optimization | Optional LLVM SROA, instruction combining and CFG simplification; circuit folding/sharing always enabled |

`llvm.experimental.vector.histogram.*` updates integer counters at
1–16 actual pointer lanes. Each active occurrence applies the update once,
including repeated pointers to the same bucket. `add` wraps at the counter
width, `uadd.sat` clamps at the unsigned maximum, and `umax` and `umin`
compare the current counter and the scalar operand as unsigned integers.
Inactive lanes leave their pointer and memory unobserved. Counter widths
are i1–i128, including sub-byte and padded scalar integers. Accesses use scalar
ABI alignment and preserve the bytes outside each counter's store span.

Active counter ranges must be identical or disjoint. If a data layout permits
partially overlapping distinct counters, an executed overlap reports
`unsupported_histogram_overlap` before any update. Poison masks report
`unsupported_poison_mask` and suppress updates. Executed invalid/poison
pointers, alignment and bounds violations report `invalid_memory`; stores to
immutable globals report `readonly_memory`. Poison counter values and poison
increments taint only updated buckets. Call-site `noundef` promises still apply
even when every mask lane is false.

Histogram updates retain authority from their counter value and increment,
without borrowing authority from storage addresses or other buckets. Numeric
pointer-byte updates require virtual-pointer mode. Expansion charges three
lowered operations per lane, and manifests list retained overloads in
`histogram_intrinsics`. This implements the identical/disjoint-counter profile
of LLVM's [histogram intrinsics](https://releases.llvm.org/22.1.0/docs/LangRef.html#llvm-experimental-vector-histogram-intrinsic).
The optional LLVM 20 optimization pipeline is bypassed for modules using these
intrinsics: its alias analysis can miss writes through the pointer vector and
incorrectly reuse a value loaded before an update. Manifests record
`optimization_skipped: {"reason":"histogram-memory-effects"}`. Circuit folding
and sharing remain enabled.

`histograms.ll` demonstrates duplicate buckets and three-bit wrapping;
`histogram-addresses.ll` advances a stored pointer within its allocation.
`histograms.c` is an independent scalar C reference, compiled normally by Clang
and checked against both the intrinsic and the font behavior:

~~~sh
python languages/llvm/run.py languages/llvm/fonts/histogram_counts.ttf 7 11 13 17 1 1 3 1 5 1 0 1 1
# 7 21 13 22
python languages/llvm/run.py languages/llvm/fonts/histogram_pointer_bytes.ttf 42 19 1 0
# 19
~~~

Matrices use i1–i128, bfloat, binary16, binary32, binary64, `x86_fp80`, or
binary128 elements in fixed vectors.
`llvm.matrix.transpose` permutes an R×C input into C×R order;
`llvm.matrix.multiply` multiplies R×K by K×C and returns R×C elements.
All three vectors must fit the 16-lane limit. Dimensions must be positive
constant i32 values matching the vector lengths, checked before optional
optimization.

Lanes follow LLVM's column-major convention: a 2×3 input is
`[a00,a10,a01,a11,a02,a12]`; its transpose is
`[a00,a01,a02,a10,a11,a12]`. Integer products and sums wrap at the element
width. Floating products and sums round separately to nearest with ties to
even, using the static denormal modes. Each dot product starts with its first
product and adds later products in increasing inner-dimension order.
Each output depends only on its contributing input row and column; poison in
another row/column does not taint it. Poison terms still propagate when a
numeric factor is zero. Transposition preserves each lane's exact bits, poison,
and virtual pointer authority. Multiplication retains authority only from the
factors that contribute to each output. Reinterpreting pointer bytes still
requires virtual-pointer mode.

`llvm.matrix.column.major.load` and `llvm.matrix.column.major.store` support
i1–i128, bfloat, binary16, binary32, binary64, `x86_fp80`, and binary128 with either constant volatile flag
in the default pointer address space. Floating memory preserves the
stored payload bits. These intrinsics read/write packed vectors of R rows, with
each column starting `stride` scalar allocation units from the preceding column. This
distinction matters for padded scalar types. An i24 scalar occupies four
allocation bytes and contributes three stored bytes to its column. Eight i3
rows occupy three packed bytes, and column strides count one byte per scalar
allocation unit. The `x87-matrix.ll` example uses a 16-byte scalar allocation
stride and ten stored bytes per row. Stores preserve the gaps between columns. Alignment defaults
to the scalar element's ABI alignment. An explicit pointer `align` promise
applies to the base, with weaker derived alignment for subsequent columns.

Strides may be constant or runtime integers through i128 and must be at least
R when interpreted as unsigned. The column index multiplication wraps at the
stride width. LLVM GEP then sign-extends or truncates that index to the
pointer index width before scaling by the element allocation size. This follows LLVM's
[matrix lowering implementation](https://github.com/llvm/llvm-project/blob/llvmorg-20.1.8/llvm/lib/Transforms/Scalar/LowerMatrixIntrinsics.cpp),
including runtime strides, despite the LLVM 20 LangRef's constant-stride
wording. Invalid constant strides are rejected before optimization; executed
runtime strides below R and poison stride/volatile/dimension controls report
`undefined_behavior` and suppress the access. Invalid/poison pointers and
alignment/bounds violations report `invalid_memory`. Stores validate every
column before writing. Writes to immutable globals report `readonly_memory`.
Payload poison remains local to its lane.
Loaded pointer bytes retain only their stored authority, with no authority
from the storage address or other lanes.

Scalar product/add expansion counts toward `max_lowered_instructions`, and
matrix memory charges one lowered operation per element. Ordinary gate limits
apply. Supporting i128 does not promise that a large
dynamic i128 matrix product fits the circuit budget. Used overloads appear in
`matrix_intrinsics`. See LLVM's [matrix intrinsic specification](https://releases.llvm.org/20.1.0/docs/LangRef.html#matrix-intrinsics)
and Clang's [matrix type extension](https://clang.llvm.org/docs/MatrixTypes.html).
`floating-matrix.ll` stores and reloads a binary32 matrix with a runtime column
stride, transposes it, and multiplies the transpose by a fixed column vector.
It returns both the transpose and the product as integer bit patterns.
The `half-matrix.ll` demo also returns the backing storage, so the untouched
padding between columns is visible. Its multiplication shows a halfway sum
rounding to even and an intermediate product overflowing to infinity in binary16.

`matrices.c` exercises actual Clang matrix multiplication and transpose at
`-fenable-matrix`; frontend fixtures retain the intrinsics using
`-Xclang -disable-llvm-passes`. Fourteen paired text/bitcode examples include
rectangular results, composed frontend expressions, poison isolation and
virtual pointer-byte transport. `matrix-memory.c` adds Clang's column-major
load/store builtins, including a load/transpose/store pipeline:

~~~sh
python languages/llvm/run.py languages/llvm/fonts/matrix_transpose.ttf 1 2 3 4 5 6
# 1 3 5 2 4 6
python languages/llvm/run.py languages/llvm/fonts/clang_matrix_chain.ttf 1 2 3 4 5 6
# 10001
python languages/llvm/run.py languages/llvm/fonts/matrix_pointer_bytes.ttf 42
# 42
python languages/llvm/run.py languages/llvm/fonts/clang_matrix_padded_load.ttf 1 2 3 4 5 6 1
# 230
python languages/llvm/run.py languages/llvm/fonts/clang_matrix_memory_pipeline.ttf 1 2 3 4 5 6
# 1286
~~~

`llvm.is.constant` returns a scalar i1 describing whether its operand is a
manifest constant in the LLVM IR being lowered. Literal integers, nulls, zero
initializers, and aggregates, vectors and byte strings built entirely from
manifest constants return true. LLVM 20 treats `undef` and `poison` as manifest.
LLVM 21 and later return false for these values, including when nested in
aggregates and vectors. Global, function and block
addresses, and supported constant expressions referring to those addresses, return false.
An `@` byte inside a string or quoted type name is not an address reference.
Quoted overload names for named aggregate types are supported.

Remaining SSA arguments and instructions return false, even when Boolean
circuit folding happens to know their bits. Internal calls receiving literal
arguments do not specialize parameter queries. The optional LLVM passes can
first replace an expression with a literal, changing its query result: a query
on `xor %x,%x` is false without normalization and can become true after folding
to zero. This is LLVM's [optimization-dependent constant query](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-is-constant-intrinsic).
It never uses runtime inputs or synthetic virtual allocation addresses to
decide constantness.

Query results carry no operand poison or pointer authority. A literal `poison`
can therefore be queried without poisoning the Boolean result. Retained
call-site `noundef` and result contracts still apply when executed; ordinary
LLVM optimization may refine undefined behavior and remove a call and its
contracts. Operand types and references obey the existing closed-module
profile before optimization: i1–i128, default-space pointers, binary32/binary64
bit payloads, bounded fixed vectors and aggregates; other floating formats,
unsupported address spaces and unbound external references remain rejected. Manifests list retained overloads in
`constant_query_intrinsics` with `constant_query_model: "manifest-ir-constants"`.

`llvm.sideeffect()` emits no data operation, while keeping its optimizer-visible
side effect in LLVM IR. This allows bounded execution of loops containing the
marker, including loops that otherwise have no visible work. It does not
provide host I/O or synchronization. Block budgets still apply: a selected
infinite loop reports `block_steps`; an inactive path does not run it. Used
markers appear in `passthrough_intrinsics`, alongside existing inert hints.
See LLVM's [side-effect marker](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-sideeffect-intrinsic).

`constant-queries.ll` demonstrates integer/pointer/vector queries, normalization
and finite/infinite marked loops. `constant-queries.c` exercises Clang's
`__builtin_constant_p`; its checked-in IR uses `-O1 -Xclang -disable-llvm-passes`
to retain frontend queries. Native tests execute actual LLVM intrinsics and
Clang C, while native infinite paths are never executed.

~~~sh
python languages/llvm/run.py languages/llvm/fonts/constant_flags.ttf 42
# 31: runtime value XOR compile-time query flags 53.
python languages/llvm/run.py languages/llvm/fonts/clang_constant_dispatch.ttf 5
# 8
python languages/llvm/run.py languages/llvm/fonts/sideeffect_spin.ttf 1
# ExecutionBoundExceeded: block_steps
~~~

LLVM 22's `llvm.reloc.none` requests a symbol reference at native link time.
The font compiler records the retained requests in `linker_relocation_symbols`
as LLVM metadata strings without the surrounding quotes. Shaping emits no
operations for these requests and uses the runtime definitions in the input IR.
[LLVM no-op relocation](https://releases.llvm.org/22.1.0/docs/LangRef.html#llvm-reloc-none-intrinsic)

`llvm.fake.use(...)` accepts exactly one value through its `void (...)`
declaration. LLVM uses the variadic spelling to accept different operand types
in direct calls to this intrinsic.
Integer i1–i128 values, default-space pointers, binary32/binary64 bit payloads,
bounded vectors and aggregates follow the usual operand limits, checked
before normalization.
Constant operands are accepted as well, including values left by folding.
Other floating formats and unbound external references are rejected.
The single-operand rule is checked explicitly because LLVM 20's verifier also
accepts empty and multi-operand calls despite the documented restriction.

The [fake-use intrinsic](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-fake-use-intrinsic)
keeps a value live through LLVM optimization and emits no data operation in the
font. It does not load or store pointer memory, grant pointer authority, or
consume operand poison. Partially poison aggregates and unused overflowing
results can be hinted without poisoning the function result. Explicit call-site
contracts still apply, and actual loads or other executed instructions keep
their own checks. Marked loops retain the block-step budget. Used hints appear
in `passthrough_intrinsics`; debug records and debugger state are not exposed
through the font runtime.

`fake-use.ll` demonstrates aggregate poison, out-of-range pointers used only as
hints, and a guarded `noundef` failure. `fake-use.c` and its paired
`clang-fake-use.ll`/`.bc` demonstrate actual Clang
`-O1 -fextend-variable-liveness` output with scalar and selected local-pointer
hints. Compile the C file without `-g` to avoid unnecessary frontend debug
metadata; the liveness intrinsics are still emitted.

~~~sh
python languages/llvm/build.py languages/llvm/examples/clang-fake-use.bc \
  --function live_pointer --optimize -o /tmp/live.ttf
python languages/llvm/run.py /tmp/live.ttf 42 1
# 49
python languages/llvm/run.py languages/llvm/fonts/fake_use_aggregate.ttf 42
# 51
~~~

Integer and pointer annotations return their first operand unchanged;
local-variable annotations emit no data operation. The supported LLVM 20 forms
are `llvm.annotation.iW.p0(iW,ptr,ptr,i32)` for scalar i1–i128, and
`llvm.ptr.annotation.p0.p0(ptr,ptr,ptr,i32,ptr)` /
`llvm.var.annotation.p0.p0(ptr,ptr,ptr,i32,ptr)`. The last pointer carries
optional annotation arguments, including Clang's constant argument structures.
These signatures follow the pinned
[LLVM 20 intrinsic definitions](https://github.com/llvm/llvm-project/blob/llvmorg-20.1.8/llvm/include/llvm/IR/Intrinsics.td#L1350);
the LangRef synopsis omits some overload suffixes and the fifth pointer.

The [annotation semantics](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-annotation-intrinsic)
allow identity lowering without interpreting tag strings. Only the first
integer/pointer operand contributes result poison and allocation authority.
Auxiliary tag/file/line/argument poison is ignored unless a retained explicit
contract makes it observable. A local marker ignores all operand poison in the
absence of such contracts. Pointer annotations preserve callback identities,
object/offset facts and typed pointer payloads. Integer pointer addresses keep
their existing authority in virtual mode; auxiliary addresses cannot grant it.
Actual operations used to produce arguments retain their own checks.

Retained call-site `noundef` and result range promises remain effective when
executed, including guarded calls. LLVM 20's intrinsic upgrader can reset
annotation declaration attributes such as `noundef` and return `range` while
parsing, refining undefined source behavior even without optional passes.
The compiler checks contracts that survive canonicalization; optional LLVM
normalization may refine undefined behavior further. Floating point, vector
annotation overloads, non-default address spaces and unsupported ABI forms
remain rejected before optional normalization.

Annotation operands follow the usual closed-module and resource profile:
referenced globals must be defined and their strings/argument structures count
toward the memory budget. A tag in `section "llvm.metadata"` is ordinary bounded
immutable storage here. Annotation lowering does not dereference those strings,
export debugger state or invoke a custom annotation consumer. Used operations
appear in `annotation_intrinsics` with
`annotation_model: "identity-and-local-marker-v1"`.

For modules combining annotations with typed pointer storage in opaque mode,
the optional LLVM pass pipeline is bypassed with
`optimization_skipped.reason: "annotation-pointer-payloads"`. LLVM can otherwise
scalarize a pointer copy into an unsupported integer view. Virtual mode retains
normalization and its numeric byte representation. Pointer-free annotation
examples still normalize in opaque mode.

`annotations.ll` demonstrates integers, callbacks and annotated pointer-buffer
copies. `annotations.c` exercises actual `__builtin_annotation`, local-variable
and struct-field `annotate` attributes, including a non-null extra-argument
structure. Its checked-in Clang IR uses `-O1 -Xclang -disable-llvm-passes` to
retain frontend annotations. The Clang demos reserve 128 memory bytes for tag
strings, source paths and local storage.

~~~sh
python languages/llvm/build.py languages/llvm/examples/clang-annotations.bc \
  --function annotated_field --max-memory-bytes 128 --optimize -o /tmp/annotated.ttf
python languages/llvm/run.py /tmp/annotated.ttf 42
# 49
python languages/llvm/run.py languages/llvm/fonts/annotation_callback.ttf 42 0
# 127
~~~

`llvm.experimental.noalias.scope.decl(metadata)` accepts LLVM's single-scope
list, with a scope identity and domain. String identities, self-references,
optional descriptions, distinct nodes and LLVM byte escapes are supported.
LLVM verifies the scope/domain structure; the compiler resolves declaration
operands from module-level metadata slots rather than assuming that a printed
instruction has the same numbering. This also works alongside `!callees`,
loop metadata, separate helper domains and uncompiled functions.

The compiler additionally checks declaration dominance before optional
normalization. Two declarations of the same scope in one block are rejected,
including unreachable blocks. Declarations in different reachable blocks must
not dominate one another; switch and indirect-branch successors are included.
Separate distinct scope-list nodes do not create separate scopes when they
reference the same scope node. Exclusive branch declarations are allowed, as
is one static declaration executed on successive loop iterations. LLVM 20's
own dominance verification is optional, so the compiler performs this check
for the supported graph. See LLVM's
[scope-declaration specification](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-experimental-noalias-scope-decl-intrinsic)
and [scoped alias metadata](https://releases.llvm.org/20.1.0/docs/LangRef.html#noalias-and-alias-scope-metadata).

The declaration emits no glyph data operation and does not read memory,
transfer pointer authority or suppress ordinary memory checks. Scope metadata
is compile-time data and does not consume the byte-RAM budget. Font memory
lowering does not exploit `!alias.scope`/`!noalias` promises, so bounded unrolling
cannot spread a scope's disjointness across iterations. In `scope_shift`, the
read and write are disjoint within an iteration while the next iteration reads
the previous write; both native LLVM and the font return `x + 2` modulo i32.

Optional LLVM passes can use valid alias promises and can remove unused
scope declarations before circuit lowering. Actual violations of those
promises remain LLVM undefined behavior; the font does not provide a runtime
alias-promise sanitizer. Selected infinite loops still report `block_steps`,
and executed memory faults retain their usual diagnostics. Metadata strings,
value-as-metadata arguments, empty/multi-scope lists, malformed graphs, wrong
signatures, bundles and indirect intrinsic calls remain rejected.

Manifests record `noalias_scope_model: "conservative-noop-v1"` and counts in
`noalias_scope_declarations`, `noalias_scopes` and `noalias_domains`. These are
static retained declarations and unique metadata nodes in the compiled closure,
not dynamic loop executions. Uncompiled functions and removed declarations
are excluded; the fields are absent when no declarations remain.

`noalias-scopes.ll` demonstrates per-iteration scopes, exclusive branches and
callbacks constrained by `!callees`. `noalias-scopes.c` exercises actual Clang
`always_inline` helpers with `restrict` pointers. Its checked-in `-O0` IR keeps
the inliner-generated declarations; ordinary `-O1` can fold them away. The raw
loop uses a four-block budget, and the Clang demos use ten blocks and 128 memory
bytes for their inlined local storage.

~~~sh
python languages/llvm/build.py languages/llvm/examples/clang-noalias-scopes.bc \
  --function scoped_inline --max-steps 10 --max-memory-bytes 128 --optimize \
  -o /tmp/scoped.ttf
python languages/llvm/run.py /tmp/scoped.ttf 42
# 44
python languages/llvm/run.py languages/llvm/fonts/scope_branch.ttf 42 0
# 127
~~~

Binary32 `float` and binary64 `double` values can flow internally through
bitcasts, constants, selects/phis, freeze, fixed vectors, aggregates, calls and
ordinary typed memory. For the default integer entry ABI, wrap a floating
operation with `bitcast i32 ... to float` / `bitcast float ...
to i32`, or the corresponding i64/double pair. This preserves the existing
register ABI and represents every payload, including signaling NaNs, exactly.
Float constants are decoded using an LLVM constant-folded integer bitcast,
without converting through a host-language float.

For scalar and vector binary16, binary32, and binary64 values,
`llvm.fabs` clears the sign bit,
`llvm.copysign` copies it from the corresponding lane of the second operand,
and `fneg` toggles it. These operations preserve NaN payloads and signaling/quiet
bits. `llvm.is.fpclass` accepts a constant i32 mask from 0 through 1023 and
returns one i1 per input lane, based on which of the ten IEEE classes match.
Classification observes subnormals even when a function declares a flushing
denormal mode. These operations do not depend on
rounding modes or raise floating exceptions; see LLVM's
[bit-representation rules](https://releases.llvm.org/20.1.0/docs/LangRef.html#behavior-of-floating-point-nan-values)
and [class-test specification](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-is-fpclass-intrinsic).

Poison propagates independently per lane in sign operations and class tests,
including a zero class mask. Freeze can select a defined bit payload. Inactive
values retain ordinary select/phi behavior. The compiler enforces retained
call-site `noundef`. LLVM 20 resets these intrinsics' declaration attributes
while parsing. In virtual pointer mode, bitcasts and typed floating storage
preserve allocation origins.
Sign operations retain only the magnitude operand's authority; classification
results and copysign's sign operand cannot donate authority. Opaque pointer
storage still cannot be reinterpreted as numeric floating bits.

The LLVM 20 and 22 readers accept LLVM 23 floating-point literals through
the text importer. `f0x` spells an exact bit pattern, `0x1.0p-24` spells a
hexadecimal number, and signed forms such as `+inf`, `-qnan`, and
`-snan(0x21)` spell infinities and NaNs. Decimal and hexadecimal numbers
round directly to the operand's format with ties to even. The importer
preserves signed zeros and NaN payloads according to that format's LLVM
semantics. `floating-literals.ll` and its LLVM 23.1.7 bitcode exercise
literal operands, a global initializer, and a vector splat in the same
program. `extended-floating-literals.ll` and its bitcode show exact payloads
through memory, bitcasts, select, and closed calls for `bfloat`, `x86_fp80`,
`fp128`, and `ppc_fp128`. These formats also support scalar and vector
`fneg`, `llvm.fabs`, and `llvm.copysign`. The PowerPC double-double layout
stores its leading double before its trailing double on both byte orders.
Sign changes flip both components while keeping their magnitudes. [LLVM 23 floating-point literal changes](https://releases.llvm.org/23.1.0/docs/ReleaseNotes.html#changes-to-the-llvm-ir)

`ppc-double-lanes.ll` exercises lane reversal, compaction, last-active
selection, and column-major memory with both components preserved.
Masked and VP memory also preserve both components of each enabled lane.

`fcmp` implements all sixteen predicates for scalar and vector binary16,
bfloat, binary32, binary64, binary128, `x86_fp80`, and `ppc_fp128` values.
Both signs of zero compare equal. Quiet and signaling NaNs make a pair
unordered, and each vector lane has its own result and poison. The constant
predicates `true` and `false` return their corresponding bits and also honor
attached `nnan` and `ninf` contracts.
Comparisons respect the function's static input denormal mode. IEEE mode retains
subnormals, while `preserve-sign` and `positive-zero` compare them as zero.
The `half-sign-class-compare.ll` demo exercises the three sign operations,
comparison and classification through a typed binary16 entry.
See the [LLVM comparison specification](https://releases.llvm.org/23.1.0/docs/LangRef.html#fcmp-instruction).

`ppc-double-compare.ll` exercises PowerPC double-double comparisons and
classification. Comparisons follow APFloat and inspect the low components
when the high components are ordered and compare equal. Classification takes
NaN, infinity, zero, and sign from the high component. For a finite nonzero
high component, a subnormal component or a low component that changes the
nearest-even binary64 sum makes the pair subnormal. Constrained comparisons
and fixed and scalable VP comparisons and classification use the same rules.
[LLVM APFloat implementation](https://llvm.org/doxygen/APFloat_8cpp_source.html)

`ppc-double-convert.ll` exercises precision casts between `ppc_fp128` and
smaller floating-point types. Extensions from binary64 and narrower formats
store the converted value in the high component. Extensions from `x86_fp80`
also store an exact residual when the value fits the double-double range and
the binary64 subnormal grid. Narrowing uses the high component, matching
LLVM 23 constant folding. Constrained and VP casts use the same layout.
[LLVM APFloat conversion implementation](https://llvm.org/doxygen/APFloat_8cpp_source.html)

`x87-numeric.ll` and its LLVM 23 bitcode exercise `x86_fp80` comparison,
classification, and canonicalization through integer bit carriers. A pseudo-denormal
compares equal to its corresponding normal encoding and is classified as normal.
Classification uses LLVM's APFloat rules for unsupported encodings. Comparisons
treat them as unordered, constrained comparisons report invalid when enabled,
and canonicalization emits the x87 indefinite quiet NaN. Canonicalization also
quietens signaling NaNs while preserving their payloads. Fixed and scalable VP
comparison and classification use the same decoding for enabled lanes.
[LLVM APFloat decoding](https://github.com/llvm/llvm-project/blob/main/llvm/lib/Support/APFloat.cpp)
[Intel x87 floating-point encodings](https://cdrdv2-public.intel.com/843827/253665-sdm-vol-1-dec-24.pdf)

`x87-convert.ll` and its LLVM 23 bitcode exercise `x86_fp80` precision and
integer casts, including saturation. Narrowing and integer-to-float casts
round directly at the destination precision. Casts to `x86_fp80` emit the
explicit integer bit on normals, infinities, and NaNs. Constrained casts
honor the rounding and exception controls, and fixed and scalable VP casts
apply only to enabled lanes.

`x87-arithmetic.ll` and its LLVM 23 bitcode exercise addition, subtraction,
multiplication, division, square root, and fused multiply-add at the 64-bit
x87 significand precision. Scalar, vector, and VP forms share the same rounding
circuits. Constrained operations support all five static modes and dynamic
rounding. On x86 targets they use the x87 rounding mode and update the standard
IEEE flags in the x87 status word. Constrained add, subtract, multiply, divide,
and square root require the extended precision setting in the x87 control word.
[LLVM constrained arithmetic](https://llvm.org/docs/LangRef.html#constrained-floating-point-intrinsics)

Text IR and bitcode support LLVM 23's function attribute
`denormal_fpenv(output|input, float: output|input)` alongside the legacy
`"denormal-fp-math"` and `"denormal-fp-math-f32"` strings. The optional
`float:` pair overrides the generic mode for binary32 scalars and vectors.
A single entry applies to both inputs and outputs. With only a `float:`
override, other formats use IEEE denormals. The `denormal-fpenv.ll` example
uses a different mode for half and float. Its paired bitcode was assembled
with LLVM 23.1.7 and is readable with LLVM 20 and 22.
[LLVM 23 denormal environment attribute](https://releases.llvm.org/23.1.0/docs/LangRef.html#denormal-fpenv)

`llvm.minimum` and `llvm.maximum` return NaN if either operand is NaN.
`llvm.minnum`, `llvm.maxnum`, `llvm.minimumnum` and `llvm.maximumnum`
return the numeric operand when paired with a quiet or signaling NaN and
return NaN when both operands are NaNs.
Whenever the result is NaN, the circuit chooses the positive quiet NaN with
zero payload. Minimum operations choose negative zero in a mixed signed-zero
pair, and maximum operations choose positive zero. This sign choice is
deterministic for the legacy `minnum` and `maxnum` intrinsics, which permit
either sign. See the [LLVM min/max specifications](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-min-intrinsics-comparation).

Min/max applies the function's static denormal mode to both inputs and the
output. Flushing applies to subnormals and preserves existing signed zeros.
Binary16 uses the generic denormal attribute. The `half-extrema.ll` demo
returns the results of all six operations for the same pair of binary16 inputs.
Each lane propagates poison from either operand, and a numeric result retains
the selected operand's virtual pointer origin. NaNs produced by the operation
and zeros produced by flushing carry no pointer origin.
PowerPC double-double extrema use the high component to distinguish signed
zeros and NaNs. Numeric selection preserves both components. The
`ppc-double-extrema.ll` example covers scalar extrema and fixed-vector
reductions, including a masked reduction with an explicit seed.

`llvm.floor` rounds toward negative infinity, `llvm.ceil` toward positive
infinity and `llvm.trunc` toward zero. `llvm.round` rounds to nearest with
ties away from zero. `llvm.roundeven`, `llvm.rint` and `llvm.nearbyint` use
nearest with ties to even in the default rounding environment. Results keep
the input format and the sign of zero. Integral values and infinities return
their original bits, and NaNs produce the preferred quiet NaN.
Rounding applies the input denormal mode and propagates poison per lane.
Numeric results retain their virtual pointer origin. A NaN or a zero produced
by input flushing carries no origin. Binary16 uses the generic denormal mode.
The `half-integral-rounding.ll` demo compares all seven binary16 results.
The `x87-rounding.ll` example compares ties-to-even and ties-away policies
for floating and signed integer results.
See the [LLVM rounding specifications](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-floor-intrinsic).

`llvm.lround` and `llvm.llround` round to the nearest signed integer with ties
away from zero. `llvm.lrint` and `llvm.llrint` use ties to even in the default
rounding environment. The backend chooses zero for the unspecified integer
result when the rounded value is out of range or the input is nonfinite.
Actual input poison still propagates per lane. Subnormal inputs round to
integer zero under either policy. The `floating-integer-rounding.ll` demo
compares all four intrinsics.
[LLVM integer-result rounding rules](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-lround-intrinsic)

`fadd` and `fsub` align the significands, normalize the result and round once
to nearest with ties to even. They preserve gradual underflow in IEEE mode
and apply the configured static input and output denormal modes. Opposite
signs that cancel exactly yield positive zero, while adding two negative
zeros yields negative zero. Overflow returns signed infinity. NaN inputs
and indeterminate infinity combinations produce the preferred quiet NaN.
Poison propagates per lane. Numeric results combine the operands' virtual
pointer origins, while the preferred NaN and zeros produced by flushing
carry no origin.
See the [LLVM floating addition and subtraction rules](https://releases.llvm.org/20.1.0/docs/LangRef.html#fadd-instruction).

`fmul` keeps the full 22-bit, 48-bit, or 106-bit significand product through
normalization. It shifts tiny products into the subnormal range before a
single ties-to-even rounding step. The result sign comes from both operands,
including when the magnitude is zero or infinity. Zero times infinity
produces the preferred quiet NaN. The same denormal modes, poison and
pointer-origin rules apply as for addition and subtraction.
See the [LLVM multiplication rules](https://releases.llvm.org/20.1.0/docs/LangRef.html#fmul-instruction).

`fdiv` computes the quotient bits and retains whether the remainder is nonzero
to round once to nearest with ties to even, including for subnormal results.
Finite nonzero values divided by zero produce signed infinity. A finite value
divided by infinity produces signed zero. Zero divided by zero, infinity
divided by infinity, and NaN operands produce the preferred quiet NaN.
Division applies the same denormal, poison and pointer-origin rules as
multiplication. Binary128 uses non-restoring division to pair each adder's
sum and carry gates. The `fp128-divide.ll` example takes two runtime operands
and uses `Limits(max_gates=32000)` with the compact register tape. Constrained
binary128 division supports all five static rounding modes and IEEE exception
flags. Fixed and scalable VP division honors the mask and explicit vector length.
See the [LLVM division rules](https://releases.llvm.org/20.1.0/docs/LangRef.html#fdiv-instruction).
[Non-restoring division recurrence](https://iis-people.ee.ethz.ch/~zimmi/publications/comp_arith_notes.pdf)

`frem` computes the exact scalar or vector binary16 or binary32
remainder, with the dividend's sign even for a zero result. It aligns the
significands as integers and reduces the dividend while keeping only one
divisor-width remainder. Binary16 finite operands require an effective
exponent gap of at most 29. The `half-division-remainder.ll` demo returns
both the rounded quotient and the exact remainder of the same inputs.
A finite dividend stays the same if its magnitude is smaller than the
divisor's or the divisor is infinite. Infinite dividends, zero divisors,
and NaN operands produce the preferred quiet NaN. Static input and output
denormal modes apply, and poison propagates from either operand.
See the [LLVM remainder rules](https://releases.llvm.org/20.1.0/docs/LangRef.html#frem-instruction).
The fully dynamic binary32 Clang example fits the default limits with 14,273 live
gates, 42,951 glyphs, and a 3,442,224-byte font.

Binary64, `x86_fp80`, and binary128 remainder support literal divisors subject to the usual
circuit and font limits. For a power-of-two divisor the compiler masks the significand bits
that contribute to an exact multiple of the divisor. For another finite
divisor it factors out its power of two and reduces modulo the remaining
odd integer. `floating-remainder-power-of-two.ll` uses negative one-half,
and `floating-remainder-three.ll` uses negative three.

These formats also accept runtime divisors when both operands come
directly from binary32 `fpext`. Such a remainder is exactly
representable in binary32, so the compiler computes it in that format and
widens the result. The `fp128-remainder.ll` and `x87-remainder.ll` examples exercise both profiles.
Constrained and vector-predicated remainder use the same operand profiles.

`llvm.sqrt` computes scalar and vector square roots in bfloat, binary16,
binary32, binary64, and binary128. It uses an integer square root to compute the guard
bit and tests the remaining radicand for ties-to-even rounding. It preserves
signed zero and positive infinity. Negative nonzero inputs and NaNs produce
the preferred quiet NaN. Static input denormal modes apply before the operation. Every
positive finite result is normal, including roots of subnormal inputs.
Poison propagates per lane, and numeric results retain virtual pointer origins.
The `half-square-root.ll` demo exposes the operation through a typed binary16 entry.
The `fp128-sqrt.ll` example uses integer bit carriers for scalar and scalable VP
roots. Constrained binary128 roots support the five static rounding modes and
can report invalid and inexact exceptions.
See the [LLVM square root rules](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-sqrt-intrinsic).

`llvm.fma` keeps the exact product through addition and rounds the sum
once to nearest with ties to even. A finite addend can cancel a product
that would overflow if rounded separately. The operation applies static
denormal modes to its three inputs and the final result. It handles signed
zeros and infinities, propagates poison per lane, and produces the preferred
quiet NaN for invalid operations or NaN inputs. Numeric results combine
virtual pointer origins from all three inputs.
See the [LLVM fused multiply-add rules](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-fma-intrinsic).

Clang can emit `llvm.fmuladd` for a multiply-add expression with contraction
enabled. The font compiler chooses the fused result LLVM permits, using the
same single rounding and denormal policy as `llvm.fma`.
The `half-fused.ll` demo returns both binary16 results for a product whose
low bits survive cancellation with the addend.
See the [LLVM contraction rules](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-fmuladd-intrinsic).

The `llvm.vector.reduce.fmin` and `fmax` intrinsics select a
numeric extremum unless every lane is NaN. The compiler selects negative zero
for a mixed-zero minimum and positive zero for a mixed-zero maximum.
`fminimum` and `fmaximum` propagate any NaN and require the same zero
ordering. The compiler applies the input denormal mode to each lane and the
output mode to the final extremum. Each lane contributes poison, and only
the selected numeric lane contributes virtual pointer origins. The
`half-extrema-reductions.ll` demo returns all four results from one vector,
including the different outcomes for a mix of NaN and numeric lanes.
`x87-extrema.ll` exercises scalar extrema and masked reductions at x87 precision.
See the [LLVM extrema reduction rules](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-vector-reduce-fmax-intrinsic).

`llvm.vector.reduce.fadd` and `fmul` start with the explicit scalar
accumulator and combine lanes in index order. Each step applies the same
rounding and denormal modes as its scalar operation. A poison accumulator or
lane poisons the result. The usual gate and glyph limits apply to fully
dynamic vectors.
See the [LLVM ordered reduction rules](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-vector-reduce-fadd-intrinsic).

`llvm.ldexp` scales a bfloat, binary16, binary32, binary64, `x86_fp80`, or binary128 value by an integer power of two.
Each lane takes a signed i1–i128 exponent. The compiler rounds tiny results to
nearest with ties to even and preserves gradual underflow in IEEE mode.
Overflow produces signed infinity, and underflow to zero preserves the sign.
NaNs retain their sign, payload, and quiet or signaling bit. Infinities and
signed zeros retain their bits. Static denormal modes apply to the input and result.
Poison propagates independently per lane. The `half-ldexp.ll` demo scales the
smallest normal binary16 value into the subnormal range.
See the [LLVM scaling rules](https://releases.llvm.org/23.1.0/docs/LangRef.html#llvm-ldexp-intrinsic).

`llvm.frexp` returns a floating fraction and signed integer exponent. It
encodes the exponent in the requested integer width, including truncation to
a narrow result as LLVM's constant folder does. For a finite
nonzero value `x`, the absolute fraction lies in [0.5, 1). When the exponent
fits the result type and the fraction is exact, scaling the fraction by that
power of two recovers `x` in IEEE mode. Vector results are a pair of vectors
with corresponding lanes. Input subnormal handling follows the function's
static input denormal mode. Signed zeros and infinities keep their bits. NaNs
keep their sign and payload and become quiet.
The font returns exponent zero for zero, infinity, and NaN. Poison affects both
fields of the corresponding lane. Virtual pointer origins follow the fraction.
The `half-frexp.ll` demo exposes both binary16 decomposition fields. The
`bfloat-exponents.ll` demo and its bitcode cover bfloat decomposition, vector
scaling, and constrained underflow. The `fp128-exponents.ll` example and its
LLVM 23.1.7 bitcode decompose and reconstruct binary128 vectors. The
`x87-scaling.ll` example exercises both operations at x87 precision.
[LLVM decomposition rules](https://releases.llvm.org/23.1.0/docs/LangRef.html#llvm-frexp-intrinsic)

`ppc-double-exponents.ll` exercises PowerPC double-double `frexp` and `ldexp`.
Decomposition uses both components to choose the exponent. It can round away
a residual that becomes too small to represent in the fraction. Scaling
normally rounds each binary64 component separately, following LLVM's APFloat,
and renormalizes the result when a subnormal residual changes the leading
component.
Both operations quiet signaling NaNs while retaining their sign and payload.
Constrained scaling rounds the combined value below the smallest binary64
normal value. Directed rounding also combines the components in the smallest
normal binade and selects the signed double-double limit on finite overflow.
Toward-zero and ties-away rounding use the sign of the combined value when
rounding a residual.
[LLVM APFloat implementation](https://llvm.org/doxygen/APFloat_8cpp_source.html)

`llvm.canonicalize` quiets signaling NaNs while keeping their sign and payload.
It preserves quiet NaNs, signed zeros, and infinities. Canonical finite values
retain their numeric value in IEEE mode. Static input and output denormal
modes can flush subnormal values to zero. Poison and virtual pointer origins follow
the corresponding lane. A zero created by flushing carries no pointer origin.
The `half-canonicalize.ll` demo compares IEEE behavior with separate binary16
input and output flush modes. The `fp128-round-extrema.ll` example and its LLVM
23.1.7 bitcode exercise binary128 rounding, canonicalization, ordinary and
predicated extrema reductions, and atomic maximum.
[LLVM canonicalization rules](https://releases.llvm.org/23.1.0/docs/LangRef.html#llvm-canonicalize-intrinsic)

`ppc-double-round.ll` exercises PowerPC double-double canonicalization and
rounding. Canonicalization normalizes finite overlapping components into a
binary64 leading value and its exact residual when the sum fits. The signed
zero, infinity, or NaN in a leading component gets a zero residual. Integral
rounding of normalized finite pairs uses the low component to resolve a
halfway leading value or to round the residual when the leading value is
integral. Constrained `rint`
and `nearbyint` accept the five static IEEE modes and runtime rounding.
`rint` reports inexact when enabled, and `nearbyint` suppresses it. Scalar
and vector integer-result rounding and fixed and scalable VP forms use both
components.
[LLVM APFloat integral rounding](https://llvm.org/doxygen/APFloat_8cpp_source.html)

`fpext` converts binary32 to binary64 exactly for finite values, including
subnormals in IEEE mode. `fptrunc` rounds binary64 to binary32 once using
round-to-nearest, ties-to-even. It supports gradual underflow, signed zero,
and overflow to signed infinity. Both casts produce the preferred quiet NaN
for NaN inputs and propagate poison per lane. Conversions apply the
input denormal mode of the source format and the output mode of the destination
format. Numeric results retain the input's virtual pointer origin. Canonical
NaNs and zeros produced by flushing carry no pointer origin.
See the [LLVM conversion specification](https://releases.llvm.org/20.1.0/docs/LangRef.html#fptrunc-to-instruction).

`llvm.fptrunc.round` directly narrows binary32, binary64, or binary128 to a
supported narrower format, with literal rounding metadata. It supports
nearest-even, nearest with ties away from zero,
toward zero, toward positive infinity, and toward negative infinity.
In IEEE denormal mode the rounding direction determines whether overflow
yields infinity or the largest finite value, and whether underflow yields a
subnormal or signed zero. The `directed-fptrunc.ll` demo returns the same input
rounded in all five modes as binary32 bit patterns. The `fp128-numeric.ll`
example and its LLVM 23.1.7 bitcode exercise binary128 comparisons, class tests,
and plain, constrained, and vector-predicated casts. Binary128 integer casts
round directly at its 113-bit precision. Ordinary casts to integers truncate
toward zero and produce poison for unrepresentable results. Saturating casts
clamp to the integer bounds and return zero for NaNs.
[LLVM explicit narrowing rules](https://releases.llvm.org/23.1.0/docs/LangRef.html#llvm-fptrunc-round-intrinsic)

`llvm.convert.to.fp16` rounds a scalar binary32 or binary64 value directly
to an i16 binary16 payload using nearest-even. `llvm.convert.from.fp16`
widens the payload exactly to binary32 or binary64 for finite values in IEEE
denormal mode. Both directions preserve signed zero and infinity and use the
preferred quiet NaN. The generic denormal attribute controls binary16, and the
binary32 override applies to a float endpoint.
The `fp16-roundtrip.ll` demo includes a binary64 value for which rounding
through binary32 would produce a different binary16 payload. [LLVM half storage conversions](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-convert-to-fp16-intrinsic)

`sitofp` and `uitofp` round signed and unsigned integers to the destination
format using round-to-nearest, ties-to-even. Rounding can produce positive
infinity at the upper end of unsigned i128 when converting to binary32.
For binary16, integer magnitudes of 65520 and above round to signed infinity.
`uitofp nneg` produces poison if the source sign bit is set.
Both casts accept LLVM 23 fast-math flags in text IR and bitcode, including
with the LLVM 20 and 22 readers. `ninf` and `fast` turn a rounded infinity
into poison in its lane. `uitofp` can combine these flags with `nneg`.
The `integer-fp-fast-math.ll` example exercises both promises and freezes
a vector with an overflowing lane. [LLVM 23 fast-math flags](https://releases.llvm.org/23.1.0/docs/LangRef.html#fast-math-flags)

`fptosi` and `fptoui` truncate toward zero before checking whether the
integer fits. For example, `fptoui` of −0.5 yields zero, and `fptosi` of
−128.5 to i8 yields −128. NaNs, infinities, and out-of-range results produce
poison in the affected lane. Subnormals in bfloat, binary16, binary32, binary64,
binary128, and `x86_fp80` truncate to zero. Valid results
retain the input's virtual pointer origin unless dynamic x86 DAZ flushes the
input. The `half-integer-casts.ll` demo returns all four
conversions through a typed binary16 entry. See the [LLVM integer/float cast rules](https://releases.llvm.org/20.1.0/docs/LangRef.html#fptoui-to-instruction).

`llvm.fptosi.sat` and `llvm.fptoui.sat` truncate toward zero and clamp the
integer to the destination range. NaNs return zero. Infinities return the
corresponding signed or unsigned endpoint. Operand poison still propagates
per lane. In virtual pointer mode, representable truncated values retain the
input origin. Replacement
bounds and NaN zeros carry no origin. The `half-saturating-casts.ll` demo
compares signed and unsigned i8 and i32 results for the same binary16 input.
See the [LLVM saturating cast rules](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-fptosi-sat-intrinsic).

`ppc-double-integers.ll` exercises integer casts through i128. Conversions to
`ppc_fp128` place a nearest-even binary64 approximation in the high component
and round the residual with the selected rounding mode. Conversions to integers
use both components, preserving an adjustment as small as the minimum
binary64 subnormal at an integer boundary. Unsigned conversion checks the
truncated sum against the destination range, including when the low component
is negative. LLVM 23's constant folder can emit poison for some of those
in-range unsigned results. Constrained, saturating, and VP forms are supported.
[LLVM integer conversions](https://llvm.org/docs/LangRef.html#conversion-operations)

`llvm.get.rounding` and `llvm.set.rounding` share a rounding mode across calls
and control flow within one shape. Each shape starts in nearest-even mode.
LLVM encodes the five modes as 0 for toward zero, 1 for nearest-even, 2 for
upward, 3 for downward, and 4 for nearest with ties away from zero.
An executed write with any other encoding reports `unsupported_rounding_mode`.
Constrained operations with `round.dynamic` use the current mode wherever
the corresponding static rounding modes are supported. The rounding state
is local to the font's modeled execution and is independent of the host.
[LLVM floating-point environment intrinsics](https://releases.llvm.org/20.1.0/docs/LangRef.html#floating-point-environment-manipulation-intrinsics)

The C `fegetround` and `fesetround` library calls use the same state. Their
`FE_*` values and failure returns follow the target libc ABI. The compiler
supports glibc on Linux i386, x86-64 (LP64 and x32), AArch64, hard-float Arm and
Thumb, hard-float RV32 and RV64, and hard-float LoongArch64. It also supports
musl on Linux x86-64. GNU RISC-V and LoongArch64 triples
without an explicit `target-abi` use the default hard-float profile.
An invalid `fesetround` request returns the libc error value and preserves
the current mode. If an LLVM
intrinsic sets ties-away, `fegetround` returns the hardware code 4 on RISC-V
and -1 on the other supported profiles. On targets where Clang supports
dynamic rounding, it emits these calls from `<fenv.h>` alongside constrained
arithmetic with `-frounding-math -ffp-exception-behavior=ignore`.
[glibc rounding functions](https://sourceware.org/glibc/manual/latest/html_node/Rounding.html)

Each shape also starts with clear IEEE exception flags and masked floating-point
traps. The flags remain set until cleared or replaced. `llvm.reset.fpenv`
clears the flags along with restoring nearest-even rounding. `llvm.reset.fpmode`
resets the rounding mode and retains the flags. On the supported glibc ABIs,
`fetestexcept`, `feclearexcept`, `feraiseexcept`, `fesetexcept`,
`fegetexceptflag`, `fesetexceptflag`, and `fetestexceptflag` use the target's
`FE_*` bits and `fexcept_t` representation. On Arm, AArch64, and LoongArch64,
`feraiseexcept` adds inexact when raising overflow or underflow.
[glibc floating-point status operations](https://sourceware.org/glibc/manual/latest/html_node/Status-bit-operations.html)

For RV32 and RV64, `llvm.get.fpenv`, `llvm.set.fpenv`, `llvm.get.fpmode`, and
`llvm.set.fpmode` use the target's XLEN integer type and the standard RISC-V
`fcsr` layout. Both getters return the rounding encoding and accrued
exception flags. `set.fpenv` restores both fields. `set.fpmode` restores the
rounding field and retains the current flags. The standard FCSR profile reads
bits above bit 7 as zero and ignores writes to those bits. Reserved rounding
encodings round-trip through these intrinsics and report
`unsupported_rounding_mode` if an executed operation uses dynamic rounding.
[RISC-V FCSR](https://docs.riscv.org/reference/isa/v20240411/unpriv/f-st-ext.html#floating-point-control-and-status-register)
[LLVM RISC-V lowering](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.0/llvm/lib/Target/RISCV/RISCVISelLowering.cpp#L13573-L13631)

On hard-float GNU RV32 and RV64, C environment calls share this state with the
LLVM intrinsics. `fegetenv` and `fegetmode` store the complete FCSR in an aligned
four-byte snapshot. `feholdexcept` stores the snapshot and then clears the flags.
`fesetenv` restores both fields, `fesetmode` restores the control field, and
`feupdateenv` restores the environment and merges the current flags into it.
The all-ones `FE_DFL_ENV` and `FE_DFL_MODE` pointer constants work in both
pointer models and require no memory read.
[glibc RISC-V environment operations](https://github.com/bminor/glibc/blob/master/sysdeps/riscv/rvf/fenv_private.h)
[glibc RISC-V mode restore](https://github.com/bminor/glibc/blob/master/sysdeps/riscv/rvf/fesetmode.c)

Little- and big-endian GNU AArch64 support the same C calls with separate
FPCR and FPSR registers. A `fenv_t` snapshot has two consecutive four-byte
words, with FPCR first.
A `femode_t` snapshot contains FPCR alone. Mode restores affect rounding
and retain all FPSR fields. Environment restores also restore the saved
FPSR status. The model preserves the saved AArch32 context bits, cumulative
saturation bit and input-denormal status bit. Default restores retain
the context fields that glibc preserves, and `feupdateenv` retains the
current IEEE exception flags.

The AArch64 profile models implementations with unimplemented exception enables.
`fesetenv(FE_NOMASK_ENV)` returns `0x1f00` and
`feupdateenv(FE_NOMASK_ENV)` returns `1` after installing the corresponding
default fields. Both pointer models support the `FE_DFL_ENV`, `FE_DFL_MODE`
and `FE_NOMASK_ENV` sentinel constants. A module that enables
`+fullfp16` on a function can save and restore FPCR.FZ16. Within functions
that enable this feature and use hardware floating point, constrained binary16
comparisons, float-to-integer casts, and integral rounders use FZ16 for
dynamic input denormals. FZ16 replaces a subnormal
input with a zero of the same sign without setting the input-denormal flag.
Restore requests for unmodeled controls, including binary32/binary64
flush-to-zero and default NaN, report `unsupported_fp_control`. Ties-away
has no FPCR encoding, so a C snapshot read in that LLVM rounding mode
reports `unsupported_rounding_mode`.
[glibc AArch64 environment layout](https://github.com/bminor/glibc/blob/master/sysdeps/aarch64/bits/fenv.h)
[glibc AArch64 restore and update](https://github.com/bminor/glibc/blob/master/sysdeps/aarch64/fpu/feupdateenv.c)
[Arm FPCR reference](https://support.arm.com/documentation/ddi0601/2023-12/AArch64-Registers/FPCR--Floating-point-Control-Register)

Little- and big-endian hard-float GNU Arm and Thumb use one aligned 32-bit
FPSCR word for both `fenv_t` and `femode_t`, including on `gnueabihft64`
triples. Both getters save the rounding control, five IEEE flags, and the
condition, cumulative saturation, and input-denormal status fields.
`feholdexcept` saves the word and clears the five IEEE flags. `fesetmode`
preserves status, and `feupdateenv` merges the current IEEE flags. Environment
restores skip writing when only the condition flags differ.
The masked VFP profile reads exception enables as zero. `FE_DFL_ENV`,
`FE_DFL_MODE`, and `FE_NOMASK_ENV` work in both pointer models.
`fesetenv(FE_NOMASK_ENV)` returns `0x1f00` and `feupdateenv(FE_NOMASK_ENV)`
returns `1` after applying the other fields. Restores that request unmodeled
control bits report `unsupported_fp_control`. A snapshot read in LLVM's
ties-away mode reports `unsupported_rounding_mode`.
[glibc Arm environment layout](https://github.com/bminor/glibc/blob/master/sysdeps/arm/bits/fenv.h)
[glibc Arm environment updates](https://sources.debian.org/src/glibc/2.44-3/sysdeps/arm/feupdateenv.c)

LLVM's `llvm.arm.get.fpscr` and `llvm.arm.set.fpscr` use the same FPSCR
state as the Arm C environment calls. The Arm `llvm.get.fpenv`,
`llvm.set.fpenv`, `llvm.get.fpmode`, and `llvm.set.fpmode` forms use `i32`.
Both getters read FPSCR. An environment write restores the full modeled word,
including when only the condition flags change. A mode write preserves
status, and `llvm.reset.fpenv` clears the modeled register.
[LLVM Arm environment lowering](https://www.llvm.org/docs/doxygen/ARMLegalizerInfo_8cpp_source.html)

On AArch64, `llvm.aarch64.get.fpcr`, `llvm.aarch64.set.fpcr`,
`llvm.aarch64.get.fpsr`, and `llvm.aarch64.set.fpsr` use `i64` register
operands. The named register intrinsics emitted by Clang's `__arm_rsr64`
and `__arm_wsr64` also accept FPCR and FPSR, including their architectural
numeric names. `llvm.get.fpmode.i32` and `llvm.set.fpmode.i32` access FPCR.
On GNU AArch64, `llvm.get.fpenv.i64` and `llvm.set.fpenv.i64` use the
same FPCR-then-FPSR layout as `fenv_t`. FPCR occupies the low word on
little-endian targets and the high word on big-endian targets.
Register writes use the masked-trap profile described above.
[LLVM AArch64 environment lowering](https://lists.llvm.org/pipermail/llvm-commits/Week-of-Mon-20240108/1273913.html)

The x86 `llvm.x86.sse.ldmxcsr` and `llvm.x86.sse.stmxcsr` intrinsics transfer
four bytes between memory and MXCSR. Its rounding field controls constrained
SSE arithmetic. `llvm.get.rounding` and the supported C `fegetround` calls
read x87 rounding. `llvm.set.rounding` and `fesetround` set both units.
The masked SSE profile retains the five IEEE flags and the denormal operand
flag. Trap enables and reserved MXCSR bits report `unsupported_fp_control` on
a load. MXCSR loads and environment snapshots also carry the denormals-are-zero
(DAZ) and flush-to-zero (FTZ) controls. Rounding setters and exception-only
operations preserve both controls.

With dynamic denormal attributes, scalar and vector binary32 and binary64
addition, subtraction, multiplication, division, fused multiply-add, square
root, and comparisons consult the current SSE controls. DAZ treats subnormal
inputs as signed zeros, suppressing their denormal operand exception.
FTZ delivers signed zero for tiny arithmetic results and sets underflow and
inexact when exceptions are observable, including for exactly representable
subnormals. It uses tininess after rounding with an unbounded exponent, so
it can flush a result that would round to the smallest normal with FTZ off.
Static denormal attributes still determine the behavior where specified.
Binary32-to-binary64 widening uses DAZ, and binary64-to-binary32 narrowing
uses both controls. The compiler looks up the source input mode and the
destination output mode independently. Floating-to-integer casts and
integral rounders use DAZ before conversion. DAZ can change whether these
operations raise inexact. They leave the denormal-operand flag unchanged.
The corresponding fixed and scalable VP operations use the same controls.
They also apply to reductions, dot products, partial sums and floating atomic
updates. Arithmetic reductions apply the controls at each step. SSE min/max and
extrema reductions apply DAZ to their operands and can return subnormal
selections with FTZ on. An empty VP reduction returns its original start value
bit for bit.
[Intel MXCSR layout and exception behavior](https://cdrdv2-public.intel.com/843827/253665-sdm-vol-1-dec-24.pdf)
[Intel SSE extrema instructions](https://cdrdv2-public.intel.com/789581/325383-sdm-vol-2abcd.pdf)

On GNU x86-64 and SSE-capable GNU i386, glibc `fegetmode` and `fesetmode` use
the same state as LLVM's `i64` mode intrinsics. The x87 control word occupies
bytes 0–1 and MXCSR occupies bytes 4–7. The C getter leaves bytes 2–3 untouched. A mode restore,
including `FE_DFL_MODE`, preserves exception flags in both units. C exception
queries combine the x87 and SSE flags, so reloading MXCSR preserves exceptions
raised in x87 by glibc.
[glibc x86-64 mode save](https://codebrowser.dev/glibc/glibc/sysdeps/x86_64/fpu/fegetmode.c.html)
[glibc x86-64 mode restore](https://codebrowser.dev/glibc/glibc/sysdeps/x86_64/fpu/fesetmode.c.html)

The x86 `llvm.get.fpenv.i256` and `llvm.set.fpenv.i256` intrinsics transfer
the 28-byte x87 environment followed by MXCSR in functions with SSE enabled.
Without SSE, the getter chooses zero for the last four bytes and the setter
and `llvm.reset.fpenv` leave MXCSR alone. The x87 snapshot includes exception
and condition flags, stack top, tag emptiness, and the last-operation fields.
Nonempty tags describe the model's zero x87 register values. An `i256` entry
or result uses four least-significant-first words.
[LLVM x86 environment lowering](https://lists.llvm.org/pipermail/llvm-commits/Week-of-Mon-20230710/1179664.html)

GNU x86-64 `fegetenv` and `feholdexcept` store the same 32-byte layout.
`feholdexcept` clears exception flags while retaining the x87 stack top and
condition flags. `fesetenv` restores the saved flags, rounding, and
last-operation fields while retaining the current x87 tags, stack top,
condition flags, and precision. `FE_DFL_ENV` resets the precision and clears
last-operation fields. `feupdateenv` re-raises the previous IEEE exceptions
after restoring. `FE_NOMASK_ENV` reports `unsupported_fp_control` in the
masked-trap profile.
[glibc x86-64 restore](https://codebrowser.dev/glibc/glibc/sysdeps/x86_64/fpu/fesetenv.c.html)
[glibc x86-64 update](https://codebrowser.dev/glibc/glibc/sysdeps/x86_64/fpu/feupdateenv.c.html)

GNU x86-64 x32 also uses the 32-byte layout. The SSE-capable GNU i386 profile
uses glibc's 28-byte layout with MXCSR in the instruction pointer slot at
byte 12. On i386, `fesetenv` also restores saved x87 precision and clears the
last-operation fields. `feraiseexcept` and the re-raise in `feupdateenv`
update the x87 exception flags.
[glibc i386 save](https://codebrowser.dev/glibc/glibc/sysdeps/i386/fpu/fegetenv.c.html)
[glibc i386 restore](https://codebrowser.dev/glibc/glibc/sysdeps/i386/fpu/fesetenv.c.html)
[glibc i386 exception raise](https://raw.githubusercontent.com/bminor/glibc/master/sysdeps/i386/fpu/fraiseexcpt.c)

Hard-float LoongArch32 and LoongArch64 support
`llvm.loongarch.movfcsr2gr` and `llvm.loongarch.movgr2fcsr` with constant
register numbers 0 through 3. FCSR0 contains the whole register. FCSR1 is the
exception-enable alias, FCSR2 accesses sticky flags and cause bits, and FCSR3
accesses rounding. Exception-observable LLVM operations replace the cause
bits with the union of exceptions raised by the operation's defined lanes,
and accumulate those exceptions in the sticky flags.
[LoongArch FCSR layout](https://loongson.github.io/LoongArch-Documentation/LoongArch-Vol1-EN.html)

On hard-float GNU LoongArch64, `fenv_t` and `femode_t` each save the complete
32-bit FCSR0. `fesetmode` restores rounding and preserves both status fields.
`feholdexcept` clears sticky flags and retains cause bits. `feupdateenv`
restores the saved word and re-raises the previous sticky exceptions in glibc
order, adding inexact when it re-raises overflow or underflow. The modeled
FPU keeps traps masked. Writing nonzero exception enables, including through
the `FE_NOMASK_ENV` sentinel, reports `unsupported_fp_control`. The
`FE_DFL_ENV` and `FE_DFL_MODE` sentinels work in both pointer models.
[glibc LoongArch environment operations](https://sourceware.org/pipermail/glibc-cvs/2022q3/079931.html)

Constrained arithmetic, precision and integer/float casts, comparisons,
extrema, exponent scaling, integer powers, and integral rounders update these flags
for `fpexcept.strict` and `fpexcept.maytrap`. Quiet comparisons, extrema, and
precision casts raise invalid on signaling NaNs. Signaling comparisons raise
invalid on either kind of NaN.
Integer-to-float conversions raise inexact when rounding discards bits and
also raise overflow when rounding exceeds the destination range.
Float-to-integer conversions raise invalid on NaN, infinity, or an out-of-range
truncated integer, and inexact on a valid conversion that discards fractional
bits. Square root raises invalid on a signaling NaN or a negative numeric
input other than negative zero. It raises inexact for a finite result that
requires rounding. The flags accumulate across executed instructions and the
defined lanes of vectors.
[LLVM constrained floating-point operations](https://releases.llvm.org/20.1.0/docs/LangRef.html#constrained-floating-point-intrinsics)

Rounded arithmetic, narrowing, and exponent scaling raise inexact when
rounding discards bits, overflow when the rounded exponent exceeds the format,
and underflow when a tiny result is inexact. Division of a finite nonzero
value by zero raises divide-by-zero. Remainder is exact when defined and
raises invalid for numeric operands with an infinite dividend or zero divisor,
or when an operand is a signaling NaN. Observable binary arithmetic,
multiply-add, remainder, narrowing, extrema, scaling, and integer powers require
IEEE output denormals. Static input flushing still applies to the operands.

Arm uses its default tininess-before-rounding rule. Other targets detect
tininess after rounding to destination precision with an unbounded exponent.
Arm, RISC-V, and LoongArch raise invalid for a fused product of zero and
infinity even with a quiet-NaN addend. The default on other targets follows
x86-64, where a quiet-NaN addend suppresses invalid for that product.
[Arm default floating-point model](https://github.com/qemu/qemu/blob/master/target/arm/tcg/vfp_helper.c)
[RISC-V floating-point specification](https://docs.riscv.org/reference/isa/unpriv/f-st-ext.html)
[LoongArch floating-point exceptions](https://loongson.github.io/LoongArch-Documentation/LoongArch-Vol1-EN.html)
[LoongArch fused operation behavior](https://github.com/qemu/qemu/blob/master/target/loongarch/tcg/fpu_helper.c)

Constrained `fadd`, `fsub`, `fmul`, and `fdiv` accept five static rounding modes
and `round.dynamic` for scalar and vector binary16, binary32, and binary64.
The static modes are nearest-even, nearest with ties away from zero,
upward, downward, and toward zero. Downward rounding gives
negative zero for exact cancellation of opposite signs. Directed overflow
returns signed infinity or the largest finite value according to the sign and
direction. The `constrained-directed-arithmetic.ll` demo compares a midpoint
sum, exact cancellation, and multiplication at the normal range boundaries.
Division uses a nonzero remainder to account for discarded quotient bits.
The `constrained-directed-division.ll` demo compares three rounding modes for
inexact normal and subnormal quotients, overflow, and division by zero.
The `constrained-half-arithmetic.ll` demo returns all five binary16 results
for the chosen operation, including exact remainder.
Constrained `fcmp` and `fcmps` accept the fourteen ordered and unordered
comparison predicates for scalar and vector binary16, binary32, and
binary64 values. Binary16 uses the generic input denormal mode. The `ord` and
`uno` predicates also accept a dynamic input mode because denormal flushing
cannot change whether an operand is NaN. Other binary16 predicates use
FPCR.FZ16 on AArch64 with `+fullfp16` or accept a dynamic input mode when
flushing preserves the result in each observable, defined lane.
The compiler follows result lanes through extraction,
insertion, shuffles, `phi`, `select`, `freeze`, integer width casts, and
bitcasts, including those that regroup vector lanes. It also follows values
through aggregate insertion and extraction, including nested fields.
All defined lanes can still update exception flags.
This includes comparisons of identical operands, comparisons against a known
normal value, and comparisons whose operand classes exclude values that could
change the result. For example, `ogt` against zero is mode-independent with
`nofpclass(psub)` on the left operand. The compiler uses class contracts on
function parameters and producing calls, and knows that integer-to-float casts
and integral rounders produce values outside the subnormal range.
Comparisons, integer conversions, and integral rounders retain these class
guarantees through `phi`, `select`, and vector lane operations when every
possible source lane provides the guarantee. Constant lane indices and shuffle
masks restrict the proof to the lanes that supply the operand.
The proof also follows `fneg`, `llvm.fabs`, and `llvm.copysign`. It tracks
class exclusions through sign changes and uses a known sign donor when available.
For vector comparisons, each result lane uses the class guarantees of its
own operands.
The compiler can also prove this for guarded calls. For example, a branch
that requires one operand to have a nonzero exponent allows the other
operand to be subnormal.
A binary16 comparison with an unused result accepts dynamic input denormals
because flushing preserves the NaN classes used to update exception flags.
A scalar comparison used as a `select` condition controls every field of an
aggregate result. The compiler tracks which packed comparison bits remain
observable through integer masks, unflagged arithmetic and casts,
constant-distance shifts and funnel shifts, byte swaps, and bit reversal.
Poison and comparison exception effects are preserved.
Constrained `fpext` widens bfloat and binary16 to binary32, binary64, or
binary128, binary32 to binary64 or binary128, and binary64 to binary128.
These operations accept `strictfp` with all three exception behaviors.
Their static denormal modes and per-lane poison follow the supported
arithmetic, comparison, and conversion rules.
The `constrained-floating.ll` demo widens, adds, and compares in a single
`strictfp` function. The `constrained-half-comparisons.ll` demo compares a
subnormal with zero under input flushing and tests a signaling NaN with an
unordered predicate. [LLVM constrained floating-point contracts](https://releases.llvm.org/20.1.0/docs/LangRef.html#constrained-floating-point-intrinsics)

Constrained `fptrunc` supports the same format pairs and five static modes as
`llvm.fptrunc.round`. Observable exceptions can use IEEE output denormals
or dynamic FTZ for SSE2 binary64-to-binary32 narrowing. The
`half-directed-casts.ll` demo narrows a binary64
input in two directions and widens the upward-rounded half to binary32.
Constrained `fptosi` and `fptoui` truncate toward zero and produce poison when
the truncated value is unrepresentable. A subnormal raises inexact in IEEE
input mode and converts exactly after flushing. Flushed inputs lose their
virtual pointer origin. SSE binary32 and SSE2 binary64 casts use the current
DAZ setting under dynamic input denormals. AArch64 binary16 casts with
`+fullfp16` use FPCR.FZ16. Other formats and targets need a proof when a
subnormal could affect inexact or pointer provenance. The
compiler checks inexact in every defined, executing lane and pointer
provenance in lanes whose converted values are used.
An `llvm.is.fpclass` guard can establish this for a scalar or a fixed vector.
Two incoming paths can use separate class tests when each excludes
subnormals before entering the block with the cast.
An `llvm.is.fpclass` test also narrows the possible classes in each `select` arm
that returns the tested value, including per-lane selection in fixed vectors.
A `phi` can use the same class information from an immediate conditional
branch that supplies the tested value.
An executing subnormal can also truncate under dynamic input denormals when
inexact is already set or another lane sets it on that path, provided the
subnormal carries no live pointer origin.
Constrained `sitofp` and `uitofp` accept all five static rounding modes and
`round.dynamic`, with all three exception behaviors.
The compiler can omit status updates for known exact, finite conversions.
It checks the full input type range, constants, integer extensions, and
compositions of constant `and`, `or`, and `xor` masks through `phi` and
`select` merges. It follows the source lanes of vector insertions,
extractions, and shuffles. The proof accounts for
the alignment of constant left shifts and the reduced range of constant right
shifts, including shifts of extended inputs. Poison lanes can be excluded from
the exactness proof. The proof also uses signed and unsigned integer min/max
clamps with constant bounds, `range` attributes, and `!range` metadata on loads
and call results. At the upper binary32 boundary,
unsigned i128 values can round to the largest finite value or positive
infinity, depending on the mode.
These casts support scalars and vectors. The integer conversions pair
binary16, binary32, or binary64 with integer widths from i1 through i128.
Integer-to-binary16 casts check high input bits for overflow before normalizing
the low bits, so a 16-lane vector of i128 values fits the default gate budget.
Binary16-to-integer casts can truncate into a compact intermediate and extend
it to a wider destination.
The `constrained-casts.ll` demo rounds upward before converting to integers and
interprets the same i32 input as signed and unsigned. [LLVM constrained casts](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-experimental-constrained-fptrunc-intrinsic)
The `constrained-directed-integer-to-float.ll` demo compares signed and unsigned
interpretations of the same i64 payload, including the binary32 midpoint at
2²⁴ + 1.
The `constrained-half-integer-casts.ll` demo shows all five rounding modes
for signed and unsigned inputs at binary16 midpoints and overflow boundaries.

Constrained `fma` and `fmuladd` support all five static rounding modes and
`round.dynamic` for scalar and vector binary16, binary32, and binary64.
The font circuit uses one rounding step for both. The `constrained-directed-fused.ll` and
`constrained-half-fused.ll` demos cover single rounding, exact cancellation,
and overflow. Constrained `frem` produces an exact remainder independent of
the rounding mode metadata. [LLVM constrained fused multiply-add](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-experimental-constrained-fma-intrinsic)

Constrained `sqrt` accepts all five static rounding modes for binary16,
binary32, and binary64. The `constrained-half-square-root.ll` demo returns all
five binary16 results. Constrained `ldexp` accepts the same modes for bfloat,
binary16, binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128`.
In IEEE denormal mode, directed scaling can return a finite value at overflow
or retain the smallest subnormal at underflow. The `constrained-directed-math.ll`
demo compares the neighboring square roots of two and shows how scaling
toward zero or toward positive infinity changes the result. [LLVM constrained math](https://releases.llvm.org/20.1.0/docs/LangRef.html#constrained-libm-equivalent-intrinsics)

Constrained `minnum`, `maxnum`, `minimum`, `maximum`, and `ldexp` support
scalar and vector bfloat, binary16, binary32, binary64, `x86_fp80`, binary128,
and `ppc_fp128`.
The `x86_fp80` forms use the x87 exception register on x86 targets.
`ldexp` takes matching signed i1–i128 exponents and accepts all five static
rounding modes. On x86, `round.dynamic` reads the x87 rounding mode for
`x86_fp80`. Constrained `minnum` and `maxnum` return a quiet NaN for
a signaling-NaN operand, including when the other operand is numeric.
Constrained `ldexp` quiets signaling NaNs while
preserving their sign and payload. [LLVM constrained scaling and extrema](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-experimental-constrained-ldexp-intrinsic)

`llvm.powi` and `llvm.experimental.constrained.powi` raise scalar or vector
bfloat, binary16, binary32, binary64, `x86_fp80`, and binary128 values to a shared signed scalar exponent.
The ordinary form overloads the exponent type from i1 through i128. The
constrained form uses i32 and supports all five static rounding modes and
`round.dynamic`. Both forms accept literals and runtime exponent expressions.
The compiler uses known exponent bits to reduce the circuit size, including
bits fixed by extensions and integer masks. The gate and glyph budgets apply
to each program.

The circuit uses the compiler-rt order, squaring the base and taking the
reciprocal after multiplication for negative exponents. With observable
exceptions, flags accumulate only from the multiplications, squarings, and
reciprocal used for the selected exponent. Exponent one multiplies by one
and raises invalid for a signaling NaN, which is quieted. LLVM permits
other sequences of rounding operations. `floating-powi.ll` cubes a binary32
input and `floating-powi-runtime.ll` takes a runtime exponent.
[LLVM integer powers](https://releases.llvm.org/23.1.0/docs/LangRef.html#llvm-experimental-constrained-powi-intrinsic)
[Compiler-rt integer powers](https://github.com/llvm/llvm-project/blob/main/compiler-rt/lib/builtins/powidf2.c)

`fp128-powi.ll` squares a binary128 runtime base within the default gate budget.
The fourth power and the one-bit signed runtime exponent (zero or minus one)
use `Limits(max_gates=32000)`. With IEEE denormals and either static nearest
rounding mode, a literal signed power-of-two base can use the full runtime
exponent width. That path tracks overflow or underflow in the positive power
before applying the final reciprocal and collecting its exception flags.
[Compiler-rt binary128 integer powers](https://github.com/llvm/llvm-project/blob/main/compiler-rt/lib/builtins/powitf2.c)

`x87-powi.ll` exercises a square, a conditional reciprocal, and a
power-of-two base with a full i32 exponent within the default circuit budget.
Its `x86_fp80` constrained operations use the x87 rounding and exception
registers on x86. Nonzero exponents require the extended precision setting.
The nearest-mode shortcut for literal power-of-two bases also supports
`x86_fp80`. [LLVM integer-power intrinsic](https://llvm.org/docs/LangRef.html#llvm-powi-intrinsic)

Constrained `ceil`, `floor`, `trunc`, `round`, `roundeven`, `rint`, and
`nearbyint` return scalar or vector bfloat, binary16, binary32, binary64, `x86_fp80`, and binary128
values. With observable exceptions, they raise invalid on signaling NaNs,
and `rint` also raises inexact on fractional finite inputs.
Constrained `lround`, `llround`, `lrint`, and `llrint` round scalar inputs
in the same formats to signed i1–i128 results and propagate poison operands.
The compiler chooses zero for invalid conversions. For binary16 inputs,
these intrinsics round directly in the integer circuit and extend a 17-bit
signed result for destinations wider than i17. On x86 targets, constrained
`x86_fp80` rounding uses the x87 rounding and exception registers.
A NaN, infinity, or out-of-range rounded
integer raises invalid. A valid fractional conversion raises inexact for
`lrint` and `llrint`.
`rint`, `nearbyint`, `lrint`, and `llrint` accept all five static rounding
modes and `round.dynamic`. Known finite integers that fit the destination
can bypass the rounding state and exception updates. The proof follows
integral literals and integer-to-float casts through `phi`, `select`, and
vector lane operations. It checks only lanes reachable by the index or shuffle
mask. Integer extensions, constants, masks, constant min/max clamps, argument
range attributes, and load range metadata can bound the cast input.
The proof accounts for the cast rounding either end of that range outward
before checking whether the integer result can represent it.
Floating-result rounding can also bypass rounding state and exception updates
for infinities, quiet NaNs, and results of earlier constrained integral
rounding. Signaling NaN inputs still raise invalid when exceptions are
observable.
With dynamic input denormals, constrained binary16 rounding on AArch64 uses
FPCR.FZ16 when the function enables `+fullfp16`. For an unmodeled control,
constrained rounding checks whether flushing can change the result, exception
flags, or pointer origin. The check uses
class contracts, known sign and exponent bits, control flow, and the current
rounding state. For example, `round.dynamic` can round a subnormal to an
integer when rounding toward zero and the inexact flag is already set or
exceptions are ignored. With masked traps, raising an already-set flag leaves
the status unchanged. On floating-result calls, `nsz` allows an inward-rounded
subnormal to keep its IEEE zero sign when the result contracts permit either
sign. The proof still accounts for outward rounding, exception flags, and
any pointer origin that flushing could discard.
In the virtual pointer model, static denormal flushing drops the flushed
operand's allocation origin even if the rounded integer bits stay the same.
For unused rounding results and unused vector lanes, the proof checks the
effects on exception flags and any result contract that can trigger a trap.
An unused `nearbyint` lane can use dynamic denormals. An unused `rint` lane
still needs a proof that flushing preserves its inexact status.
For floating results, a return `nofpclass` contract can also establish that
IEEE and flushed subnormal inputs both produce poison. When outward rounding
could produce `1` or `-1`, the proof checks whether that result is forbidden
too. A positive subnormal can only round to `+0` or `+1`, so a contract
excluding both positive zeros and positive normals covers that input.
Exception flags are checked independently.
In IEEE denormal mode, rounding
toward positive or negative infinity can turn a subnormal input into `1` or
`-1`. The
`constrained-scaling-rounding.ll` demo selects a minimum, scales it by a
power of two, and compares several rounding modes.
The `constrained-math-rounding.ll` demo combines fused multiply-add and square
root with three ways to round to an integer. The
`constrained-half-integral-rounding.ll` demo shows how the policies differ on
halfway values, signed zero, and subnormals. [LLVM constrained math and rounding](https://releases.llvm.org/20.1.0/docs/LangRef.html#constrained-libm-equivalent-intrinsics)

Constrained comparisons, integer casts, and integral rounding accept
`nofpclass` on floating-point call arguments and floating-point results.
Input classes are checked before denormal handling. A forbidden class poisons
the affected scalar or vector lane. Together with `noundef`, it causes undefined
behavior at the call boundary. [LLVM parameter attributes](https://releases.llvm.org/20.1.0/docs/LangRef.html#parameter-attributes)

The ordinary forms of comparisons, min/max, rounding, numeric casts and
arithmetic reject `strictfp`. Comparisons and floating-result rounding require
a static input denormal mode. Min/max, format casts and arithmetic require
static input and output modes.
LLVM `half` values support scalar and vector constants, storage, and
bitcasts. Ordinary `fpext` widens to binary32 or binary64. `fptrunc` narrows
directly from either format with nearest-even, including binary64 values near
a binary16 midpoint. These casts share the denormal and poison rules of the
binary16 payload conversions. `half-ir.c` uses Clang `_Float16` to narrow a
double, store and select half values, and widen the selected value. The bundled
`clang-half-ir.ll` is Clang `-O0` output. Its bitcode is serialized by LLVM 20.

`bfloat` supports comparisons, `llvm.is.fpclass`, and precision casts with
`float` and `double`. Widening to `float` can produce subnormals and uses
the destination's output denormal mode. Narrowing to `bfloat` rounds directly
from the source precision. `llvm.fptrunc.round` and constrained narrowing
support the five static rounding modes. Constrained comparisons and casts
support the compiler's floating-point exception model. The
`bfloat-numeric.ll` example and LLVM 23.1.7 bitcode test ordinary, constrained,
and vector-predicated operations. [LLVM conversion instructions](https://releases.llvm.org/23.1.0/docs/LangRef.html#fptrunc-to-instruction)

Signed and unsigned conversions between `bfloat` and integers support scalar
and vector lanes, including constrained and vector-predicated casts.
Ordinary floating-to-integer casts truncate toward zero and produce poison
for nonfinite inputs or an out-of-range integer result. Saturating intrinsics clamp to the integer bounds
and return zero for NaNs. `bfloat-integer.ll` and its LLVM 23.1.7 bitcode
exercise these conversions and integral rounding.
[LLVM saturating conversion rules](https://releases.llvm.org/23.1.0/docs/LangRef.html#llvm-fptosi-sat-intrinsic)

`bfloat` arithmetic supports `fadd`, `fsub`, `fmul`, `fdiv`, `frem`,
`sqrt`, and fused multiply-add. The compiler rounds directly at bfloat
precision and uses the same denormal and exception rules as the other modeled
IEEE formats. Constrained arithmetic supports the five static rounding modes.
Vector predication applies the active mask and vector length to each lane.
Atomic `fadd` and `fsub` use the same rounding in the single-thread memory
model. `bfloat-arithmetic.ll` and its LLVM 23.1.7 bitcode exercise these paths.
[LLVM floating-point instructions](https://releases.llvm.org/23.1.0/docs/LangRef.html#binary-operations)

`bfloat` also supports min/max intrinsics, atomic extrema, ordered add and
multiply reductions, floating extrema reductions, and `llvm.canonicalize`.
The `bfloat-extrema.ll` example and its bitcode exercise signed-zero ordering,
NaN handling, and reductions with inactive lanes. [LLVM reduction semantics](https://releases.llvm.org/23.1.0/docs/LangRef.html#llvm-vector-reduce-fadd-intrinsic)

`nofpclass` checks raw binary16, bfloat, binary32, binary64, and binary128 classes before denormal
flushing on function arguments and results, including typed entries. The
call-site and selected callee masks both apply on internal direct and
finite-target indirect calls. Violating a mask produces poison in the affected
lane. A `noundef` contract on that value reports undefined behavior when the
boundary executes. [LLVM parameter attributes](https://releases.llvm.org/20.1.0/docs/LangRef.html#parameter-attributes)

`nnan` and `ninf` produce poison for forbidden operands or results of
plain `fneg`, `fadd`, `fsub`, `fmul`, `fdiv`, and `frem` in all three
formats. The checks apply per lane for fixed vectors.
On `fcmp` they check both operands. On `fpext` and `fptrunc`
they check the input and converted result, so an `ninf` cast can poison a finite
input that narrows to infinity. These instructions also accept `nsz` and preserve
computed zero signs. The `half-nofpclass.ll`, `half-arithmetic-flags.ll`, and
`half-compare-cast-flags.ll` demos exercise these rules with binary16 values.
[LLVM fast-math flags](https://releases.llvm.org/20.1.0/docs/LangRef.html#fast-math-flags)

Calls to constrained `sitofp`, `uitofp`, `ceil`, `floor`, `trunc`, `round`,
`roundeven`, `rint`, and `nearbyint` also accept `nnan`, `ninf`, and `nsz`.
A forbidden result class poisons its scalar or vector lane. For example, an
`ninf` integer-to-half cast poisons a result rounded to infinity, while a
result rounded to the largest finite half remains defined. These calls also
preserve computed zero signs with `nsz`.
[LLVM call instruction](https://releases.llvm.org/20.1.0/docs/LangRef.html#call-instruction)

The opt-in floating entry ABI exposes typed entry values through the existing
integer register carriers.
Modules containing floating values lower directly from
verified IR, with `floating-bit-operations` recorded when optional
normalization is bypassed.
Actual Clang -O0/-O1 IR is accepted when its operations fit this profile.
Manifests record `floating_bits_model: "ieee-binary32-64-integer-entry-v1"`
and the retained `floating_bit_intrinsics`; integer-only manifests are unchanged.
The raw `floating-bits.ll` examples exercise all ten classes and vector storage.
`floating-bits.c` uses integer wrappers around Clang's bitcast, copysign and
class-test builtins; its checked-in IR retains mixed class masks as intrinsics.
`floating-compare.c` wraps ordinary C double comparisons. Its Clang font
returns 1 for equal, 2 for less, 4 for greater and 8 for unordered.
`floating-minmax.c` takes two binary64 payloads and a selector. The Clang font
returns `minimum` for selector zero and `maximumnum` for a nonzero selector.
`floating-convert.c` narrows a binary64 payload to binary32 and widens the
rounded value back to binary64.
`floating-integer.c` converts an unsigned 32-bit integer through binary32
and returns the rounded value as an unsigned 64-bit integer.
`floating-saturate.c` uses Clang's `-fno-strict-float-cast-overflow` option
to emit both saturating intrinsics. It takes a binary64 payload and a selector
for unsigned (zero) or signed (nonzero) saturation to 32 bits.
`floating-round.c` uses Clang's `-fno-math-errno` option to emit both rounding
intrinsics. It takes a binary64 payload and a selector for ties to even (zero)
or ties away from zero (nonzero).
`floating-add.c` takes two binary32 payloads and a selector for addition (zero)
or subtraction (nonzero). Clang uses `fadd` with a sign change for subtraction
in the checked-in example. `fp128-add-sub.ll` and its LLVM 23.1.7 bitcode cover
binary128 addition at 113-bit precision, VP subtraction, ordered sums, and
atomic addition. Constrained binary128 addition and subtraction accept all
five static rounding modes and report IEEE exception flags.
`floating-multiply.c` multiplies two binary32 payloads and returns the product
through the integer register interface. `fp128-multiply.ll` and its LLVM 23.1.7
bitcode exercise fully dynamic binary128 multiplication and fused multiply-add.
The multiplier computes the full 226-bit significand product. The fused
operation uses that product before rounding once, including after cancellation.
A scalar multiplication with two runtime operands fits the default gate budget.
The fully dynamic fused example uses `Limits(max_gates=30000)` in the Python API.
`floating-divide.c` uses integer registers to divide two binary32 payloads.
`half-arithmetic.c` uses `_Float16` for addition, subtraction, and multiplication.
The checked-in Clang `-O1` output retains the three direct `half` operations.
The demo fonts expose typed binary16 inputs and results and cover halfway
rounding, cancellation, and signed underflow.

~~~sh
python languages/llvm/build.py languages/llvm/examples/clang-floating-bits.bc \
  --function floating_sign --optimize -o /tmp/floating.ttf
python languages/llvm/run.py /tmp/floating.ttf 4286578689 0
# 2139095041 (a signaling NaN payload with its sign cleared)
python languages/llvm/run.py languages/llvm/fonts/floating_vector_bits.ttf 4286578689 2147483649 0 2147483648
# 2139095041 1 2139095041 2147483649 1 1 (absolute, signed, and class results)
python languages/llvm/run.py languages/llvm/fonts/clang_floating_compare.ttf 9223372036854775808 0
# 1 (-0 compares equal to +0)
python languages/llvm/run.py languages/llvm/fonts/clang_floating_minmax.ttf 0 9223372036854775808 0
# 9223372036854775808 (minimum of +0 and -0 is -0)
python languages/llvm/run.py languages/llvm/fonts/clang_floating_roundtrip.ttf 4715268810125344768
# 4715268809856909312 (16777217 rounds to 16777216)
python languages/llvm/run.py languages/llvm/fonts/clang_integer_float_roundtrip.ttf 4294967295
# 4294967296
python languages/llvm/run.py languages/llvm/fonts/clang_floating_saturate.ttf 9218868437227405312 1
# 2147483647 (+infinity saturates to the signed i32 maximum)
python languages/llvm/run.py languages/llvm/fonts/clang_floating_round.ttf 4612811918334230528 0
# 4611686018427387904 (2.5 rounds to 2.0 with ties to even)
python languages/llvm/run.py languages/llvm/fonts/clang_floating_addsub.ttf 8388608 8388607 1
# 1 (smallest normal minus largest subnormal yields the smallest subnormal)
python languages/llvm/run.py languages/llvm/fonts/clang_floating_multiply.ttf 1 1056964608
# 0 (the smallest subnormal times 0.5 rounds to positive zero)
python languages/llvm/run.py languages/llvm/fonts/clang_floating_divide.ttf 1065353216 1077936128
# 1051372203 (the binary32 quotient of 1.0 and 3.0)
python languages/llvm/run.py languages/llvm/fonts/clang_floating_remainder.ttf 1088421888 1073741824
# 1065353216 (the binary32 remainder of 7.0 and 2.0)
python languages/llvm/run.py languages/llvm/fonts/clang_floating_sqrt.ttf 1073741824
# 1068827891 (the binary32 square root of 2.0)
python languages/llvm/run.py languages/llvm/fonts/clang_floating_fma.ttf 1065353217 1065353214 3212836864
# 2826960896 (the binary32 encoding of -2^-46)
clang -O1 -ffp-contract=on -c -emit-llvm languages/llvm/examples/floating-fmuladd.c -o /tmp/fmuladd.bc
python languages/llvm/build.py /tmp/fmuladd.bc --function floating_fmuladd -o /tmp/fmuladd.ttf
python languages/llvm/run.py /tmp/fmuladd.ttf 1065353217 1065353214 3212836864
# 2826960896 (the contracted expression produces the same result)
python languages/llvm/run.py languages/llvm/fonts/clang_floating_ldexp.ttf 8388608 -1
# 4194304 (the smallest normal binary32 value scaled by 2^-1)
python languages/llvm/run.py languages/llvm/fonts/clang_floating_frexp.ttf 4619004367821864960
# 4605493568939753472 3 (6.5 becomes the binary64 fraction 0.8125 and exponent 3)
python languages/llvm/run.py languages/llvm/fonts/clang_floating_canonicalize.ttf 4286578689
# 4290772993 (the negative signaling NaN becomes quiet with its payload intact)
~~~

`llvm.invariant.start.p0(i64,ptr)` and `llvm.invariant.end.p0(ptr,i64,ptr)`
express immutable-memory regions. Sizes must be constant i64 values, including
`-1` for variable-size storage; zero-size, interior and overlapping regions
are supported. A start descriptor may be unused for a permanent region, or
used directly as the first argument of matching ends in the same function.
An end must use the same size and canonical LLVM pointer operand as its start.
General alias tracing for equivalent pointer expressions is outside this
profile. Pairing and descriptor uses are checked before optional normalization.
See LLVM's [invariant start/end specifications](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-invariant-start-intrinsic).

Descriptors are opaque compiler tokens with no byte storage or allocation
authority. They cannot be returned, loaded through, stored, converted to
integers, merged with select/phi or passed to other functions/intrinsics.
At call sites, `noundef` is supported on descriptors; nonnull/alignment/
dereferenceability contracts on descriptor positions are rejected. Ordinary contracts on the
memory pointer remain effective. An executed marker with poison pointer data
reports `unsupported_poison_invariant`; inactive calls suppress that support
diagnostic. Retained explicit `noundef` contracts still report undefined
behavior for poison arguments.

Region promises are lowered conservatively: markers do not read or write the
memory, change allocation lifetimes, mark mutable objects as checked readonly
storage or transfer pointer authority into their descriptors. Valid programs
can read within a region and write after its matching end. Actual memory
operations retain their existing bounds, lifetime and readonly-global checks;
selected infinite paths retain the block budget. The compiler does not provide
a runtime checker for writes that violate an active immutability promise.
Such violations remain LLVM undefined behavior, and optional LLVM passes may
exploit the promises or remove markers before circuit lowering.

Manifests record `invariant_model: "conservative-regions-v1"`, retained
`invariant_intrinsics`, and static `invariant_regions` / `invariant_ends` counts.
The counts describe checked IR sites, including permanent starts; they are not
runtime token or loop counts. Fields are absent when no markers remain.
`invariant-regions.ll` demonstrates local snapshots, branch-specific ends and
typed pointer storage that becomes writable after an end. The C++ source and
paired Clang text/bitcode exercise dynamically initialized local-static const
scalars and records. Clang `-O1` emits permanent invariant starts alongside
ordinary `__cxa_guard_*` operations. Both lazy initialization and constant values
are shared within a shape; the next shape starts with fresh module state.
Native C++ comparisons use a fresh process for every invocation.

~~~sh
python languages/llvm/build.py languages/llvm/examples/clang-invariant-regions.bc \
  --function invariant_static --max-steps 12 --optimize -o /tmp/invariant.ttf
python languages/llvm/run.py /tmp/invariant.ttf 42 19
# 4949: the first call initializes 49; both calls read that same constant.
python languages/llvm/run.py languages/llvm/fonts/invariant_local.ttf 42 19
# 42 19: snapshot before the end, then a valid write after it.
~~~

Optional check controls use a fixed compiler policy: `llvm.allow.runtime.check`
and `llvm.allow.ubsan.check` return true, enabling every retained check.
`llvm.experimental.widenable.condition()` also returns true, LLVM's default
lowering. The choices are fixed at compilation and do not depend on invocation
inputs, hotness profiles or sampling. LLVM permits other implementations to
choose differently; both outcomes must be valid for uses of these intrinsics.
See LLVM's [runtime-check control](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-allow-runtime-check-intrinsic),
[UBSan control](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-allow-ubsan-check-intrinsic)
and [widenable condition](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-experimental-widenable-condition-intrinsic).

Runtime-check labels must be metadata strings, including empty strings and
LLVM byte escapes. They describe the check at compile time and do not become
glyph values or general runtime metadata support. UBSan kinds must be constant
i8 values. Standard scalar i1 signatures are checked before optional
normalization; metadata nodes, value-as-metadata labels, runtime UBSan kinds,
variadic signatures, indirect intrinsic calls and deoptimization bundles remain
outside the profile. Widenable conditions allow choosing between valid paths;
they do not add a deoptimization runtime.

The defined Boolean results have no operand poison or pointer authority.
Explicit call/result contracts and executed memory/arithmetic operations keep
their usual checks. Enabling a check can reach existing `llvm.trap` or
`llvm.ubsantrap` paths, with fresh state on the next shape. A selected infinite
loop still reports `block_steps`. As elsewhere, optional LLVM optimization may
refine undefined behavior and remove a failing operation before circuit lowering.

Manifests record `check_control_policy: "enable-checks-widenable-true"` and
retained `check_control_intrinsics`. `runtime_check_kinds` preserves canonical
LLVM metadata-string spellings, including `!` and quotes; `ubsan_check_kinds`
records unsigned kind bytes. These fields appear only when used.
`check-controls.ll` demonstrates combined control flags, guarded UBSan shifts
and equivalent fast/slow sums. `check-controls.c` and its Clang text/bitcode
exercise `__builtin_allow_runtime_check`; `-O1 -Xclang -disable-llvm-passes`
retains the frontend intrinsic. The [Clang builtin](https://clang.llvm.org/docs/LanguageExtensions.html#builtin-allow-runtime-check)
also enables all checks by default without hotness/sampling options.

~~~sh
python languages/llvm/build.py languages/llvm/examples/clang-check-controls.bc \
  --function allowed_check --optimize -o /tmp/check.ttf
python languages/llvm/run.py /tmp/check.ttf 5
# 8
python languages/llvm/run.py /tmp/check.ttf 8
# WasmTrap: explicit_trap
~~~

`llvm.vscale` returns the scale when intersecting the selected entry and
containing function's `vscale_range` contracts yields one value. It supports
scalar i1–i128 results and produces poison if the scale does not fit. A
provably overflowing `llvm.vscale` bypasses optional LLVM optimization to
preserve that poison diagnostic. [LLVM vscale semantics](https://releases.llvm.org/22.1.0/docs/LangRef.html#llvm-vscale-intrinsic)

`llvm.experimental.get.vector.length` takes an unsigned scalar count of
i1–i128, a constant i32 vectorization factor (VF) from 1 through 16, and a
constant i1 scalable flag. A fixed query uses VF as the capacity. A scalable
query uses `VF * vscale` when the scale is exact. It can also return the
count directly when every possible scale has enough capacity for it.

The font chooses `min(count, capacity)` before converting to i32. A chosen
length that exceeds i32's unsigned range produces poison. For representable
results, zero count returns zero and nonzero counts make progress. Repeated
calls that subtract the returned length give non-increasing chunks and exactly
`ceil(initial_count / capacity)` loop iterations. This is the deterministic
maximum-chunk choice allowed by [LLVM's vector-length contract](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-experimental-get-vector-length-intrinsic).

Input poison and poison from call-site control promises taint the result.
Unused poison is allowed, `freeze` keeps the existing refinement, and
`noundef` is checked when the call executes. Retained chunk queries record
their overloads in `vector_length_intrinsics`, with `vector_length_policy`
set to `min-count-vf` for fixed queries or `min-count-scaled-vf` when a
scalable query is present. Retained `llvm.vscale` calls record their proven
values in `vscale_values`.

`vector-length.ll` includes 32-bit and 128-bit queries plus an eight-element
sum using the selected lengths in VP loads and reductions. The sum clamps the
requested count to its buffer and processes at most two chunks; its font uses
four block steps to keep circuit expansion bounded. Native LLVM executes the
actual intrinsic and VP loop. Independent scalar C references check the
selection policy and final sum; its two selectors also have Clang font bundles.
Native query tests check LLVM's allowed bounds rather than requiring another
target to choose the same chunk.

~~~sh
python languages/llvm/run.py languages/llvm/fonts/vector_length32.ttf 17
# 4
python languages/llvm/run.py languages/llvm/fonts/vector_length128.ttf 0 1
# 16
python languages/llvm/run.py languages/llvm/fonts/vector_length_sum.ttf 1 2 3 4 5 6 7 8 5
# 15
~~~

`llvm.vector.partial.reduce.add` folds an integer vector into an
accumulator vector. The legacy spelling is `llvm.experimental.vector.partial.reduce.add`.
Both inputs have the same element type and vector kind, and the result matches
the accumulator type. Each vector has 1–16 actual lanes. The source length
must be a positive integer multiple of the result length. Equal lengths
perform ordinary elementwise addition.

For N result lanes, output lane i is `start[i] + values[i] + values[i+N] + …`,
wrapping at the element width. A two-lane accumulator `[100,200]` with source
`[1,2,4,8]` produces `[105,210]`. Groups follow original lane positions rather
than adjacent pairs. Non-power-of-two groups, including three result lanes and
nine source lanes, work at every supported element width from i1 through i128.
The external ABI remains scalar lane registers, with low/high registers for
elements wider than 64 bits.

`llvm.vector.partial.reduce.fadd` uses the same groups for bfloat, binary16,
binary32, binary64, `x86_fp80`, and binary128 and rounds each addition in the destination format.
LLVM leaves the grouping and order unspecified. The compiler chooses
interleaved groups and ascending source lane order. Static denormal modes
apply to each addition. `bfloat-matrices.ll` and its bitcode exercise native-precision
matrix multiplication, padded column storage, transposition, and partial sums.
[LLVM partial reduction intrinsics](https://releases.llvm.org/23.1.0/docs/LangRef.html#vector-partial-reduction-intrinsics)

Poison and virtual pointer authority stay local to each output's accumulator
and contributing source lanes. An unrelated poisoned lane does not taint a
selected result. Unused poison is allowed, and `freeze` uses the existing
fixed-zero refinement. Call-site `noundef` promises still apply to complete
vector operands. Scalar additions count toward `max_lowered_instructions`.
Ordinary lane, gate and glyph limits also apply. Used overloads appear in
`partial_reduction_intrinsics`. The compiler checks shapes before optional
LLVM normalization.

LLVM 20 native differential tests execute the experimental integer intrinsic,
including odd widths, non-power-of-two groups and wide results. LLVM 22 tests
use a scalar reference for the chosen grouping. `partial-reduction.ll` and
`partial-reduction-addresses.ll` have paired bitcode and executable fonts;
`partial-reduction-reference.c` supplies independent scalar C checks compiled
and executed both natively and as fonts.

~~~sh
python languages/llvm/run.py languages/llvm/fonts/partial_sum.ttf 100 200 1 2 4 8
# 105 210
python languages/llvm/run.py languages/llvm/fonts/partial_poison_lane.ttf 42
# 52
python languages/llvm/run.py languages/llvm/fonts/partial_pointer.ttf 42 19 1
# 19
~~~

Vector search supports 1–16 actual lanes. `llvm.experimental.cttz.elts` returns
the first nonzero integer lane, counting from lane zero; an all-zero vector
returns the lane count, or poison when its constant `is_zero_poison` flag is
true. A call-site range contract that poisons this flag also poisons the
result on LLVM 20. LLVM 21 and later reject an out-of-range immediate at
verification.
Its integer result must represent the full lane count. Input and result
integer widths can differ and remain within i1–i128.

`llvm.vp.cttz.elts` searches enabled integer lanes below its runtime i32
explicit vector length (EVL). It returns the first matching lane's original
index, including gaps from disabled mask lanes. If no enabled lane is nonzero,
it returns EVL, or poison when the constant i1 `is_zero_poison` flag is true.
This empty-search rule also applies to zero EVL and all-false masks. Input
elements and scalar results independently support i1–i128, with the result
wide enough to represent the full vector lane count.

Disabled lanes and lanes at or above EVL contribute neither data poison nor
virtual pointer authority. Poison in any enabled data lane taints the result.
An executed poison EVL, or a poison mask lane below EVL, reports
`unsupported_poison_vp_control`. Mask lanes outside EVL are ignored. EVL above
the actual lane count reports `undefined_behavior` before checking mask lanes.
Call-site `noundef` and range promises still apply, including to empty searches.
The overload appears in both `vp_intrinsics` and `vector_search_intrinsics`
unless optimization removes it. This follows LLVM's [predicated element search specification](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-vp-cttz-elts-intrinsics).

`vp-search.ll` includes runtime masks/lengths, wide values/results and ignored
poison tails. `vp-search-reference.c` is an independent scalar C reference;
its Clang IR also runs through the font compiler. LLVM 20's native x86 backend
cannot legalize this VP intrinsic's masks, so native differential tests use
ordinary LLVM comparisons, packed masks and scalar `cttz`, plus the C checks.
Native tests execute only well-defined cases.

~~~sh
python languages/llvm/run.py languages/llvm/fonts/vp_search_first.ttf 7 5 9 0 6 4
# 1
python languages/llvm/run.py languages/llvm/fonts/vp_search_first.ttf 7 5 9 0 4 2
# 2
python languages/llvm/run.py languages/llvm/fonts/vp_search_poison_tail.ttf 7 15 1
# 0
~~~

`llvm.experimental.vector.match` tests each enabled input lane against all
elements of a fixed integer lookup vector. Both vectors have the same element
type and may have different lane counts. The i1 result matches the shape of
the first input. Inactive lanes return zero and ignore poisoned input data.
`llvm.experimental.vector.extract.last.active` returns the highest enabled
lane, or its scalar passthrough when no lane is enabled. Only the chosen data
or passthrough value contributes poison and pointer authority. Integer and
default-space pointer lanes work with callbacks, block labels, typed memory
and virtual integer pointer representations. Floating lanes and passthrough
values preserve their binary16, binary32, or binary64 payload bits.

The masked searches follow the existing masked-memory profile: an executed
call with poison mask controls reports `unsupported_poison_mask`; an inactive
call has no effect. Ordinary lane, gate and instruction limits apply. Used
overloads appear in `vector_search_intrinsics`, unless optimization removes
them. See LLVM's [vector search specifications](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-experimental-cttz-elts-intrinsic).
Five paired text/bitcode examples include pointer and callback selection:

~~~sh
python languages/llvm/run.py languages/llvm/fonts/vector_search_first.ttf 0 0 5 0
# 2
python languages/llvm/run.py languages/llvm/fonts/vector_search_last.ttf 3 5 7 9 5 42
# 7
python languages/llvm/run.py languages/llvm/fonts/vector_search_callback.ttf 10 5
# 70
~~~

Explicitly rejected: external calls/addresses outside the supported library profile,
`available_externally` linkage,
thread-local, partitioned and non-default-space aliases, ifuncs outside the ELF profile below,
unlisted floating arithmetic and conversions, scalable vectors without an exact entry scale,
integer widths above 128 bits, global declarations without definitions except `extern_weak` references, the
module's `__dso_handle` token and the one-byte `std::nothrow` tag,
`externally_initialized`/absolute-address globals, TLS aliases and TLS addresses in global initializers,
dynamic unload, process-exit APIs, unsupported startup-section formats, unlisted
constant expressions, ordinary scalar/vector pointer entry parameters/results and pointer
fields in entry `byval`/`byref`/`sret` storage, pointer/integer casts in default opaque mode,
cross-thread atomic communication, target-specific synchronization scopes,
memory-mapped device I/O, exception handling outside the Itanium C++ profile below,
inline assembly outside the register-only profile,
external variadic calls and platform `va_list` layouts outside x86-64 System V
on Linux, macOS and FreeBSD, Windows x64 and ARM64, Linux AArch64 LP64, PowerPC64 and s390x, PowerPC32 ELF, Linux RV64
LP64/LP64F/LP64D, Apple arm64, Linux i386, Windows x86, wasm32 and wasm64,
Arm AAPCS32, Lanai ELF, m68k ELF, MIPS ELF O32/N32/N64, SPARC ELF, RV32 ELF ILP32/ILP32F/ILP32D/ILP32E, LoongArch ELF, and Hexagon ELF, calling
conventions outside the closed-call profile below, and `inreg` outside the
Windows ARM64 `sret`, Windows x86 variadic vector, Lanai, and MIPS carrier conventions,
unsupported semantic metadata,
partial-object or unproven lifetime markers, and unlisted atomic memory intrinsics.
Vectors above 16 lanes exceed the resource limit. A GEP that selects a lane
within a vector requires byte-addressable lanes. Unlisted intrinsics and
target-specific SIMD intrinsics remain unsupported. Unlisted floating arithmetic,
fast-math flags and floating entry values without
`--float-entry` remain unsupported.
The probability intrinsic's constant `double` operand is a compile-time hint in [0,1].
Operand bundles are supported for `llvm.assume` and for the `"preallocated"`
call protocol below. `llvm.assume` accepts `align`, `dereferenceable`,
`dereferenceable_or_null`, `nonnull`, `noundef`, and `separate_storage`.
`cold` and `ignore` have no runtime effect. Alignment, offset, and size
operands can be runtime integers. Zero and non-power-of-two alignments require
an all-zero address after applying the offset. A zero dereferenceable byte
count accepts a well-defined pointer without checking storage or nullness.
Dereferenceability metadata still requires a positive byte count. Sizes must
fit in 64 bits. Older readers also accept wider constants whose values fit.
`separate_storage` compares allocation provenance, including pointers derived
through different offsets into the same allocation. The optional LLVM passes
are skipped when bundle contracts need runtime checks.
[LLVM assume operand bundles](https://releases.llvm.org/23.1.0/docs/LangRef.html#assume-operand-bundles)

Validation covers all blocks of the selected entry and its direct callees
before optimization, including runtime-unreachable blocks. Uncalled functions
are not compiled. Frontend output depends on version/options: optimized C loops
can introduce `i33` multiplication and shifts, now supported. The original C
examples use `-O0` to retain loops/local memory; `intrinsics.c` and `intrinsics.rs` are compiled
at `-O1` and exercise immutable arrays, copies, lifetimes and checked arithmetic.
Not every LLVM intrinsic/runtime call is lowered.
`state.c` and `state.rs` add optimized saturation, mutable-global calls and
pointer-table/copy examples. Unsupported pointer representations are diagnosed
at execution rather than being presented as ordinary computed values.
`dispatch.c` and `dispatch.rs` add runtime callbacks, copied function tables,
repeated indirect calls and constructor initialization. `constructors.c` is
compiled at `-O0` to retain its explicit startup list: Clang legally folds the
optimized dispatch example's constructors into static initializers.
`aliases.rs` exercises Rust's `!callees` metadata at `-O1` and duplicate-function
merging into an alias at `-O2`. `aliases.ll` combines function/data aliases,
a constructor alias, and a constrained callback table.
`abi.c` and `abi.rs` add large struct returns, nested calls, and callbacks that
write result buffers. The x86-64 Clang variant also exercises implicit `byval`
copies; arm64 frontends often emit explicit caller storage instead.
`bits.c` and `bits.rs` exercise byte swaps, bit reversal, guarded nonzero
assumptions and runtime bit selection. The checked-in Clang variant retains its
frontend intrinsics with LLVM passes disabled, including a probability hint.
`contracts.c` adds boolean load ranges and alignment assumptions with and without
offsets. `contracts.rs` adds optimized boolean and reference loads with semantic
metadata. Both compile at `-O1`; tests also cover Clang with LLVM passes disabled.
`vla.c` adds C99 variable-length arrays and scoped stack restoration at `-O0`
and `-O1`, with a helper call that prevents complete array elimination.
`objectsize.c` adds compile-time bounds over selected arrays, runtime VLA suffix
sizes and fortified memory calls. The unoptimized object-size example retains
the query intrinsic; all copies and fills compute through the memory backend.

## Semantics and execution bounds

Each scalar has data wires and a poison wire. Arithmetic without no-wrap flags
wraps modulo its width. `nsw`/`nuw`, oversized shifts and `exact` violations
produce poison. `select` uses poison only from its chosen arm and condition;
`phi` selects the incoming edge first. `freeze` chooses fixed zero for poison.
Explicit `undef` and unwritten stack bytes are refined to zero, a deterministic
choice permitted by LLVM. This does not model every nondeterministic outcome.
Overflow intrinsics return a wrapped integer and overflow bit; overflow alone
is not poison. Both fields propagate poison from their operands. `or disjoint`
produces poison when the operands share a set bit. Integer `range` attributes
produce poison outside their possibly wrapping interval; `noundef` turns such
poison into an immediate diagnostic. Load `!noundef` is also checked.
Integer `!range` metadata on a load or call applies a union of half-open,
possibly wrapping intervals. Out-of-range results become poison. Loaded-pointer
`!align` violations also produce poison; `!noundef` or a call's `noundef` result
contract makes such poison an immediate undefined-behavior diagnostic.
Loaded-pointer dereferenceability metadata requires a valid live byte span
(or null for `!dereferenceable_or_null`) and diagnoses violations immediately.
`icmp samesign` produces poison when operand sign bits differ, independently
of the comparison predicate. For pointers it checks the sign of the modeled
addresses. It applies to each vector lane. Pointer `samesign` comparisons
bypass the optional LLVM passes because InstCombine can drop the flag while
rewriting the comparison. The manifest records `pointer-samesign`.
[LLVM `icmp` semantics](https://releases.llvm.org/22.1.0/docs/LangRef.html#icmp-instruction)

`bitreverse` and `bswap` preserve operand poison while permuting bit or byte
wires. `llvm.clmul` XORs the partial products and keeps the low bits of the
result. It supports scalar, fixed-vector, and scalable-vector integers from
i1 through i128, with poison propagation per lane.
[LLVM carry-less multiplication](https://releases.llvm.org/22.1.0/docs/LangRef.html#llvm-clmul-intrinsic)

The `expect` intrinsics return their first operand, including its poison;
the expected value and probability are optimization hints rather than value
constraints. Boolean `llvm.assume` reports `trap.undefined_behavior` for an
executed false or poison condition. Untaken branches and inactive calls do not
report assumption failures.
Supported `llvm.assume` bundles are immediate guarantees: invalid non-null,
alignment, dereferenceability or well-definedness assumptions report
`trap.undefined_behavior` only when executed. An alignment offset checks that
the pointer minus the constant offset is aligned. Loaded-value metadata and
assumption guarantees follow the [LLVM 20 contracts](https://releases.llvm.org/20.1.0/docs/LangRef.html#load-instruction).
Saturating arithmetic clamps overflow to the appropriate signed or unsigned
bound instead of producing poison. Saturating shifts still produce poison if
their unsigned shift amount is greater than or equal to the integer width.
Non-power-of-two shifts use a padded barrel shifter and retain the original
LLVM width for poison checks and arithmetic sign extension. Funnel shifts reduce
the count modulo the actual width, including `i33`; counts are not rounded to a
power of two. Integer widths and wide-register adapters do not change the
operation-level GSUB execution model.
GEP indices are truncated or sign-extended to the index width in the data
layout before scaling. Default-space pointers use 32-bit or 64-bit
representations with index widths from 1 to the pointer width.
For `p:64:64:64:32`, GEP updates the low 32
bits and preserves the upper 32 bits. Object sizes must fit the signed index
range. The manifest records `pointer_width: 32` for four-byte pointers and a
nondefault `pointer_index_width`. LLVM readers older than 22 bypass the optional
passes when the index is narrower than the representation to avoid an LLVM 20
InstCombine crash. The manifest records `narrow-pointer-indices`.
[LLVM data layout](https://releases.llvm.org/22.1.0/docs/LangRef.html#data-layout)

LLVM 23's `pz` and `po` data-layout flags select all-zero and all-ones null
representations for default-space pointers. Typed nulls, including pointer
fields in `zeroinitializer` aggregates, use the selected encoding. Virtual
pointer casts observe those bits without granting allocation authority. A
`po` layout skips the optional LLVM passes, with manifest reason
`nonzero-null-pointer`. LLVM 23.1 can fold constant casts such as
`ptrtoint (ptr null to i64)` to zero during assembly. Lowering sees the
resulting integer literal in that case.
[LLVM 23 data layout](https://releases.llvm.org/23.1.0/docs/LangRef.html#data-layout)

LLVM 23 byte types (`bN`) support raw loads, stores, and SSA transport for
widths from 1 through 256 bits. Scalar, vector, and aggregate memory copies
preserve pointer payloads, per-bit poison, byte order, and allocation padding.
Sub-byte vector lanes pack together in memory, and invalid padding bits on a
load poison only payload bits in the same byte. `freeze` refines poison bits
to zero and keeps defined bits. Atomic loads and stores use the existing atomic
alignment and ordering rules. `byte-memory.ll` and its LLVM 23.1.7 bitcode copy
a function pointer in two `b32` pieces and exercise signed and wide scalar byte
literals. `byte-packed-memory.ll` and its bitcode show packed `b2` lanes and a
`b9` scalar. Entry byte values use the existing integer registers at their
original bit widths.

Byte `bitcast` instructions in text IR can reshape lanes and preserve ordered
pointer parts. A cast to a number discards pointer provenance. A cast from
incomplete pointer parts supplies no allocation authority. Numeric views of
tagged pointer bytes use the virtual pointer model. Scalar symbolic pointer
constants can be cast to bytes in text IR and through the direct bitcode reader.

Native bitcode with byte cast instructions or compact byte literals uses an
LLVM 23-compatible disassembler when running with LLVM 20 or 22 bindings.
Install `llvm-dis-23` or a compatible `llvm-dis` on `PATH` for those inputs.
The importer validates the disassembled IR through the usual text path.
`byte-bitcasts.ll` and `byte-packed-literals.ll` include LLVM 23.1.7 bitcode
examples. Byte modules bypass optional passes because the reader uses distinct
integer carriers to preserve byte type identity.
[LLVM 23 byte bitcasts](https://releases.llvm.org/23.1.0/docs/LangRef.html#bitcast-instruction)

`nuw` checks unsigned preservation at truncation, scaling, and
every addition. `nusw` checks signed truncation, scaling, and accumulation of
the byte offsets. It also checks each addition of a signed offset to the current
unsigned address. `inbounds` adds allocation bounds and includes `nusw`.
Violations produce pointer poison independently in each vector lane. These
checks use the module's modeled addresses and preserve the base pointer's
allocation authority. The compiler bypasses the optional LLVM passes for
standalone no-wrap flags because InstCombine can change these checks when it
rewrites pointer arithmetic as integer operations. The manifest records
`gep-no-wrap`. [LLVM GEP semantics](https://releases.llvm.org/22.1.0/docs/LangRef.html#getelementptr-instruction)

GEP indices into a vector use the packed element store size, while array indices
and the first object index use allocation size. For example, lane one of
`<2 x i24>` is three bytes after lane zero even when a scalar i24 allocation
occupies four bytes. Nested arrays/structures retain their own padded strides
and field offsets. This also applies to constant GEP relocations and vectors
of over-aligned default-space pointers. Indexing into non-byte-addressable
vector lanes is explicitly rejected before optional LLVM optimization.

LLVM 20 InstCombine can misfold a scalar load through an indexed vector GEP
when the element's scalar allocation size differs from its packed store size.
The native reproducer with i16 ABI alignment 32 bits loads lane one as 11;
the optional LLVM pass pipeline incorrectly folds it to 7. The compiler
conservatively skips that pipeline when such a GEP occurs in the used graph.
The manifest reports `optimized: false` and
`optimization_skipped: {"reason": "overaligned-vector-gep"}` when optimization
was requested. Circuit folding and sharing still run. Tests use unoptimized
native LLVM as the oracle for this upstream optimizer issue.

Vector operations preserve poison per lane. An out-of-range `extractelement`
returns poison; an out-of-range `insertelement` poisons the whole result vector.
Shuffle mask `poison`/`undef` entries poison the corresponding output lanes.
A vector mask selects poison independently in each lane; a scalar condition
selects a whole vector. `freeze` refines each poison lane to zero. Vector division
or remainder faults if any executed lane has a zero divisor or signed MIN/-1,
even when only another lane of the result is consumed. An untaken block does
not execute its vector operations. Integer reductions wrap at lane width and
propagate poison from any input lane.
Integer/vector bitcasts place lane zero at the low end on little-endian targets
and the high end on big-endian targets. Each destination lane receives poison
from overlapping source lanes. Fixed-vector loads and stores use the same bit
order for integer lanes, including lanes that share a byte. The accessed span
rounds up to a whole byte, with unused high bits set to zero. Vector allocation
stride and alignment follow LLVM's data layout. Raw byte copies preserve the
poison and virtual pointer provenance of each contributing lane. When packed
vector memory is used, the compiler skips the optional LLVM passes because they
can widen a byte copy and merge the state of independent lanes. The manifest
records `packed-vector-memory`. Scalable source types are rejected before
LLVM's fixed-size layout APIs are called.
See the [LLVM 20 vector rules](https://releases.llvm.org/20.1.0/docs/LangRef.html#vector-operations).

Internal pointer vectors carry finite object identities, byte offsets and poison
per lane. Vector GEPs broadcast scalar operands and operate independently on
vector operands, retaining the scalar no-wrap and inbounds checks.
Pointer equality, extraction/insertion, shuffles, selects, phis and internal
calls preserve these identities. `freeze` refines poison pointers to null.
Ordinary and masked pointer-vector memory retains opaque pointer-byte
provenance, including function pointers used for finite indirect dispatch.
Pointer/integer casts and ordered pointer comparisons use virtual-pointer mode.
These vector operations use default-space pointers and the entry ABI carries
numeric values.

Atomic instructions execute sequentially within one fresh module instance per
shape. There are no other LLVM threads, signal handlers or shared external
memory in this execution model. Default-scope and `syncscope("singlethread")`
operations are accepted. The compiler checks the memory orderings. Volatile loads,
stores, read-modify-write operations, and compare-exchanges keep their program
order on modeled memory, including under optional optimization. Fences have no additional effect
in this closed single-thread model. This does not implement communication or
synchronization between threads or shaping invocations. Manifests identify the
model with `atomic_memory_model: "single-thread-per-shape"`.

Atomic scalar loads, stores, and exchange support i8/i16/i32/i64/i128,
default-space pointers, and binary16, binary32, and binary64. Bitwise
floating atomic loads, stores, and exchange preserve signed zeros and
NaN payloads. Atomic loads and stores also accept fixed vectors of these scalar
types and packed integer lanes in text IR and bitcode on LLVM 20 and LLVM 22.
The total vector width must be a power of two and at least eight bits. On LLVM 20,
the compiler verifies a copy of the module with the vector atomic qualifiers
removed, checks the original atomic rules, and lowers the original instructions.
It skips the optional LLVM passes for these modules. The corresponding manifest
reason is `vector-atomic-verification`.
Whole-value atomics require alignment at least their store size.
Runtime addresses must satisfy
the stated alignment and ordinary bounds/lifetime checks. Integer RMWs support
`xchg`, `add/sub`, `and/nand/or/xor`, signed/unsigned `min/max`, `uinc_wrap`,
`udec_wrap`, `usub_cond` and `usub_sat`; arithmetic wraps at the operand width.
RMW returns the original value. Compare-exchange returns `{old, success}` and
writes only when the compared values match. Weak CAS uses the permitted
no-spurious-failure refinement. Pointer exchange/CAS retain opaque identities
and provenance, including pointers later used for finite indirect calls.
RMW/CAS targets must be writable in this subset, including failed comparisons.
Executed atomic data operands and observed memory values must be non-poison;
otherwise shaping reports the support diagnostic `unsupported_poison_atomic`.
Untaken operations do not access memory or report that diagnostic. Atomic-load
result metadata still uses the existing promise/poison rules.
[LLVM 22 atomic loads](https://releases.llvm.org/22.1.0/docs/LangRef.html#load-instruction)
[LLVM 22 atomic stores](https://releases.llvm.org/22.1.0/docs/LangRef.html#store-instruction)

Floating `atomicrmw fadd`, `fsub`, `fmin`, and `fmax` support binary16,
binary32, and binary64 scalars and fixed vectors of power-of-two total width.
Each lane uses the corresponding arithmetic or extrema operation. The entire
access uses the vector's alignment, and the instruction returns its previous
raw value. The computation applies static denormal modes or the dynamic x86
controls. In
`strictfp` functions the update uses the current rounding mode and sets
sticky masked IEEE flags. Strict extrema quiet signaling NaNs and raise
invalid. Strict floating updates support IEEE output denormals and dynamic
x86 FTZ.
[LLVM atomic RMW](https://releases.llvm.org/20.1.0/docs/LangRef.html#atomicrmw-instruction)
[LLVM strict atomic expansion](https://github.com/llvm/llvm-project/blob/main/llvm/lib/CodeGen/AtomicExpandPass.cpp)

Both readers accept `fminimum` and `fmaximum` for the same scalar and
fixed-vector values in text IR and bitcode. LLVM 20 carries the exact opcode
through import with instruction metadata. These operations propagate a NaN
from either operand as a quiet NaN and order negative zero below positive zero.
In `strictfp` functions, signaling NaNs raise invalid and quiet NaNs leave
the existing flags intact.
[LLVM 22 floating atomic extrema](https://releases.llvm.org/22.1.0/docs/LangRef.html#atomicrmw-instruction)

LLVM 23's `fminimumnum` and `fmaximumnum` choose the number when exactly
one operand is NaN, including a signaling NaN. The original memory value
is returned unchanged. In `strictfp` functions a signaling NaN still raises
invalid. The numeric extrema also preserve the ordering of signed zeros.
LLVM 20 and 22 import both operations from text and bitcode.

The floating arithmetic and extrema RMWs accept `elementwise` on fixed
vectors. The total width must be a power of two. The stated alignment must
cover one lane, and the ordering must be `monotonic`, `acquire`, `release`,
or `acq_rel`. In the closed execution model the lanes run in ascending
index order. Sticky exception flags accumulate across the lanes, and an
observed LoongArch cause register reflects the last lane. The
`atomic-number-extrema.ll` example exercises a vector at a lane-aligned
address and comes with LLVM 23.1.7 bitcode.
[LLVM 23 atomic RMW](https://releases.llvm.org/23.1.0/docs/LangRef.html#atomicrmw-instruction)
[LLVM 23 elementwise atomics](https://releases.llvm.org/23.1.0/docs/LangRef.html#elementwise-atomic-operations)

LLVM 23 vector integer RMWs apply the corresponding scalar arithmetic or
bitwise rule independently to each lane. Whole-vector forms also support
packed integer lanes when the total bit width is a power of two of at least
eight bits. Elementwise exchange copies integer, default-space pointer,
bfloat, binary16, binary32, binary64, and binary128 lanes bit for bit. It returns the old lanes and
preserves pointer identities for subsequent loads and indirect calls. The
`vector-atomic-rmw.ll` and `fp128-vector-memory.ll` examples and their LLVM
23.1.7 bitcode run with LLVM 20 and 22. The compiler skips optional LLVM passes for these RMWs and records
`vector-atomic-rmw` in the manifest unless another skip reason applies.

Masked vector memory performs one guarded access per enabled lane. Disabled
lanes do not read or write memory, including outside an allocation, through a
null/poison base, or to a readonly object. Masked loads use passthrough values
for disabled lanes; masked stores preserve the corresponding memory. Enabled
lanes retain ordinary pointer, bounds, readonly
and stored-poison checks. Contiguous masked load/store alignments must be
constant positive powers of two; the base alignment is checked when any lane
is enabled, rather than imposing that alignment on every lane address.
Expand-load and compress-store use an execution-time prefix count: enabled lanes
consume/write consecutive scalar slots, skipping disabled lanes without moving
the memory cursor. These packed operations allow unaligned byte addresses.
Contiguous and packed masked memory accept standard integer widths, pointers,
bfloat, binary16, binary32, binary64, and binary128 with no scalar allocation padding.
For `x86_fp80`, the compiler uses ten stored bytes per lane, consistent with the
LangRef's vector-load equivalence. LLVM 23's masked memory scalarizer uses scalar
GEP offsets, which can advance by 16 bytes on x86. `x87-lanes.ll` checks the
stored bytes by reading them with an ordinary vector load.
[LLVM masked vector memory](https://llvm.org/docs/LangRef.html#masked-vector-load-and-store-intrinsics)

Gather/scatter accept those types and odd integer widths. They access each lane through its scalar
address, and addresses may refer to different allocations. Floating loads and
stores preserve the payload bits. An explicit alignment is a power of two.
Loads and stores check the base when any lane is enabled. Gathers and scatters
check the address of each enabled lane. A zero legacy gather or scatter
alignment uses the scalar payload type's ABI alignment. Scatter writes in ascending
lane order, so the highest enabled lane wins when destinations overlap. The
`half-masked-memory.ll` demo exercises all six operations with raw binary16
payloads and an indexed address that can be masked off. All existing
memory/gate/block budgets still apply.

LLVM 22 uses a pointer argument's `align` attribute for masked loads, stores,
gathers, and scatters. With no attribute, the compiler uses one-byte alignment.
Both supported readers compile the three-argument form in text IR and bitcode.
With LLVM 20, the compiler removes the `immarg` attribute the reader inserts
on the mask from the older signature.
For legacy text IR and string-table bitcode, the compiler preserves the
original alignment operand before LLVM 22 can upgrade the call. It validates
the operand and applies it only when a lane is enabled. Call-site contracts
such as `noundef` are retained and checked whenever the call executes.
The compiler bypasses its optional optimizer for masked calls with trapping
call-site contracts.
[LLVM 22 masked memory](https://releases.llvm.org/22.1.0/docs/LangRef.html#masked-vector-load-and-store-intrinsics)
[LLVM 22 auto-upgrade](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.0/llvm/lib/IR/AutoUpgrade.cpp#L5137-L5194)

Poison memory masks are explicitly outside this subset and report
`WasmTrap: unsupported_poison_mask` when executed. This is a support diagnostic,
not an LLVM undefined-behavior classification. `freeze` can make a mask
well-defined; the compiler's fixed-zero refinement then disables poison lanes.
Call-site `noundef` contracts still apply even when all memory lanes are off.
The pure vector-compress intrinsic uses no memory: it packs selected values
into low lanes, fills the suffix from the same output positions in passthrough,
and poisons the entire result if any mask lane is poison. It accepts all
supported integer lane widths and default-space pointers. Undefined values retain the compiler's general
fixed-zero refinement policy.
See [LLVM masked memory](https://releases.llvm.org/20.1.0/docs/LangRef.html#masked-vector-load-and-store-intrinsics)
and [vector compress](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-experimental-vector-compress-intrinsics).
Indexed accesses follow [LLVM gather/scatter](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-masked-gather-intrinsics).

Standard byte-library declarations lower to bounded byte circuits, using the
existing memory budget. Copies and fills retain the intrinsic implementation's
bounds, overlap, poison and pointer-provenance handling, and return the original
destination pointer. Searches and string comparisons inspect bytes in order,
stopping at a match, a differing byte, a terminator or the supplied bound.
`memchr` returns a finite pointer to the first match, usable by later loads or
pointer equality; a miss returns null. A search or string length can finish
before a very large bound. A scan that needs an unavailable byte reports invalid
memory; it never silently truncates. `memcmp`/`bcmp` additionally validate both
complete requested spans, even if the first pair differs.

`strchr` and `strrchr` return the first and last matching character pointers,
respectively, or null on a miss. Both include the terminating NUL in the search,
convert the character argument to its low byte, and validate the string through
its terminator. They never search bytes after that terminator.

`strchrnul` returns the first character match or the terminating NUL and
validates the string through that terminator. Its character argument is
converted to a byte. `memrchr` validates its requested span and searches it
backward, returning the last matching byte or null.
`strstr` finds the first occurrence of a NUL-terminated needle, and `memmem`
finds the first occurrence of a sized byte sequence, including embedded NULs.
Both return the original haystack pointer for an empty needle and null on a
miss. `memmem` validates both requested nonempty spans. `strstr` validates
the needle through its terminator and reads the haystack through the first
match or its terminator. A match retains the haystack pointer's allocation
provenance. Substring comparisons count against the existing lowering budget. The
`clang-substring-search.ll` demo packs four one-based match positions, using
zero for null results. [GNU C Library search functions](https://sourceware.org/glibc/manual/latest/html_node/Search-Functions.html)

`strspn` counts the initial bytes in the accepted set, and `strcspn` counts
the initial bytes outside the rejected set. `strpbrk` returns a pointer into
the source at the first set member, or null on a miss. These functions validate
the bounded, NUL-terminated set string and scan the source through the first
deciding byte or its terminator. Their membership checks use the existing
instruction and memory budgets. The `clang-string-spans.ll` demo retains all
three calls from Clang `-O1`.

`strcpy` and `stpcpy` copy through the first NUL. `strncpy` and `stpncpy`
write exactly the supplied byte count, padding with zeros after a short source;
if the bound is reached first, no terminator is added. Source bytes after a NUL
are never inspected, including while padding a larger destination. The complete
destination span must be live and writable. Overlap between the source bytes
read and destination bytes written reports `trap.string_overlap`, including
identical pointers on a nonempty copy and overlap confined to padding.
`strcpy`/`strncpy` return the original destination; `stpcpy` returns its copied
terminator; `stpncpy` returns the first padding byte or the destination plus
the bound when truncated. A zero bounded count performs no memory accesses;
explicit declaration and call contracts still apply. These operations share
the existing byte, instruction and gate budgets and diagnose unavailable bytes
instead of silently truncating. See the Linux man-pages definitions for
[search](https://man7.org/linux/man-pages/man3/strchr.3.html),
[copy](https://man7.org/linux/man-pages/man3/strcpy.3.html) and
[padded copy](https://man7.org/linux/man-pages/man3/strncpy.3.html).

`strcat` and `strncat` first locate the destination's terminating NUL, then
append source bytes and a new terminator, returning the original destination.
`strncat`'s count limits source characters; it neither pads to that count nor
includes the terminator in the count. An early source NUL therefore permits
a very large count when the actual result fits. Even a zero count requires
a terminated destination and writes its terminator; it does not read the source.
Both scans and appended writes retain the ordinary glyph-memory diagnostics.
See [concatenation](https://man7.org/linux/man-pages/man3/strcat.3.html) and
[bounded concatenation](https://man7.org/linux/man-pages/man3/strncat.3.html).

The six `__NAME_chk` string variants use the same operations with an additional
final `size_t` destination-size argument. `__strcpy_chk`/`__stpcpy_chk` require
room for the source and its NUL, `__strncpy_chk`/`__stpncpy_chk` check the entire
padding count, and `__strcat_chk`/`__strncat_chk` include the existing prefix
and final terminator. Overflow reports `trap.buffer_overflow` and disables
all writes of that operation; poison size arguments report undefined behavior.
The supplied size is an additional check: actual allocation bounds still apply.
Like the fortified memory profile, signatures use `ccc` and pointer-width
`size_t`. Builtin controls, declaration contracts, finite indirect dispatch and
supplied definitions are retained. No host libc call runs during shaping.
These entry points follow [glibc fortification](https://sourceware.org/glibc/manual/latest/html_node/Source-Fortification.html).

Comparison results follow the C library contract: `memcmp`, `strcmp` and
`strncmp` return the unsigned-byte difference at the first mismatch, with the
required negative/zero/positive sign. Their exact nonzero magnitude is not
portable and need not equal the host library's value; differential tests compare
signs. `bcmp` returns zero for equality and one otherwise. Examined poison bytes
are explicitly outside the scanning subset and report `unsupported_poison_bytes`;
unread tail bytes do not cause that diagnostic. Opaque pointer bytes cannot be
inspected as characters, but plain library copies retain their provenance.
Direct and finite indirect declarations with the standard signature are recognized; custom
defined functions with these names execute their bodies. Calls marked
`nobuiltin` are rejected. A callee's `nobuiltin`, or caller/declaration
`"no-builtins"` and `"no-builtin-NAME"` attributes, disable builtin recognition
unless the call explicitly opts in with `builtin`. Declaration and call-site contracts
still apply, including `noundef` on unused results and arguments. Other external
calls/addresses outside the supported profile remain unsupported. Numeric pointer views require
the virtual pointer mode described below.
If a module defines a recognized byte-library or fortified-memory function,
the compiler bypasses optional LLVM passes: LLVM's libcall simplifier otherwise
can replace its custom body with assumed libc behavior. Circuit folding still
runs. The manifest reports `optimized: false` and `optimization_skipped` with
the reason and affected definitions when optimization was requested.

Three-way integer comparisons return exactly -1, 0 or 1 at the selected result
width. Input widths and result widths can differ; vector forms compare each
lane independently and preserve poison in that lane. Rust's optimized slice
ordering example emits both `memcmp` and `llvm.scmp.i8.i64`.

Active division/remainder by zero or signed MIN/-1, poison control conditions,
invalid/unaligned accesses, executed `unreachable`, and poison across supported
`noundef` contracts produce diagnostic flags. Returned poison reports
`trap.poison_result`. Poison stored to memory is preserved. An unchosen
branch's division or memory fault does not fault the run.

`--optimize` allows LLVM's legal refinements before lowering, including changes
on undefined executions. Diagnostics describe the normalized program; this is
not a full source UB sanitizer. Unsupported ABI/semantic attributes are rejected.
Optimization promises that do not change the implemented behavior are not
exploited by the circuit backend.
The optional optimizer uses the module's target triple. With an unspecified
triple it uses the host target. If LLVM has no matching target, the manifest
records `target-unavailable` and circuit lowering proceeds directly.

Memory uses disjoint finite allocation identities and signed 64-bit byte
offsets. Loads/stores compare addresses against candidate slots and multiplex
bytes in the circuit. Both little-endian and big-endian layouts support 32-bit
or 64-bit default-space pointers and index widths from 1 to 64 bits. When a
recognized big-endian triple omits its layout, the compiler uses the LLVM
target layout. Big-endian fonts set the manifest's `byte_order` to `"big"`.
Linux AAPCS64, ELF AAPCS32, Lanai ELF, m68k ELF, MIPS ELF, PowerPC32 ELF, Linux PowerPC64,
Linux s390x, and SPARC ELF support big-endian variadic layouts. The other
supported platform-specific layouts use little endian.
[LLVM data layout](https://releases.llvm.org/22.1.0/docs/LangRef.html#data-layout)

Nonempty accesses through one-past pointers are invalid. Frames release their allocations
at return. Internal calls may return pointers to caller/global storage; returning
a pointer to an expired local does not keep that allocation alive. Dereferencing
it reports `trap.invalid_memory`. Object sizes remain available for permitted
pointer arithmetic/comparison after deallocation.

Typed loads/stores use LLVM's store size, independently of allocation size and
GEP stride. For example, an `i32` still writes four bytes when its ABI allocation
spacing is eight bytes. Scalar and pointer accesses exclude alignment padding;
aggregate fields retain LLVM's offsets/strides, and padding does not contribute
poison to a loaded field. Global initializers preserve the complete allocation,
including padding outside the typed store span. Zero-byte globals and stack
allocations have an aligned base and an extent of zero. They consume no byte
capacity, including when the element stride is zero and the allocation count
is supplied at runtime. Empty aggregate accesses still check the address and
the object's lifetime.

Modules without an explicit data layout use
`e-p:64:64-i64:64-n8:16:32:64` for both circuit lowering and optional LLVM
optimization. Keeping these stages consistent preserves wide-integer array
strides and structure offsets. Explicit source layouts are retained.

`byval(T)` makes a private byte copy at each call, preserving padding, poison
and pointer provenance. The callee's stores change that copy; pointers contained
inside it still refer to their original pointees. The hidden copy belongs to
the caller's frame and stays alive until that caller returns, including when a
callee returns its address. Such copies consume the shared memory budget;
bounded repeated calls can exhaust it even when the source object is small.
Entry `byval` storage is constructed directly from the flattened input fields and is
already private.

`byref(T)` on closed fixed-arity calls preserves pointer identity and uses the caller's existing storage.
Active calls with a nonempty type check that its LLVM store span is readable
and meets any explicit alignment promise. A `byref` entry receives flattened
initial field values in invocation-local storage, recorded under `entry_abi.byref`.
Closed fixed-arity calls also accept `nest` for an explicit static-chain pointer.
See the [LLVM parameter attribute definitions](https://releases.llvm.org/22.1.0/docs/LangRef.html#parameter-attributes).

`alloca inalloca` reserves an outgoing argument slot at the instruction.
A closed fixed-arity call or invoke with `inalloca(T)` checks that the pointer
is the base of the caller's newest live, unused argument slot and that it has
room for `T`. A `musttail` thunk forwards its incoming slot as part of the same
call. The slot's passed bytes become undef when the call returns or unwinds.
The stack reservation persists until `llvm.stackrestore` or caller return.
Clang's Win32 C++ `inalloca` output uses the four-byte pointer layout.
The optional LLVM optimization pipeline is bypassed to preserve the
order of outgoing and intervening allocations. See [LLVM's InAlloca design](https://llvm.org/docs/InAlloca.html).

`llvm.call.preallocated.setup` opens a scope of typed caller argument slots.
`llvm.call.preallocated.arg` selects a slot by its index among preallocated
parameters. Closed fixed-arity calls and invokes with the `"preallocated"`
operand bundle pass their corresponding slots directly. Setup scopes nest in
stack order, and the bundled call or `llvm.call.preallocated.teardown` ends
the scope and invalidates its pointers. A `musttail` thunk forwards its
incoming slots. Types, pointer identity, and token order are checked. The
optional LLVM optimizer is bypassed to preserve the setup and cleanup operations.
See the [LLVM preallocated intrinsics](https://releases.llvm.org/22.1.0/docs/LangRef.html#llvm-call-preallocated-setup-intrinsic).

Closed fixed-arity calls match `swiftself`, `swiftasync`, and `swifterror`
independently of their other ABI attributes. A `swifterror` alloca holds a
caller-owned error value. Calls forward the slot and write back its result
on normal return. An unwind preserves the value from before the call.
`llvm.swift.async.context.addr` returns the current activation's writable
context slot. It starts with the `swiftasync` argument or null and expires
with the frame. A `musttail` call can forward the incoming error slot or pass
an explicit context to the next activation.
See the [Swift parameter attributes](https://releases.llvm.org/22.1.0/docs/LangRef.html#parameter-attributes)
and [async context intrinsic](https://releases.llvm.org/22.1.0/docs/LangRef.html#llvm-swift-async-context-addr-intrinsic).

`sret(T)` passes caller-owned result storage through ordinary bounded pointer
memory. Calls check that the result span is live and properly aligned, even if
the callee never writes it. A nonempty result span must be writable. Direct and
indirect signature checks compare ABI attribute positions and pointee types
and declared `byval`/`byref` alignments. Mismatched direct calls fail compilation,
and incompatible indirect targets cannot dispatch.

For an `sret` entry, the adapter allocates result storage before execution,
passes its hidden pointer, then reads its scalar leaves after return. For a
`byval` entry, input fields flatten in structure/array element order. Manifests
record parameter paths and `entry_abi` storage types/sizes. This interface follows
the LLVM storage type: Rust often emits `sret([24 x i8])` for a three-word struct,
so that entry returns 24 byte outputs rather than three inferred 64-bit fields.
The Clang example emits a named three-`i64` struct and returns three fields.
Internal ABI storage can contain pointers. Entry adapters accept integer leaves
and opt-in floating leaves. Empty `byval`, `byref`, and `sret` storage contributes
zero input or output registers. ABI storage must fit within the byte budget.

Globals occupy byte objects with LLVM ABI padding. Initial
data is parsed from LLVM-verified constants, never from program input/output
mappings. Loads and copies from globals use the same circuits as stack memory.
A guarded write to constant storage reports `trap.readonly_memory` only when
the write executes. Externally supplied storage remains unsupported. Relocations
to defined globals/functions and constant GEPs are supported, including forward
references and cyclic graphs. Function addresses use a separate finite identity
space from data allocations; they cannot be dereferenced as data memory.

Defined `thread_local` globals have a fresh instance on every shape. Calls and
module constructors within that invocation share the instance, so updates made
by one helper are visible to later helpers. Scalar integers through i128,
arrays/structures, null pointer slots and ordinary data/function-address
initializers use the existing memory, readonly, alignment and bounds rules.

The general-dynamic default, `localdynamic`, `initialexec` and `localexec` storage
models all resolve to invocation-owned objects. Manifests record the original
models in `thread_local_globals` and set
`thread_local_storage: "fresh-per-shape"`. `llvm.threadlocal.address.p0` accepts
a directly referenced, defined TLS global and returns its address in this
context. These semantics follow LLVM's [TLS model definitions](https://releases.llvm.org/20.1.0/docs/LangRef.html#thread-local-storage-models)
and [thread-local address intrinsic](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-threadlocal-address-intrinsic).

External TLS declarations, aliases of TLS storage, and TLS addresses embedded
in global constant initializers are rejected before optional optimization.
Initialize pointers to TLS objects during execution, as in `tls_pointer`.
Unlisted TLS initialization/destruction runtimes and cross-thread communication
remain outside the closed-module profile. Shaping creates no host threads and
retains no TLS state between invocations.

`thread-local.ll` exercises shared calls, source storage models and checked
array offsets. `thread-local.c` adds actual Clang TLS counters, pointer slots
and function-pointer callbacks. Native tests run each reference call on a fresh
OS thread; the native shared-library oracle uses general-dynamic storage for
explicit source models, preserving their per-thread value semantics.

~~~sh
clang -std=c11 -O1 -Xclang -disable-lifetime-markers -fno-discard-value-names \
  -S -emit-llvm languages/llvm/examples/thread-local.c \
  -o languages/llvm/examples/clang-thread-local.ll
python languages/llvm/run.py languages/llvm/fonts/tls_chain.ttf 5
# 1215
python languages/llvm/run.py languages/llvm/fonts/clang_tls_pointer.ttf 1 5
# 11124
~~~

Numbered globals/functions/aliases retain distinct canonical LLVM identities.
`@0`, named `@"0"`, and named `@"@0"` do not share lookup/cache entries. To select
a numbered entry, use `--function @0`; numbering follows LLVM's canonical printed
module. Quoted identifiers select numeric-looking named entries. Bare names keep
their usual behavior, including preferring an actual named function `0` over a
numbered slot when both exist.

**Each shaping run is a fresh module instance.** Mutable globals start at their
declared initializers, then all calls, branches and bounded loop iterations
share their guarded updates. A subsequent `NativeFont.invoke` starts over.
Global state is not persisted in the host between shapes. Manifests for these
programs record `global_state: fresh-per-shape` and their mutable globals.
Native differential tests either reset the reference globals before each
invocation or use entry functions that initialize their own state.

Constructors run after global storage initialization and before the entry call,
sharing the same guarded global memory. `llvm.global_ctors` entries must name
defined, nonvariadic `void()` functions using `ccc`. Unsigned 32-bit priorities
run in ascending order. Equal priorities preserve array/discovery order as one
legal choice; LLVM does not specify their relative order. A non-null associated
symbol must refer to a global or function definition retained in this module.
External/link-time COMDAT selection is outside this closed-module model.

Rust-style initializer tables are also recognized in `.init_array`,
`.init_array.N` (numeric priority), `__DATA,__mod_init_func` and
`__DATA_CONST,__mod_init_func`. These must be immutable, default-space pointer
cells or pointer arrays naming defined `void()` functions. Unsuffixed sections
use priority 65535. Known unsupported families such as legacy `.ctors`/`.dtors`,
`.preinit_array`, `.CRT$X*` and initializer-offset tables are rejected instead of
being silently ignored.
Mach-O startup/finalizer sections with extra type flags are explicitly rejected.
Section attributes are parsed outside quoted global names and initializer data.
LLVM linker metadata globals cannot be accessed as ordinary runtime storage.
Constructor faults, call limits and block limits invalidate the whole result.

After a normal entry return, the font captures its SSA or `sret` output, drains
TLS callbacks and ordinary exit callbacks, runs module destructors, and drains callbacks registered
by those module destructors. Cleanup shares glyph memory with the entry, while
its later stores cannot change the captured return value. An executed trap or
`abort` stops cleanup and suppresses the output; a subsequent shape starts fresh.
`llvm.global_dtors` uses the same retained-symbol and defined `void()`/`ccc`
requirements as constructors, with descending unsigned priorities. Equal
priorities use reverse discovery order. Immutable `.fini_array`, `.fini_array.N`,
`__DATA,__mod_term_func` and `__DATA_CONST,__mod_term_func` cells/arrays follow
the same profile; pointer arrays run backwards. Native section tables should
use pointer alignment (8 bytes) to avoid linker padding being treated as callbacks.
See [LLVM module destructors](https://releases.llvm.org/20.1.0/docs/LangRef.html#the-llvm-global-dtors-global-variable).

The runtime declarations are `i32 @__cxa_atexit(ptr callback, ptr argument,
ptr dso)`, `void @__cxa_finalize(ptr dso)` and `i32 @atexit(ptr callback)`, using
`ccc`. Registration returns zero on success. Callbacks must be address-taken,
defined `ccc void(ptr)` or `ccc void()` bodies respectively; aliases share the
resolved function identity. Invalid, poison, data, offset, wrong-signature or
external callbacks report `trap.invalid_destructor` when registered. All callback
bodies are validated before optimization. The supported runtime declarations
can themselves participate in ordinary finite indirect calls; custom definitions
retain their bodies and bypass LLVM library simplification.

Finalization selects the matching DSO, or every pending entry for a null handle,
in reverse registration order. Entries are consumed before invocation, so
repeated or nested finalization cannot call an entry twice. New matching
registrations run before older pending entries. Other DSOs remain pending.
Plain `atexit` registrations use a null handle in this profile. Poison handles
report undefined behavior; argument lifetime and callback parameter promises
use the existing memory and contract checks.
The ordinary external `i8 @__dso_handle` declaration is accepted as a distinct
module token, without readable/writable bytes or a host address. Other external
data still requires a definition. Manifests record `bounded-shape-local-v1`,
callback targets, module destructor order and the token when used. This follows
the [Itanium termination APIs](https://itanium-cxx-abi.github.io/cxx-abi/abi.html#dso-dtor-runtime-api)
within one fresh module instance per shape. Exception unwinding, dynamic loading
and general process/runtime teardown remain unsupported.

Thread cleanup supports the GNU/Itanium-style declarations
`i32 @__cxa_thread_atexit(ptr callback, ptr argument, ptr dso)` and
`i32 @__cxa_thread_atexit_impl(ptr callback, ptr argument, ptr dso)` with `ccc`.
Both register defined `void(ptr)` callbacks in the current shape's thread
context. Clang's local `thread_local` object guards and destructor registrations
use the existing fresh TLS storage. Calls through compatible finite function
pointers also work. The two hooks have the same bounded registration behavior.

On normal return, TLS callbacks run before ordinary `atexit`/`__cxa_atexit`
callbacks and `llvm.global_dtors`, regardless of how those kinds were
interleaved during registration. Each kind keeps reverse registration order.
Entries are removed before invocation; TLS callbacks registered during TLS
cleanup run before older pending TLS entries. Explicit `__cxa_finalize`,
including null-handle and nested calls, consumes only ordinary registrations.
TLS callbacks run at thread-context exit regardless of their DSO token;
dynamic unload and host DSO reference counting are outside this closed module.
This follows the [C++ termination ordering](https://eel.is/c++draft/basic.start.term)
and the [LLVM C++ ABI thread-exit runtime](https://llvm.googlesource.com/libcxxabi/+/refs/heads/master/src/cxa_thread_atexit.cpp).

The entry result is captured before TLS cleanup, while cleanup faults still
suppress output. Trap/abort termination skips remaining callbacks. Every new
shape starts with fresh TLS data, guards and registrations. TLS and ordinary
registrations share `max_destructors`; `max_finalizer_steps` bounds each drain,
including registrations made by callbacks. Invalid callback and contract checks
remain active. A TLS registration reached after the TLS phase has ended reports
`late_thread_destructor`; this profile does not support creating new TLS cleanup
work from ordinary automatic teardown. Conditional inactive calls are ignored.

Manifests add `thread_destructor_runtime: "bounded-shape-local-v1"` and use
`destructor_order: "thread-local-then-reverse-registration-then-module-priority"`.
Shaping creates no OS threads and calls no host destructor runtime. Native tests
use fresh processes with genuine main-thread TLS exit, real DSO symbols, and
post-exit-order checks that trap on a mismatch. `thread-destructors.cpp` supplies
actual Clang object guards, once-only registration across shared calls and a
destructor that can terminate execution.

~~~sh
python languages/llvm/run.py languages/llvm/fonts/tls_exit_order.ttf 3 1
# 10
python languages/llvm/run.py languages/llvm/fonts/tls_finalize_scope.ttf 3
# 0: explicit finalization leaves the TLS write until after the return snapshot.
python languages/llvm/run.py languages/llvm/fonts/cpp_tls_shared.ttf 5
# 1215
python languages/llvm/run.py languages/llvm/fonts/cpp_tls_trap.ttf 13
# WasmTrap: explicit_trap (during TLS destruction).
~~~

`destructors.cpp` exercises local statics, conditional construction, selected
DSOs, nested finalization and automatic cleanup traps. The three handwritten
fixtures add priority-ordered module cleanup, plain C exit callbacks and
indirect calls to the registration runtime. Rebuild the C++ fixture with:

~~~sh
clang++ -std=c++17 -O1 -fno-exceptions -fno-rtti \
  -Xclang -disable-lifetime-markers -fno-discard-value-names -emit-llvm -S \
  languages/llvm/examples/destructors.cpp -o languages/llvm/examples/clang-destructors.ll
/tmp/llvmfont-env/bin/python languages/llvm/build.py \
  languages/llvm/examples/clang-destructors.ll --function local_cleanup \
  --max-steps 32 --max-call-depth 6 -o /tmp/cleanup.ttf
/tmp/llvmfont-env/bin/python languages/llvm/run.py /tmp/cleanup.ttf 3 7
# 73: the second object is destroyed first.
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/cpp_nested_cleanup.ttf 3 7
# 373
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/cpp_automatic_cleanup.ttf 4294967295
# WasmTrap: explicit_trap (during cleanup)
~~~

The checked-in Clang text uses 22.0.0 ROCm with lifetime markers disabled for
LLVM 20 compatibility. All four paired `.bc` files are serialized with the
pinned LLVM parser, as in the string examples. Eight new font measurements
are recorded separately in [destructors.json](benchmarks/destructors.json).

Closed fixed-arity calls support `ccc`, `fastcc`, `coldcc`, `ghccc`,
`preserve_mostcc`, `preserve_allcc`, `preserve_nonecc`, `cxx_fast_tlscc`,
`swiftcc`, `tailcc`, `swifttailcc`, `x86_64_sysvcc`, `win64cc`, `x86_vectorcallcc`, `x86_regcallcc`,
`x86_stdcallcc`, `x86_fastcallcc`, `x86_thiscallcc`,
`aarch64_vector_pcs`, and `aarch64_sve_vector_pcs`. LLVM numeric spellings
that resolve to these conventions use the same matching rules. Supported
external library calls and startup callbacks use their existing C signatures.
[LLVM calling conventions](https://releases.llvm.org/22.1.0/docs/LangRef.html#calling-conventions)

`musttail` transfers control to its direct or finite-dispatch target at the
same call depth. It copies outgoing `byval` arguments before retiring the
caller's local storage, forwards variadic thunk arguments, and applies the
caller's return contracts to the eventual result. Immediately returned
`tail` calls using matching `tailcc` or `swifttailcc` use the same lowering.
[LLVM tail call semantics](https://releases.llvm.org/22.1.0/docs/LangRef.html#call-instruction)

Indirect calls use a fixed-point discovery of address-taken functions reachable
from the entry, constructors, globals and callback arguments. A call's candidate
set contains definitions and supported library declarations with exactly matching
LLVM result and argument types and calling convention. Every candidate is validated before
lowering. A `!callees` attachment further restricts the candidate set to its
listed, supported functions (aliases resolve to the underlying code identity).
An executed target outside that list is undefined in LLVM and reports
`trap.invalid_indirect_call` here. Empty lists allow no executed calls. The
metadata narrows dispatch without executing any host callback. Manifests record
both the declared target list and the compatible dispatch candidates.
Candidate sets are conservative across the compiled call graph and
bounded by `max_indirect_targets`; they are not inferred from runtime input
enumeration or host addresses.

Each candidate receives a runtime guard comparing function identity, zero code
offset and non-poison status. Only that guard enables its calls and memory
effects, and its result is selected into the caller's SSA value. Null, poison,
data addresses, nonzero code offsets and incompatible signature/convention
targets report `trap.invalid_indirect_call`. External function addresses are
limited to the supported library, and intrinsic addresses are rejected. The ordinary
call-depth and block budgets also apply to indirect recursion. Manifests expose
the function identities, candidate sets and constructor order for inspection.

ELF `ifunc` symbols use a defined default-space `ptr ()` resolver with the C
calling convention. The closed module resolves each referenced symbol once
before constructors. Resolver writes to initialized globals are visible to
constructors and the entry function. Dependencies between resolvers resolve
first. A resolved function must match the ifunc's declared type. A resolver
may also return null, which gives the usual invalid-indirect-call diagnostic
if called. Cyclic dependencies and accesses to globals still being initialized
are rejected during startup.

The resolved address flows through direct calls, aliases, callback tables,
entry selection, and LLVM 22 `!type` metadata. Manifests list the selected
bodies in `ifunc_targets`. The compiler skips the optional LLVM passes for
these modules because InstCombine can fold an address comparison before
load-time resolution. The manifest reports `ifunc-resolution`.
[LLVM ifuncs](https://releases.llvm.org/22.1.0/docs/LangRef.html#ifuncs)

Closed-module variadic functions use an explicit function type at each call,
such as `call i32 (i32, ...) @sum(i32 2, i32 10, i32 20)`. For indirect calls,
the candidate must match the fixed parameters, return type, calling convention,
and variadic marker. An exported entry uses a fixed-signature wrapper.

Explicit `x86_64_sysvcc` and `win64cc` variadic functions can share an x86-64
module. The callee's convention selects its register save area, stack argument
layout, and `va_list` operations. A `byval` variadic argument uses the
selected convention's placement rules.

Target-neutral IR can allocate eight bytes aligned to eight for a `va_list`
and use `llvm.va_start`, `va_arg`, `llvm.va_copy`, and `llvm.va_end` to access it.
Each `va_arg` reads the next argument with its LLVM type and advances the
cursor. A copy advances independently. An internal helper can consume or copy
a caller's list while that variadic frame is live. Reading past the list,
reading after `va_end` or frame return, and requesting a mismatched type
report `undefined_behavior`. Argument poison and pointer provenance follow
the ordinary value rules. [LLVM variable argument handling](https://releases.llvm.org/20.1.0/docs/LangRef.html#variable-argument-handling-intrinsics)

Linux, macOS, and FreeBSD x86-64 System V modules use the ABI's four-field
`va_list`. The compiler materializes the general-purpose and SSE register save
slots and the overflow stack area. It accounts for named arguments in both
banks and aligns spilled arguments before laying them out. Supported
arguments include the compiler's scalar types, 8- and 16-byte vectors, and
ABI-lowered aggregates passed as register pieces or with `byval`. Direct
256- and 512-bit vectors in AVX and AVX-512 IR use 32- and 64-byte stack
alignment. LLVM 20 also places named direct wide vectors on the stack at calls
to variadic functions. Clang's `byval` form uses the call's explicit alignment,
which can be sixteen bytes on macOS without AVX. Clang's ordinary loads and
stores can read and advance this list, and
`llvm.va_copy` copies its cursors and backing pointers. The backing areas
count toward `max_memory_bytes`. Clang IR using `llvm.ptrmask` to align a
wide stack argument requires `--pointer-model virtual`.
[System V x86-64 psABI](https://gitlab.com/x86-psABIs/x86-64-ABI/-/blob/master/x86-64-ABI/low-level-sys-info.tex)
[Apple x86-64 ABI](https://developer.apple.com/documentation/xcode/writing-64-bit-intel-code-for-apple-platforms)

Windows x64 modules use a pointer cursor over consecutive eight-byte slots
for the default C calling convention. Clang's lowered integer, floating,
and pointer arguments occupy their home or stack slots. Raw wider LLVM
integers occupy consecutive slots. Single-lane LLVM vectors use the scalar's
layout, and multi-lane vectors use slots pointing to copies. Clang lowers C
aggregates to integers or pointers before the call. `llvm.va_copy` copies the
cursor, so each list advances independently.
The slot area and vector copies count toward `max_memory_bytes` and remain
live through the variadic call. [Microsoft x64 calling convention](https://learn.microsoft.com/en-us/cpp/build/x64-calling-convention#varargs)

Linux i386 and Windows x86 use a four-byte pointer cursor over stack arguments.
Scalars occupy four-byte slots or consecutive slots, and `i128` is aligned
to sixteen bytes. Linux aligns 16-, 32-, and 64-byte vector carriers to their
size. Windows packs them at four-byte alignment and accepts Clang's variadic
vector `inreg` annotation. Aggregate `byval` copies are inline, using the
argument's explicit stack alignment when present. Named arguments and
implicit wide integer result pointers affect where the cursor starts.
[LLVM x86 calling conventions](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.0/llvm/lib/Target/X86/X86CallingConv.td#L684-L794)

WebAssembly uses a separate unnamed-argument buffer. The cursor and pointer
slots are four bytes on wasm32 and eight on wasm64. The cursor is null when
the caller supplies no unnamed arguments. Integers from `i1` through `i128`
use one four-byte slot, one eight-byte slot, or two eight-byte pieces.
`float` uses four bytes and `double` uses eight on both targets. The buffer
also accepts 128-bit vector carriers with `+simd128`. Aggregate `byval`
arguments use slots that point to hidden copies. Clang may lower single-field
aggregates to their scalar carrier directly.
[Clang WebAssembly ABI](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.0/clang/lib/CodeGen/Targets/WebAssembly.cpp#L89-L152)
[LLVM WebAssembly argument lowering](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.0/llvm/lib/Target/WebAssembly/WebAssemblyISelLowering.cpp#L1241-L1347)

The compiler uses the target's default pointer layout when the module
specifies only a target triple. Raw `va_arg` advances by the ABI slot size and
reads aggregate `byval` payloads through each target's inline or indirect layout.
Cursor copies advance independently. Backing buffers and aggregate copies
count toward `max_memory_bytes`. Clang IR using
`llvm.ptrmask` to align the cursor requires `--pointer-model virtual`.

AAPCS32 modules use a four-byte cursor through the remaining
core register save slots and the incoming stack. The compiler accounts for
named arguments and return-storage pointers passed in r0. Carriers that
require eight-byte alignment start at even register pairs or aligned stack
addresses. A composite may span the last register slots and the first stack
slots. Clang's integer-array carriers and inline `byval` copies preserve this
layout across that boundary.
Big-endian ELF Arm and Thumb put subword integers and binary16 values in the
low bits of their slots. Composite payloads start at the slot address. Raw
multiword LLVM integer carriers advance by the number of 32-bit words they use.
The base variadic convention applies on soft-float and hard-float Arm and
Thumb EABI targets and Windows ARM32. Explicit `arm_aapcscc` and
`arm_aapcs_vfpcc` variadic calls both use the base standard. Clang's
`llvm.ptrmask` cursor alignment uses `--pointer-model virtual`.
[Arm AAPCS32](https://github.com/ARM-software/abi-aa/blob/main/aapcs32/aapcs32.rst#65parameter-passing)
[LLVM Arm calling-convention selection](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.0/llvm/lib/Target/ARM/ARMISelLowering.cpp#L1550-L1581)

Windows ARM64 uses a pointer cursor through the remaining integer register
save slots and the incoming stack. Named and unnamed floating-point scalars
occupy integer slots with their original bit patterns. Clang lowers small
aggregates to integers or integer arrays and passes larger aggregates by
pointer. Raw LLVM `byval` arguments occupy inline stack storage. The C result
pointer uses x8. Microsoft C++ can mark the first or second parameter
`inreg sret` to use x0 or x1 instead, which consumes an integer argument slot.
The caller and callee must agree on that attribute.

This follows LLVM's Windows ARM64 placement of scalar and integer-array
arguments. Wide integer scalars use aligned pairs and a two-slot integer
carrier spills as a unit when only one register remains. In these cases Clang
can emit linear cursor accesses that miss the skipped slot. Raw `va_arg`
aligns wide integers, and explicit IR loads can account for a skipped slot.
The profile covers scalar arguments and integer-array carriers. ARM64EC has
a separate convention. [Windows ARM64 ABI](https://learn.microsoft.com/en-us/cpp/build/arm64-windows-abi-conventions)
[LLVM ARM64 calling conventions](https://github.com/llvm/llvm-project/blob/llvmorg-20.1.8/llvm/lib/Target/AArch64/AArch64CallingConvention.td#L26-L190)

Little-endian and big-endian Linux AArch64 LP64 modules use the AAPCS64
five-field `va_list` record. The compiler lays out the general and FP/SIMD save
areas and the overflow stack area. A homogeneous floating-point or vector
aggregate uses one register slot per member when it fits. A spill uses the
aggregate's contiguous memory layout. Big-endian slots right-align narrow scalars
and saved SIMD members. Spilled aggregates start at the stack slot address.
The caller's lowered `alignstack` parameter applies to stack placement. The
hidden `sret` address uses x8 and leaves the argument registers available. The
areas count toward `max_memory_bytes`. Clang IR that aligns a wide stack
argument through `llvm.ptrmask` uses `--pointer-model virtual`.
[Arm AAPCS64](https://github.com/ARM-software/abi-aa/blob/main/aapcs64/aapcs64.rst)

Little-endian Linux RV64 uses a pointer cursor through the remaining integer
register save slots and the incoming stack. The compiler reads Clang's
`target-abi` module flag for LP64, LP64F or LP64D. In its absence, the callee's
`+f` and `+d` target features select the floating-point register width.
The layout accounts for named floating-point parameters, hidden return
pointers, aligned two-register arguments, and stack spills. Supported arguments
include scalar values and Clang's `[2 x i64]` aggregate carrier. Larger
aggregates can use pointers or caller-owned `byval` copies. The backing area
and copies count toward `max_memory_bytes`. IR that uses `llvm.ptrmask` or
pointer-to-integer casts to align or inspect the cursor requires
`--pointer-model virtual`.
[RISC-V ELF psABI](https://riscv-non-isa.github.io/riscv-elf-psabi-doc/)

Little-endian RV32 ELF uses a four-byte cursor into the integer register save
area followed by the incoming stack. Clang's `target-abi` module flag selects
ILP32, ILP32F, ILP32D, or ILP32E. The standard ABIs reserve eight integer
argument slots. Unnamed values that require eight-byte alignment use even
register pairs, so a 64-bit integer can skip the last register and start on
the stack.
ILP32E uses six slots and four-byte alignment, so a double-word value can
straddle the last register and the stack. Named floating-point parameters
use floating-point registers when the selected ABI provides them. The
lowering supports Clang's `[2 x i32]` carrier and indirect aggregate
arguments, and passes raw integers wider than 64 bits through caller-owned
storage. Cursor alignment through `llvm.ptrmask` uses
`--pointer-model virtual`.
[RISC-V ELF psABI](https://riscv-non-isa.github.io/riscv-elf-psabi-doc/#calling-convention)

LoongArch32 and LoongArch64 ELF use pointers into the remaining integer
register save slots and incoming stack. Each slot is one general-purpose
register wide. A two-word integer-array carrier can split across the last
register and the stack. A two-word carrier with double-word alignment
starts in an even register pair or on the stack. The compiler accounts for
result pointers and for named floating-point arguments allocated by LLVM to
floating-point registers. The module ABI flag, the triple's soft-float
environment, and the callee's FPU features determine that allocation.
Clang lowers aggregate and fixed-vector arguments to scalar, array, or
pointer carriers. Explicit `byval` slots point to caller-owned copies.
[LoongArch procedure calling standard](https://github.com/loongson/la-abi-specs/blob/release/lapcs.adoc)
[LLVM LoongArch argument lowering](https://github.com/llvm/llvm-project/blob/main/llvm/lib/Target/LoongArch/LoongArchISelLowering.cpp)

Linux PowerPC64 uses a pointer cursor into the parameter save area. The layout
supports Clang's ABI-lowered ELFv1 and ELFv2 IR on big endian and ELFv2 IR on
little endian. The cursor starts after the named argument slots, including
those for named floating-point arguments and an implicit return pointer when required.
Integer, `float`, `double`, and pointer carriers advance by doublewords.
Scalar `i128` uses two doublewords at eight-byte alignment. Altivec vectors
and their homogeneous aggregate carriers align to sixteen bytes. Vectors of
`double` require VSX. With hard float, arrays of `float` pack their elements
before rounding the total to a doubleword. Clang can mark singleton
floating-point and vector aggregate carriers `inreg`.
Explicit `byval` payloads are copied inline. Big-endian scalar carriers and
small inline aggregates are right-aligned in their slots. The backing area
counts toward `max_memory_bytes`. IR that uses `llvm.ptrmask` or inspects the cursor address
requires `--pointer-model virtual`.
[OpenPOWER ELFv2 ABI](https://openpower.foundation/specifications/64bitelfabi/)
[PowerPC64 ELFv1 ABI](https://refspecs.linuxfoundation.org/ELF/ppc64/PPC-elf64abi.pdf)
[LLVM PowerPC stack slot placement](https://llvm.org/doxygen/PPCISelLowering_8cpp_source.html#l04007)

MIPS ELF supports O32, N32, and N64 in both byte orders. The cursor spans the
remaining integer register save slots and the incoming stack. O32 uses four-byte slots
and aligns wide carriers to eight bytes. N32 and N64 use eight-byte slots.
N32 keeps four-byte pointers and sign-extends their virtual addresses in the
argument area. The compiler accounts for named argument slots and hidden result
pointers, accepts Clang's `inreg` aggregate pieces, and copies explicit `byval`
payloads inline. Big-endian integer scalars occupy the low bits of their slots,
and `inreg` aggregate pieces occupy the high bits. On big-endian N32/N64, raw
`float` uses the low half of a saved register and the first four bytes of a
stack slot. Raw `va_arg` follows the slot placement even across `va_copy`.
Clang can emit an explicit padding operand before aligned
N32 or N64 arguments. The layout retains that operand and uses LLVM's actual
placement for raw split integers. Clang IR that masks the cursor or converts an
N32 pointer slot back to a pointer uses `--pointer-model virtual`.
[LLVM MIPS argument conventions](https://github.com/llvm/llvm-project/blob/main/llvm/lib/Target/Mips/MipsCallingConv.td#L128-L183)
[Clang MIPS ABI lowering](https://github.com/llvm/llvm-project/blob/main/clang/lib/CodeGen/Targets/Mips.cpp#L210-L285)

Linux s390x uses a four-field `va_list` with separate counters for five general
and four floating-point registers, an overflow stack pointer, and a register
save area pointer. Narrow integers and spilled scalars occupy the low bytes of
their slots. Floating-point register values occupy the high bytes. Soft float
uses general register slots. With the vector ABI, unnamed vectors up to 16
bytes use the high bytes of an eight- or sixteen-byte stack slot. Wide raw
integer and binary32 or binary64 vectors with a power-of-two byte size use
consecutive 16-byte stack slots. Their named counterparts can span vector
registers and the stack. Wide scalar integers and `byval` arguments use pointers
to copies. The compiler accounts for named spills and hidden result pointers.
Each `va_copy` has its own cursor. The backing areas and copies count toward
`max_memory_bytes`.
[IBM s390x ELF ABI](https://ibm.github.io/s390x-abi/)
[Clang SystemZ `va_arg` lowering](https://clang.llvm.org/doxygen/CodeGen_2Targets_2SystemZ_8cpp_source.html#l00256)
[LLVM SystemZ vector ABI lowering](https://llvm.org/doxygen/SystemZISelLowering_8cpp_source.html#l00844)

SPARC ELF uses a pointer cursor into the incoming argument slots. SPARC32
packs wide scalars into consecutive four-byte slots and passes C aggregates
through pointers. SPARC V9 usually uses eight-byte slots, packs `inreg` i32
and float aggregate pieces into four-byte half slots, and aligns wide scalar
carriers to sixteen bytes. Its cursor accounts for named arguments and
hidden result pointers. Narrow scalars occupy the low bytes of their slots.
SPARC V9 places small C aggregates directly into the slots and passes
aggregates larger than sixteen bytes via pointers. Raw `<2 x i32>` on
SPARC32 and `<2 x i64>` on V9 use consecutive slots. Explicit `byval`
variadic operands retain copy semantics, and `va_copy` duplicates the
cursor.
[SPARC parameter passing](https://docs.oracle.com/cd/E53394_01/html/E54833/gpvxr.html)
[Clang SPARC ABI lowering](https://clang.llvm.org/doxygen/CodeGen_2Targets_2Sparc_8cpp_source.html)

PowerPC32 ELF uses a `va_list` record with counters for eight general-purpose
and eight floating-point registers, an overflow pointer, and a register-save
pointer. Hard-float variadic doubles use the floating-point bank. Soft float
and the SPE calling convention pass floating-point arguments in general-purpose
slots. Wide integers begin at an even general-purpose register index, and a
split argument can continue on the stack. Raw binary32 uses an eight-byte
floating-point save slot in hard-float mode and four bytes if spilled.
Supported Altivec carriers use aligned 16-byte overflow slots as unnamed
arguments. Explicit `byval` arguments pass a pointer to a copy.
[System V PowerPC ABI](https://kib.kiev.ua/x86docs/POWER/ABI/SVR4abippc.pdf)
[Clang PowerPC32 `va_arg` lowering](https://clang.llvm.org/doxygen/CodeGen_2Targets_2PPC_8cpp_source.html#l00473)

Lanai ELF uses a four-byte pointer cursor after the named stack words.
Variadic calls place scalar carriers in consecutive four-byte words, with
narrow integers in the low bits of a word. Explicit `byval` parameters pass
pointers to copies, so Clang-generated aggregate reads use `va_arg ptr`.
Raw `va_arg` supports integers through `i32`, `i64`, `i128`, `float`, `double`,
and pointers. Wide reads honor the ABI alignment in the data layout. For
example, `va_arg double` can skip a word to reach an eight-byte boundary.
[LLVM Lanai calling convention](https://github.com/llvm/llvm-project/blob/main/llvm/lib/Target/Lanai/LanaiCallingConv.td)
[LLVM Lanai `byval` and cursor lowering](https://github.com/llvm/llvm-project/blob/main/llvm/lib/Target/Lanai/LanaiISelLowering.cpp)

m68k ELF uses a pointer cursor with two-byte storage alignment in the default
data layout. Calls place integer and floating-point carriers in four-byte
words. Narrow integers occupy the low bits of one word. Raw `va_arg` reads
advance by the legal result size and use the alignment from the data layout.
For example, a raw `va_arg double` aligns the cursor to eight bytes in the
default layout even though the call packs both words at four-byte alignment.
Explicit `byval` aggregates occupy rounded inline slots. Handwritten IR can
read the inline bytes through the cursor or use a typed aggregate `va_arg`.
Clang can emit pointer reads for unnamed aggregates, which are incompatible
with the inline slots emitted by LLVM's m68k call lowering.
[LLVM m68k calling convention](https://github.com/llvm/llvm-project/blob/main/llvm/lib/Target/M68k/M68kCallingConv.td#L50-L89)
[LLVM generic `va_arg` expansion](https://github.com/llvm/llvm-project/blob/main/llvm/lib/CodeGen/SelectionDAG/SelectionDAG.cpp)

Hexagon ELF without musl uses a four-byte cursor after the named stack arguments.
Unnamed scalars and core vector carriers occupy four- or eight-byte slots.
Raw split integers through `i128` and `<4 x i32>` occupy consecutive stack
pieces. Hexagon musl uses a twelve-byte `va_list` with a current register-save
pointer, a register-save limit, and a stack cursor. Up to six core registers
hold arguments. Eight-byte carriers use even register pairs. A pair that
cannot fit consumes the final odd slot and moves subsequent small arguments
to the stack. Large `byval` arguments use inline stack copies and preserve
available registers. The compiler retains the alignment of both areas when
named stack arguments leave a gap between them. Clang's pointer casts for
cursor alignment use `--pointer-model virtual`.
[Clang Hexagon `va_arg` lowering](https://github.com/llvm/llvm-project/blob/main/clang/lib/CodeGen/Targets/Hexagon.cpp#L171-L376)
[LLVM Hexagon calling conventions](https://github.com/llvm/llvm-project/blob/main/llvm/lib/Target/Hexagon/HexagonCallingConv.td)

Apple arm64 uses a pointer cursor over unnamed stack arguments. The compiler
accounts for packed named spills, odd register pairs for named `i128`, and the
hidden `sret` pointer in x8. Unnamed scalars use eight-byte slots, with sixteen-byte
alignment for `i128` and 128-bit vectors. Scalar `half` and `float` travel as
`double` and raw `va_arg` narrows them again. Clang's aggregate array carriers use
contiguous stack slots with the eight-byte alignment of LLVM's Darwin calling
convention. Clang can align its loads for a homogeneous 128-bit vector aggregate
to sixteen bytes, which can differ from its caller's placement.
`llvm.va_copy` copies the cursor independently, and the backing area counts
toward `max_memory_bytes`. Use `--pointer-model virtual` for cursor alignment
using `llvm.ptrmask` or pointer-to-integer casts.
[Apple arm64 ABI](https://developer.apple.com/documentation/xcode/writing-arm64-code-for-apple-platforms)
[LLVM Darwin calling convention](https://github.com/llvm/llvm-project/blob/llvmorg-20.1.8/llvm/lib/Target/AArch64/AArch64CallingConvention.td#L319-L400)

The compiler lowers variadic modules directly from verified IR and records
`variadic-calls` when it skips optional optimization.

`blockaddress(@function, %label)` and `indirectbr` support GNU C computed goto.
Each non-entry label has a private identity scoped to its defining function;
it is independent of stack frames and differs from data and function identities.
Label pointers can pass through selects, parallel phis, helper calls, pointer
tables, vectors and byte copies. An executed indirect branch requires an
unpoisoned, zero-offset label pointer belonging to that function and appearing
in its destination list. Null, foreign or unlisted labels, data/function
pointers and changed label offsets report `trap.invalid_indirect_branch`.
Inactive invalid branches have no effect. Duplicate destinations count once;
an executed empty destination list always traps.
Rejected targets enable no successor blocks, including poison pointers whose
underlying label identity and offset would otherwise match a destination.

Both pointer models support this dispatch. The opt-in virtual model also
supports integer round trips that restore the original label address and
provenance. Arbitrary integers cannot forge labels, and integer arithmetic
cannot acquire another label's identity. These addresses are private compiler
tokens, without a native code-address ABI. LLVM permits comparisons against
null; other comparisons and observations of label addresses are outside the
supported defined behavior. Label tokens provide neither readable data nor
callable functions. See LLVM's [block-address rules](https://releases.llvm.org/20.1.0/docs/LangRef.html#addresses-of-basic-blocks)
and [indirect branch semantics](https://releases.llvm.org/20.1.0/docs/LangRef.html#indirectbr-instruction).

Indirect branches use the ordinary predicated block machine, including SSA
joins, backward edges and the executed-block bound. `max_indirect_targets`
also bounds the unique destinations of each branch, checked before optional
optimization. Label identities and expanded branch comparisons consume the
lowered-instruction budget. Manifests expose `block_addresses` and
`indirect_branches` when used; optimization may eliminate dispatch entirely.
`computed-goto.c` adds Clang label tables, copied tables transported through a
helper and a bounded threaded interpreter. `indirect-branch.ll` adds indirect
SSA joins and loops, and `indirect-label-bits.ll` restores integer-converted
labels before branching. Their seven paired text/bitcode fonts execute in
native and browser HarfBuzz. For example:

~~~sh
python languages/llvm/run.py languages/llvm/fonts/clang_threaded_code.ttf 10 36 2
# 56
python languages/llvm/run.py languages/llvm/fonts/llvm_indirect_loop.ttf 5
# 10
~~~

Inline assembly supports register-only templates through `call`, `invoke`,
and `callbr`, with i8, i16, i32, or i64 inputs and outputs. Outputs can have a
same-width tied input or be write-only. Multiple outputs form a flat LLVM
structure. A write-only register must be assigned before the template reads
it. An exit that leaves one unassigned gives it the default value zero. Empty
`asm volatile` compiler barriers are supported, including the memory clobber.
The supported templates have no memory operations and cannot unwind, so a
supported `invoke` uses its normal successor.
[LLVM inline assembler expressions](https://releases.llvm.org/22.1.0/docs/LangRef.html#inline-assembler-expressions)

`callbr` also supports jumps to its declared indirect labels. The compiler
evaluates the template in order and the first taken jump selects its LLVM
successor. Otherwise execution continues along the fallthrough edge. Each edge
carries the output values present when the template exits. Both kinds of edge
support ordinary SSA joins and loops. Poison consumed by a branch test or a
`noundef` operand reports undefined behavior and stops the active path.
Jump targets and modeled assembly steps respect the indirect-target and
lowered-instruction limits. [LLVM callbr](https://releases.llvm.org/22.1.0/docs/LangRef.html#callbr-instruction)

On x86-64 the LLVM template can use AT&T syntax or the `inteldialect`
modifier. Clang dialect alternatives select the matching instructions.
Both dialects support `cmp` and `test` with register or immediate sources,
`jmp`, the sixteen condition codes and their aliases, and `nop`. `mov`,
`add`, `sub`, `and`, `or`, `xor`, and `not` can update an output register.
Using the same register on both sides of `xor` or `sub` initializes it to zero
and sets the flags. `mov` and `movabs` accept full-width 64-bit immediates.
`not` and the 32- or 64-bit byte reversal `bswap` preserve the flags.
An output must use
the early-clobber constraint if later instructions read independently
allocated inputs.
[Intel instruction reference](https://www.intel.com/content/www/us/en/developer/articles/technical/intel-sdm.html)

AArch64 supports 32- and 64-bit register `mov`, `cmp`, `cmn`, and `tst`,
and conditional branches that use the flags set by those comparisons.
`cmp` and `cmn` also accept a 12-bit immediate with an optional left shift by
12. `tst` accepts encodable bitmask immediates. `rev`, `rev16`, `rev32`, and
`rev64` reverse bytes within the corresponding register or group size.
Register tests with `cbz`,
`cbnz`, `tbz`, and `tbnz` remain available alongside `b` and `nop`.
The supported templates perform only register operations and control flow.
On both architectures a supported 32-bit write to a 64-bit output
register clears its upper 32 bits.
[Arm instruction set reference](https://documentation-service.arm.com/static/6245c734b059dc5ff9a8bdab)

Strong aliases (`external`/default, `internal`, `private`) and defined weak or
linkonce aliases, including their ODR variants, are alternate names
for existing code or storage. They allocate no new memory or function identity.
Chains and constant GEPs into data objects are supported, including relocations
back to an alias from its underlying global. Aliases can name an entry selected
with `--function`, a callback, or a constructor. Code entries and constructors
must resolve to a zero-offset function base; an entry alias's declared type must
match that function's type. Alias chains are limited to 64
links and use the same closed-module linkage model as ordinary definitions;
external interposition/linker selection is not simulated. Available-externally,
thread-local, partitioned and non-default-space aliases
remain rejected when used. LLVM may already replace `unnamed_addr` aliases
with their targets while parsing; other used alias names appear in manifests.

For `weak`, `linkonce`, `weak_odr` and `linkonce_odr`, the compiler uses the
definition retained in the supplied module. ELF ifunc resolutions also accept
these linkages. `common` globals start at zero and share mutable state across
calls within each shape. An LLVM link before compilation can coalesce tentative
globals and replace a weak definition with a stronger one.
`available_externally` bodies cannot stand in for missing emitted definitions.
Unsupported linkage is checked on used definitions before optional optimization,
including callbacks and associated constructor symbols.
[LLVM linkage types](https://llvm.org/docs/LangRef.html#linkage-types)

After linking, remaining default-address-space `extern_weak` declarations
resolve to null. Tests for an absent function or ordinary data symbol work
through SSA and pointer storage. Executed calls and loads through these
addresses report the same diagnostics as other null calls and accesses.
Runtime imports use ordinary external declarations. A linked definition takes
the usual direct-call or global storage path. The compiler bypasses LLVM's
optional optimization passes when the validated code references an unresolved
weak symbol so library-call folding cannot erase the missing-target diagnostic.

All five COMDAT kinds use the group present in the supplied module.
Associated `llvm.global_ctors` entries run before the selected entry, using the
existing fresh-per-shape state. Manifests expose `odr_definitions` and the used
`comdats`. For programs that span translation units, link the LLVM modules
with LLVM tooling before compiling the resulting `.ll` or `.bc` input.
[LLVM COMDAT selection kinds](https://llvm.org/docs/LangRef.html#comdats)

### Bounded heap storage

Standard `ccc` declarations for `malloc`, `calloc`, `realloc` and `free` execute
inside glyph memory, with `i32` or `i64` sizes matching the pointer width. Both pointer
models support direct calls and finite indirect library callbacks. Returned
storage survives internal function returns and stack restores, including
allocations created by constructors and released during module cleanup.
Declaration/call attributes and builtin controls apply as for the byte library;
supplied definitions retain their bodies. C++ allocation operators are described
below. C aligned-allocation APIs and host allocator/`errno` state remain outside
this profile.

`--max-heap-alloc-bytes` (API: `Limits(max_heap_alloc_bytes=...)`) bounds each
allocation, default 16 bytes, maximum 4096. A nonzero request beyond that bound
reports `limit.heap_alloc_bytes`; this is a compiler execution limit. Within
bounds, allocations succeed with distinct identities and the alignment of the
address slots. A `calloc` product that overflows `size_t` returns null without an allocation. Zero-size
requests return null; `realloc(p,0)` frees a valid old block and returns null.
These explicit zero-size choices should not be compared with an arbitrary
native allocator's choices. The basic operations follow the
[GNU C allocation](https://sourceware.org/glibc/manual/latest/html_node/Basic-Allocation.html),
[cleared storage](https://sourceware.org/glibc/manual/latest/html_node/Allocating-Cleared-Space.html)
and [resize](https://sourceware.org/glibc/manual/latest/html_node/Changing-Block-Size.html)
contracts within this bounded profile.

`realloc` always moves nonzero storage to a fresh identity, preserves the first
`min(old_size,new_size)` bytes with their pointer provenance and poison, and
ends the old lifetime. `calloc` clears its full requested extent. Uninitialized
`malloc` storage and newly grown bytes use the compiler's zero refinement;
programs should initialize these bytes before relying on native comparisons.
`free(null)` is harmless. Freeing an interior, stack/global/code, already freed
or otherwise unrecognized pointer reports `trap.invalid_free`. Loads/stores
through released or out-of-bounds pointers report `trap.invalid_memory`.
Poison allocation/free arguments report undefined behavior when executed.

The memory budget counts reserved circuit storage, including freed banks and
both old/new reallocation banks. Banks are not reused during circuit lowering;
loops and conditional allocation sites may require a larger `max_memory_bytes`
than peak live runtime storage. Existing block, gate and lowered-instruction
limits still apply; reallocation copies are charged to lowered instructions.
Every shape starts with a fresh heap. Manifests record
`heap_memory_model: "bounded-fresh-identities-v1"`, the size limit, and the
zero-size, resize and initialization choices. Modules without heap calls keep
their preceding manifest format.

Six C examples in `heap.c` cover escaping allocations, cleared arrays, growing
and shrinking buffers, allocator/free callbacks and reallocated pointer fields.
Three `heap.ll` examples expose bounds/liveness checks, multiplication overflow
and zero-size behavior. Nine font/manifest pairs reproduce from the two bitcode
modules; timings are in [heap.json](benchmarks/heap.json). Generate the C text with Clang
`-O1 -fno-discard-value-names -S -emit-llvm`; this host also uses
`-Xclang -disable-lifetime-markers` for LLVM 20 compatibility. The paired bitcodes
are serialized from verified text by llvmlite/LLVM 20.1.8.

### C++ allocation operators

The bounded heap recognizes twelve ordinary Itanium ABI declarations with 64-bit
`size_t` and `ccc`: scalar/array `operator new`, ordinary/sized `operator delete`,
and their `std::align_val_t` forms. LLVM names are `_Znwm`, `_Znam`, `_ZdlPv`,
`_ZdaPv`, `_ZdlPvm`, `_ZdaPvm`, plus the corresponding `St11align_val_t` suffixes.
Both pointer models and finite indirect calls are supported. Clang's generated
constructors, destructor loops, array-cookie loads/stores and virtual deleting
destructors execute as ordinary LLVM code. The compiler does not invent or
interpret a C++ cookie layout. The examples follow the
[Itanium array-cookie ABI](https://itanium-cxx-abi.github.io/cxx-abi/abi.html#array-cookies)
and the C++ allocation/deallocation contracts for
[single objects](https://eel.is/c++draft/new.delete.single) and
[arrays](https://eel.is/c++draft/new.delete.array) within this bounded profile.

Positive-size requests use `max_heap_alloc_bytes` and the existing memory/gate
budgets. Representable requests beyond the configured allocation capacity
report `limit.heap_alloc_bytes`. Throwing allocation requests above
`PTRDIFF_MAX`, including Clang's array-size overflow sentinel, raise
`std::bad_alloc` under the default allocation failure policy. The ABI helper
`__cxa_throw_bad_array_new_length` and its libstdc++ counterpart raise
`std::bad_array_new_length`, which matches catches for its base classes
`std::bad_alloc` and `std::exception`. These exceptions support virtual
`what()` and `typeid` on the caught object.
Nothrow and placement forms are described below. A zero-size `new`
returns a unique nonnull identity with zero accessible bytes, reserving one byte
of circuit capacity; its matching delete remains valid. This differs from the
C allocation profile's null result for zero bytes.

Aligned allocation accepts power-of-two alignments through 2^32. Zero or
non-power-of-two alignments report undefined behavior; larger valid alignments
report `limit.heap_alignment`. Virtual addresses satisfy these alignments within
the compiler's address map. They do not reproduce native absolute addresses.
`delete(null)` is harmless. Deleting a nonnull pointer requires a live allocation
base from the matching scalar/array and aligned/unaligned family. Sized deletes
must match the requested byte count, including a cookie when the frontend
includes it; aligned deletes must match the original alignment. Violations
report `trap.invalid_delete`. C `free`/`realloc` cannot release these imported
C++ allocations. Dereferencing deleted storage retains the normal
`trap.invalid_memory` diagnostic; poison arguments report undefined behavior.

Supplied operator definitions retain their bodies and builtin controls apply to
imported declarations. For example, a replacement new/delete pair can use the
C heap through its own bodies. Mixing replacement allocation bodies with an
imported default deallocator is outside the family-tracked profile. No host C++
allocator or destructor executes during shaping. Manifests add
`cxx_allocation_model: "itanium-heap-v1"`,
`cxx_new_zero_size: "unique-nonnull"`, and `cxx_max_alignment: 4294967296`.
LLVM may elide allocation/deallocation pairs; metadata describes the remaining
lowered calls. The C heap's metadata and previous font bundles remain unchanged.

`new-delete.cpp` supplies six Clang examples: scalar construction/destruction,
array cookies and reverse destruction, integer arrays, aligned objects/arrays,
and virtual deletion. `new-delete.ll` supplies zero-size, numeric alignment and
bounds/lifetime examples. All nine fonts reproduce from the two paired bitcode
modules; measurements are in [new-delete.json](benchmarks/new-delete.json).
Generate C++ text with `-std=c++17 -O1 -fno-exceptions -fno-rtti
-fsized-deallocation -fno-discard-value-names -S -emit-llvm`; this host also uses
`-Xclang -disable-lifetime-markers` for the pinned LLVM 20 parser. Paired bitcode
is serialized from verified text by llvmlite/LLVM 20.1.8. Tests additionally cover
unsized deletion and a runtime-length cookie/destructor loop with a smaller
explicit block budget. Dynamic arrays can exceed gate limits when a large block
budget unrolls their destructor loops too far.

~~~sh
python languages/llvm/build.py languages/llvm/examples/clang-new-delete.bc \
  --function new_aligned --max-heap-alloc-bytes 32 -o /tmp/new-aligned.ttf
python languages/llvm/run.py /tmp/new-aligned.ttf 3
# 6
~~~

### Nothrow and placement allocation

Eight additional imported Itanium operators use `const std::nothrow_t&`:
scalar/array new and delete, with or without `std::align_val_t`. Their LLVM
names add `RKSt9nothrow_t` to `_Znwm`, `_Znam`, `_ZdlPv`, `_ZdaPv` or their
aligned forms. A nothrow allocation returns null when its requested size exceeds
`max_heap_alloc_bytes`, or a valid alignment exceeds the supported 2^32 address
alignment. These are modeled allocation failures, with no execution-limit flag.
Zero/non-power-of-two alignment and poison arguments remain undefined behavior.
Compiler memory, gate and instruction budgets still apply; this does not turn
all compiler resource failures into null results.

Successful requests use the same storage families as ordinary new, including
unique nonnull zero-size identities. Either corresponding ordinary or nothrow
delete can release them. Failure reserves no heap bank and preserves existing
allocations. No host allocation state, exception unwinding or `new_handler` is
consulted. These rules implement a bounded allocator consistent with the
[C++ nothrow contract](https://eel.is/c++draft/new.delete.single); native tests
compare successes and genuine `SIZE_MAX` failures, while smaller configured
capacity failures are checked against the explicit font model.

The standard external `_ZSt7nothrow` object is accepted as `i8` or a one-field
`{ i8 }` tag, including Clang's `external global` spelling. Its ABI storage size must be exactly one byte. It becomes one readonly
zero byte in module storage, with ordinary address-space/linkage restrictions.
It does not expose a host-library address. Supplied definitions retain their
initializer. Other external globals still require existing supported imports.

The four non-allocating placement declarations are `_ZnwmPv`, `_ZnamPv`,
`_ZdlPvS_` and `_ZdaPvS_`. Placement new returns the supplied pointer with its
allocation authority and byte offset; placement delete performs no deallocation.
They neither create storage nor establish authority for raw integer addresses.
Subsequent constructors, destructor calls and memory accesses use the existing
LLVM lowering and bounds/lifetime checks. These operations follow the
[standard non-allocating forms](https://eel.is/c++draft/new.delete.placement).
Both pointer models and finite indirect calls are supported. Standard `<new>`
inline definitions also execute normally and can disappear during optimization.

Manifests expose `cxx_nothrow_model: "bounded-null-failure-v1"`,
`cxx_nothrow_object: "module-local-tag-v1"`, and/or
`cxx_placement_model: "nonallocating-identity-v1"` when those imports remain.
The preceding C/C++ heap profiles and font bundles keep their existing format.

`nothrow-placement.cpp` contains six real `<new>` frontend examples: scalar,
array and aligned construction, recoverable allocation failure, placement in
local storage, and destruction/reconstruction in existing heap storage.
`nothrow-placement.ll` adds imported placement callbacks and dynamic nothrow
alignment. The eight font/manifest pairs reproduce from the two bitcode modules;
measurements are in [nothrow-placement.json](benchmarks/nothrow-placement.json).
Generate C++ text with `-std=c++17 -O1 -fno-exceptions -fno-rtti
-fsized-deallocation -fno-discard-value-names -S -emit-llvm`, adding this host's
`-Xclang -disable-lifetime-markers` for LLVM 20 compatibility. Paired bitcode is
serialized from verified text by llvmlite/LLVM 20.1.8.

~~~sh
python languages/llvm/build.py languages/llvm/examples/clang-nothrow-placement.bc \
  --function nothrow_request -o /tmp/nothrow-request.ttf
python languages/llvm/run.py /tmp/nothrow-request.ttf 17
# 7: allocation failed beyond the default 16-byte per-request capacity
python languages/llvm/run.py /tmp/nothrow-request.ttf 4
# 1: allocation succeeded
~~~

By default, pointer-valued memory uses opaque 8-byte cells plus glyph-encoded provenance:
allocation identity, byte offset, byte lane and validity. It does not encode
host memory addresses. Full typed loads/stores and bulk copies preserve these
fields through dynamic addressing and predication. Arrays/structures can mix
pointer and integer fields, and an eight-byte zero fill produces null. Pointer
poison survives stores/copies and can be frozen normally.

Pointer payload bytes cannot be observed as integers: such loads report
`trap.pointer_as_integer`. Partial pointer overwrites, mixed pointer fragments
and nonzero integer-to-pointer memory reinterpretation report
`trap.pointer_representation` on a typed pointer load. A full untagged zero
representation is accepted as null; a partially overwritten tagged pointer is
not silently converted to null. This preserves pointer identity for the
supported operations without claiming arbitrary pointer-byte/ABI compatibility.

### Virtual pointer addresses

Use `--pointer-model virtual` on `build.py`, or
`compile_ir(..., pointer_model='virtual')` / `build(..., pointer_model='virtual')`,
for numeric pointer programs. The default remains `opaque` and preserves the
existing opaque-mode fonts and representation diagnostics.

~~~sh
python languages/llvm/build.py languages/llvm/examples/clang-pointers.bc \
  --function tagged_data --pointer-model virtual -o /tmp/tagged-data.ttf
python languages/llvm/run.py /tmp/tagged-data.ttf 100 1
# 107
~~~

The supported casts and masks follow the
[LLVM 20 conversion](https://releases.llvm.org/20.1.0/docs/LangRef.html#conversion-operations)
and [pointer mask](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-ptrmask-intrinsic)
contracts within this finite model. Virtual pointer bytes follow the data
layout's byte order. The default 64-bit layout uses
`(object_identity << 32) + byte_offset` modulo 2^64. Four-byte pointers use
compact address slots with the same region boundary as relative relocations.
Slot spacing starts at 8 KiB and grows for higher declared alignments, reducing
the number of identities available per region.
Null is zero. Defined data objects and function targets have distinct identities. These values are
chosen by the compiler and do not expose native process addresses. Alignment,
relative offsets and portable callback behavior can be compared with native
execution; absolute addresses and ordering between unrelated objects depend
on this model. The entry ABI carries values in integer registers. Ordinary
pointer entry parameters and results remain unsupported.

Scalar and fixed-vector `ptrtoint`/`inttoptr` accept i1–i128 with truncation or
zero extension at the declared pointer width. All integer-style pointer
`icmp` predicates compare modeled pointer bits. Scalar, fixed-vector, and
scalable-vector `llvm.ptrmask` use an integer mask matching the pointer index width and preserve
bits above that width. Global initializers accept pointer casts, `trunc`, and
symbolic integer `add`, `sub`, `mul`, `and`, `or`, and `xor` expressions when
the LLVM reader accepts the opcode. Arithmetic honors `nuw` and `nsw` and
can retain pointer origins for integer-encoded function tables. Non-default address spaces and non-integral pointer layouts
remain unsupported. Fixed VP pointer casts and numeric comparisons use this same
virtual address map and lane-local provenance; equality also works in opaque mode.
`inttoptr` supports `!dereferenceable` and `!dereferenceable_or_null` contracts.

Fixed-vector `extractelement` and `insertelement` constant expressions preserve
lane poison and pointer origins. An out-of-range index produces poison, as it
does for the corresponding instruction. LLVM folds fixed constant shuffles
into vector literals that can contain symbolic `extractelement` expressions.
[LLVM constant expressions](https://llvm.org/docs/LangRef.html#constant-expressions)

Both readers support scalar and fixed-vector `ptrtoaddr` instructions in text
IR and bitcode. Constant expressions require LLVM 22. In the virtual pointer
model the cast extracts the low index-width bits and preserves lane poison.
The resulting integer carries no allocation authority, so converting those
bits with `inttoptr` alone cannot authorize a load, store, or callback.
LLVM 20 preserves the instruction through import with metadata and bypasses
the optional LLVM optimization passes for a reachable compatibility cast.
[LLVM ptrtoaddr](https://releases.llvm.org/22.1.0/docs/LangRef.html#ptrtoaddr-to-instruction)

Allocation authority travels alongside integer values and memory bytes.
Arithmetic and byte reconstruction retain contributing origins; selections
and phis retain only the chosen arm, and elementwise vector operations retain
only the contributing lanes. Integer/pointer memory views, partial pointer
writes, bulk copies, internal calls and single-thread atomics preserve this
authority. An integer-to-pointer cast resolves its address against its valid
origins. An oversized offset cannot acquire a different allocation simply by
landing in its address bank. Bounds, liveness, readonly storage, alignment,
poison and indirect-call signatures continue to apply. An arbitrary integer
input can round-trip through a pointer as bits, but cannot authorize a load,
store or callback. This is a bounded provenance model, not a native address
space or a promise to support every integer-forged pointer program.

Each value is limited to 256 provenance origins. Cast resolution is charged
to the lowered-instruction budget; the existing gate and memory limits also
apply. For the default layout, manifests record `pointer_model: "virtual-provenance-v1"`,
`virtual_address_shift: 32`, and `pointer_origin_limit: 256`.

`llvm.load.relative` reads an aligned signed i32 displacement and adds it to
the address point. The integer index selects the slot in bytes. Numeric
displacements within one allocation work with both pointer models. Symbolic
displacements between allocations use `--pointer-model virtual` and retain the
origins of the relocated pointers. Modules using relative loads or 32-bit
symbolic relocations use 8 KiB virtual address slots, with region bits starting
at bit 27 and at most 16,383 nonzero indices per region. In this layout,
manifests report `virtual_address_shift: 13` and `virtual_address_region_shift: 27`.
[LLVM relative-load lowering](https://github.com/llvm/llvm-project/blob/llvmorg-20.1.0/llvm/lib/CodeGen/PreISelIntrinsicLowering.cpp#L89-L112)

Seven Clang examples in `pointers.c` cover tagged data/callbacks, pointer-byte
reconstruction and editing, pointer distance/alignment and numeric round trips.
Three entries in `pointer-addresses.ll` cover dynamic offsets, pointer masking
and vector casts. The ten fonts and their manifests are checked against paired
bitcode; timings and sizes are in [pointer-casts.json](benchmarks/pointer-casts.json).
Regenerate the C text with Clang `-O1 -fno-discard-value-names -S -emit-llvm`.
This host's Clang 22 also needs `-Xclang -disable-lifetime-markers` for the pinned
LLVM 20 parser; both new `.bc` fixtures are serialized from verified text by
llvmlite/LLVM 20.1.8.

Bulk copies support runtime lengths up to the finite allocation capacity.
`memmove` snapshots all source bytes before guarded writes. Ordinary `memcpy`
permits equal source/destination pointers and diagnoses other overlap as
`trap.memcpy_overlap`; `memcpy.inline` requires nonoverlap. Zero-length calls
do not dereference their pointers, while argument attributes still apply.
Misaligned/nonnull argument promises produce poison, `noundef` checks that
poison, and dereferenceability requires a valid live span. Invalid or overlong
copies report an error rather than returning a partially copied result.

A constant `true` volatile flag is supported for bulk copies, fills, patterned
fills, and column-major loads and stores. These accesses run in program order
over modeled stack, global, and heap storage within a shape.
[LLVM volatile memory accesses](https://releases.llvm.org/22.1.0/docs/LangRef.html#volatile-memory-accesses)

`llvm.experimental.memset.pattern` repeats a typed store using the type's
allocation stride. The last write needs only the type's store size. For example,
two i24 values can fit in seven bytes with a four-byte stride. Typed stores
preserve pointer provenance, floating-point payload bits, and independent
poison in vector lanes. A zero count leaves memory untouched. With a positive
count, a zero-byte pattern checks the destination as an empty store. LLVM 20
accepts integer patterns directly, and the compiler adapts newer typed overloads
from text IR and bitcode before LLVM 20 verification.
[LLVM patterned memory fills](https://releases.llvm.org/22.1.0/docs/LangRef.html#llvm-experimental-memset-pattern-intrinsic)

`llvm.objectsize` queries allocation extents without dereferencing pointers,
including after a stack object's lifetime has ended. Static queries return a
constant min/max bound when known allocation identities and constant offsets
are available. Optional finite pointer facts cover SSA selections/phis and
constant GEPs, with a 256-case precision cap. Unknown or larger sets use zero
for minimum queries and all ones for maximum queries. Static analysis may gain
precision through bounded call specialization and pointer copies. The sentinel
records conservative size knowledge.
Dynamic queries select the runtime allocation extent, subtract the byte offset
and clamp offsets beyond the object (including negative offsets) to
zero. Null returns zero unless the intrinsic's null-unknown flag requests the
unknown sentinel. Static negative offsets use the unknown sentinel. Poison
pointer queries refine to zero, matching LLVM's supported refinement. The three
mode flags must be constant `i1` values. Results are `i32` or `i64`; these queries
follow the [LLVM 20 object-size contract](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-objectsize-intrinsic).

The three checked C memory declarations assume standard library semantics.
They check the runtime byte count against the supplied destination-size bound
and report `trap.buffer_overflow` before copying/filling on failure. Successful
calls return the destination pointer and reuse the same overlap, poison,
pointer-provenance and actual-memory bounds checks as LLVM memory intrinsics.
An all-ones unknown destination bound does not bypass actual memory checks.
`memset` truncates its `i32` fill argument to a byte. Other signatures/ABIs and
`nobuiltin` calls are rejected; a caller's `"no-builtins"` attribute requires an
explicit `builtin` call. Defined functions with these names use their LLVM
bodies; the native custom-body test disables optimized library-name rewriting.
Finite indirect calls to these checked declarations use the supported library-callback profile. This support
uses the same bounded memory as the heap operations described above.

Two-argument lifetime markers follow **LLVM 20.1**. A local
object with a `lifetime.start` marker begins dead. Starting a dead object makes
it live with uninitialized bytes (refined to zero); starting an already-live
object poisons its contents. Ending a lifetime makes the object inaccessible;
ending an already-dead object is a no-op. Lifetimes are predicated and work
across bounded loop iterations. Markers must refer directly to a local alloca
or an all-zero GEP to it. Constant-count allocas accept their complete byte size
or `-1`. Variable-count allocas with a zero element stride also accept an
explicit size of zero. Other variable-count allocas require `-1`. Partial objects,
pointer parameters/globals, select/phi-derived bases and runtime marker sizes
remain outside this profile. These rules follow the LLVM 20
[lifetime markers](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-lifetime-start-intrinsic).

Both readers accept the LLVM 22 one-argument markers in text IR and bitcode.
They operate on an entire local alloca and treat a poison
operand as a no-op. Each start resets the contents to uninitialized bytes.
An ordinary load from a reserved stack object outside its lifetime produces
poison, and a store there reports `trap.invalid_memory`.
The compiler bypasses the optional LLVM pass pipeline for objects that use
one-argument markers.
[LLVM 22 object lifetimes](https://releases.llvm.org/22.1.0/docs/LangRef.html#object-lifetime)

Variable-count and non-entry allocas use the existing bounded stack banks.
Each executed loop allocation has a fresh identity. A marker in another block
selects the correct reserved instance through SSA predicates; it does not
require a compile-time-known pointer identity. Objects whose pointer reaches
a start marker begin dead, including when that marker is on an inactive path.
An end-only marker leaves the allocation initially live. Restart clears old
byte values, pointer payload tags and pointer authority, using zero as a valid
refinement of uninitialized bytes. A live-object restart produces poison.

Lifetime state is separate from reserved stack storage. Ending a lifetime does
not reclaim the frame's byte budget or invalidate a stack-save snapshot.
`stackrestore` releases later allocations, and a subsequent start/end marker
cannot recreate that storage: the font reports `invalid_memory`. An executed
marker with a poison size or pointer reports `unsupported_poison_lifetime`
and leaves the storage intact. Inactive calls suppress diagnostics and updates.
The existing allocation, total-memory and block-step limits continue to apply.
Manifests using variable-count/non-entry markers record
`dynamic_lifetime_model: "whole-object-bounded-stack-v1"`.

`dynamic-lifetimes.ll` demonstrates variable extents, conditional allocations,
loop-local lifetimes with stack restore and use-after-end diagnostics. Its
paired bitcode and four fonts exercise actual LLVM 20 markers. Independent
`dynamic-lifetimes-reference.c` and paired Clang text/bitcode check C99 VLA and
loop results. This host's Clang 22 emits a newer lifetime signature, so the C
reference disables those markers for the pinned LLVM 20 parser; native raw-IR
tests execute LLVM 20 markers directly.

~~~sh
python languages/llvm/run.py languages/llvm/fonts/dynamic_lifetime_last.ttf 3 42
# 46
python languages/llvm/run.py languages/llvm/fonts/loop_lifetime_sum.ttf 10 3
# 46
python languages/llvm/run.py languages/llvm/fonts/dynamic_lifetime_access.ttf 1 42 1
# WasmTrap: invalid_memory
~~~

| Resource | Default | Maximum |
| --- | ---: | ---: |
| Blocks executed per invocation | 16 | 128 |
| Call depth, including entry | 3 | 8 |
| Global and frame allocation bytes | 64 | 4,096 |
| Bytes per variable-count/non-entry alloca | 16 | 4,096 |
| Boolean gates, including output copies | 24,000 | 32,000 |
| Lowered instruction instances | 20,000 | 1,000,000 |
| Candidates per indirect call / unique destinations per indirect branch | 16 | 256 |
| Module initializer entries | 32 | 256 |
| Module destructors / pending exit callbacks | 16 | 128 |
| Callback executions per finalization | 16 | 128 |

Also bounded: source 1 MiB (text counts UTF-8 bytes; file reads are capped before parsing),
256 blocks/function, 256 direct aggregate elements,
4,096 aggregate tree nodes, aggregate depth 32, global-initializer graph depth 64,
and OpenType glyph/layout capacity. Entry arguments have a 32,766-bit total limit,
including flattened `byval` fields, checked during argument lowering.
Outputs and gates further reduce the available glyph capacity.
A 32,000 gate budget does not guarantee fitting 65,535 glyphs.
Compilation resource exhaustion raises `ResourceLimit`. Wide operations can
reach this bound quickly: a plain i128 multiplication or division fits the
default gate budget in isolation, but i128 overflow multiplication needs a
256-bit product and exceeds even the maximum gate budget. Such programs are
rejected explicitly; supported widths do not promise every program fits.
`--max-indirect-targets` and `--max-initializers` configure the new bounds.
Constructor invocations each count as a root call at depth one and use their
own block budget; all startup and entry stages share the gate, memory and
lowered-instruction budgets.

`--max-destructors` bounds both static module cleanup entries and the runtime
pending callback count. Registration above the pending cap reports
`ExecutionBoundExceeded: destructors`; consumed entries free pending capacity.
`--max-finalizer-steps` bounds callback executions in one finalization, including
new registrations drained by it. Exhaustion reports
`ExecutionBoundExceeded: finalizer_steps`. Explicit nested finalization has its
own step counter and consumes the ordinary call-depth budget. Module destructors
and implicit cleanup callbacks are root calls; explicit finalization callbacks
use the next definition-call depth. Registration/scan work counts toward lowered
instructions, and all stages share the existing gate and memory budgets. The
new limits appear in manifests only for programs using the lifecycle profile.

Variable-count allocations and fixed-size allocations outside the entry block
reserve bounded glyph byte banks. Their logical byte extent is computed from
the runtime element count and LLVM allocation stride. Loads, stores, bulk-memory
intrinsics, dereferenceability checks and inbounds GEPs check that extent; unused
bank capacity cannot be accessed. `--max-dynamic-alloca-bytes` sets the per-event
cap. Executing an allocation above that cap reports
`ExecutionBoundExceeded: dynamic_alloca_bytes`. Poison counts report undefined
behavior. Runtime zero counts create empty objects with no accessible bytes;
their chosen identities are distinct, one refinement allowed by LLVM.

Each potentially executed allocation event in bounded lowering gets its own
bank and identity. Constant high zero bits can reduce bank capacity without
specializing on input values. All banks count toward `--max-memory-bytes`;
stack restoration changes liveness rather than reclaiming compiler banks.
Loops may require a larger total byte budget even when each native iteration
reuses a small stack region. Normalization may eliminate allocations entirely,
so execution limits and diagnostics apply to the normalized program.

[Stack-save values](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-stacksave-intrinsic)
are opaque restore tokens. Restoration invalidates later
objects in the same invocation, preserves writes to earlier objects, and does
not restart ended lifetimes. Tokens can flow through SSA and typed pointer
memory. Null/poison/foreign-invocation tokens, and states containing allocations
already popped by an earlier restore, report `trap.invalid_stack_restore`.
Restoring such popped states is outside this subset. Comparing stack tokens as
ordinary pointer values reports `trap.stack_token_as_pointer`; token bits do not
encode a host stack address. Compile-time frame cleanup still invalidates all
callee-owned storage on return.

One step is **one basic-block execution**, including entry/exit, not one source
loop iteration. Still-active paths at `max_steps` set `limit.block_steps`.
Calls past `max_call_depth` set `limit.call_depth`. Decode raises
`ExecutionBoundExceeded`; partially executed accumulators are never valid.
The separate `--max-tail-calls` bound defaults to 16 transfers per tail chain.
An additional transfer reports `limit.tail_calls`.

~~~sh
/tmp/llvmfont-env/bin/python languages/llvm/build.py \
  languages/llvm/examples/loop.ll -o /tmp/loop.ttf --max-steps 16
/tmp/llvmfont-env/bin/python languages/llvm/run.py /tmp/loop.ttf 6
# 15
/tmp/llvmfont-env/bin/python languages/llvm/run.py /tmp/loop.ttf 7
# ExecutionBoundExceeded: block_steps
~~~

Larger bounds expand fonts. HarfBuzz can also stop a very large shaping run;
`IncompleteShaping` rejects uninitialized/misplaced cells without computing
missing operations in the decoder.

## Architecture

LLVM parses/verifies, the frontend validates the call graph, optional LLVM
passes normalize IR, and bounded SSA lowering produces shared Boolean circuits.

Text IR and bitcode accept LLVM 23's `noipa` and `nooutline` attributes,
including attribute groups and call sites. A module carrying `noipa` bypasses
the optional passes so older readers respect the interprocedural analysis
boundary. The pipeline performs no outlining. LLVM 20 and 22 retain the flags
as string attributes when serializing a parsed module. These readers also
accept bitcode carrying `nocreateundeforpoison`, which LLVM 23 emits for
intrinsics such as `llvm.copysign`. The `function-attributes-23.ll` example
and its LLVM 23.1.7 bitcode also exercise
`denormal_fpenv` and `!callgraph` on functions and `!callee_type` on an
indirect call. LLVM 22 receives equivalent call-site tuples with a leading
zero. The function-level `!callgraph` tuples retain their LLVM 23 form.
[LLVM 23 function attributes](https://releases.llvm.org/23.1.0/docs/LangRef.html#function-attributes),
[LLVM 23 call-graph metadata](https://releases.llvm.org/23.1.0/docs/LangRef.html#callgraph-metadata)

Control is a finite predicated state machine expanded at compile time. Each
tick reads an SSA snapshot and incoming-edge predicates. Phi nodes read that
snapshot in parallel. Enabled blocks compute dataflow, guarded writes update
the next snapshot, and branches enable the next tick. Mutually exclusive
predicates guard memory effects and calls. Each call expands another bounded
invocation. No runtime input values are used for specialization.

The shared backend folds constants, shares gates and removes dead wires.
Local truth tables have at most four dynamic bits per gate. Ordered GSUB
lookups compute them on a glyph tape. Scratch/output cells start uninitialized;
even identity/constant outputs are materialized through GSUB. Existing PUA ABI,
table packing, digest checking and HarfBuzz bindings are reused unchanged.
Global constructors and checked dispatch lower to this same circuit graph;
the Python/JavaScript runtime does not execute callbacks or startup functions.

Repository builds additionally use `fontbuild.compact_layout` to share repeated
data inside bounded extension-subtable windows. The smaller encoding preserves
every layout record, glyph ID, rule and execution bound. It is retained only
when all offsets fit and the table shrinks by no more than twofold, preserving
the compactor's sanitizer-work guard. Copied language directories without the
optional `fontbuild` package keep the original representation and runtime ABI.

## Regenerate C and Rust examples

From the repository root, tested with Apple Clang 17 and Rust 1.90.0:

~~~sh
clang -S -emit-llvm -O0 languages/llvm/examples/programs.c \
  -o languages/llvm/examples/clang.ll
clang -c -emit-llvm -O0 languages/llvm/examples/programs.c \
  -o languages/llvm/examples/clang.bc
rustc --crate-type=lib --edition=2021 --emit=llvm-ir \
  -C opt-level=1 -C panic=abort languages/llvm/examples/programs.rs \
  -o languages/llvm/examples/rust.ll
rustc --crate-type=lib --edition=2021 --emit=llvm-bc \
  -C opt-level=1 -C panic=abort languages/llvm/examples/programs.rs \
  -o languages/llvm/examples/rust.bc
/tmp/llvmfont-env/bin/python languages/llvm/build_examples.py
~~~

Regenerate the optimized intrinsic examples with the same frontends:

~~~sh
clang -S -emit-llvm -O1 -fno-vectorize -fno-slp-vectorize \
  languages/llvm/examples/intrinsics.c -o languages/llvm/examples/clang-intrinsics.ll
clang -c -emit-llvm -O1 -fno-vectorize -fno-slp-vectorize \
  languages/llvm/examples/intrinsics.c -o languages/llvm/examples/clang-intrinsics.bc
rustc --crate-type=lib --edition=2021 --emit=llvm-ir \
  -C opt-level=1 -C panic=abort languages/llvm/examples/intrinsics.rs \
  -o languages/llvm/examples/rust-intrinsics.ll
rustc --crate-type=lib --edition=2021 --emit=llvm-bc \
  -C opt-level=1 -C panic=abort languages/llvm/examples/intrinsics.rs \
  -o languages/llvm/examples/rust-intrinsics.bc
~~~

Regenerate the saturation/state/pointer examples similarly:

~~~sh
clang -S -emit-llvm -O1 -fno-vectorize -fno-slp-vectorize \
  languages/llvm/examples/state.c -o languages/llvm/examples/clang-state.ll
clang -c -emit-llvm -O1 -fno-vectorize -fno-slp-vectorize \
  languages/llvm/examples/state.c -o languages/llvm/examples/clang-state.bc
rustc --crate-type=lib --edition=2021 --emit=llvm-ir \
  -C opt-level=1 -C panic=abort languages/llvm/examples/state.rs \
  -o languages/llvm/examples/rust-state.ll
rustc --crate-type=lib --edition=2021 --emit=llvm-bc \
  -C opt-level=1 -C panic=abort languages/llvm/examples/state.rs \
  -o languages/llvm/examples/rust-state.bc
~~~

Regenerate callback and constructor examples:

~~~sh
clang -S -emit-llvm -O1 -fno-vectorize -fno-slp-vectorize \
  languages/llvm/examples/dispatch.c -o languages/llvm/examples/clang-dispatch.ll
clang -c -emit-llvm -O1 -fno-vectorize -fno-slp-vectorize \
  languages/llvm/examples/dispatch.c -o languages/llvm/examples/clang-dispatch.bc
clang -S -emit-llvm -O0 languages/llvm/examples/constructors.c \
  -o languages/llvm/examples/clang-constructors.ll
clang -c -emit-llvm -O0 languages/llvm/examples/constructors.c \
  -o languages/llvm/examples/clang-constructors.bc
rustc --crate-type=lib --edition=2021 --emit=llvm-ir \
  -C opt-level=1 -C panic=abort languages/llvm/examples/dispatch.rs \
  -o languages/llvm/examples/rust-dispatch.ll
rustc --crate-type=lib --edition=2021 --emit=llvm-bc \
  -C opt-level=1 -C panic=abort languages/llvm/examples/dispatch.rs \
  -o languages/llvm/examples/rust-dispatch.bc
~~~

The alias examples additionally use Rust at two optimization levels:

~~~sh
rustc --crate-type=lib --edition=2021 --emit=llvm-ir \
  -C opt-level=1 -C panic=abort languages/llvm/examples/aliases.rs \
  -o languages/llvm/examples/rust-aliases.ll
rustc --crate-type=lib --edition=2021 --emit=llvm-bc \
  -C opt-level=1 -C panic=abort languages/llvm/examples/aliases.rs \
  -o languages/llvm/examples/rust-aliases.bc
rustc --crate-type=lib --edition=2021 --emit=llvm-ir \
  -C opt-level=2 -C panic=abort languages/llvm/examples/aliases.rs \
  -o languages/llvm/examples/rust-merged-aliases.ll
rustc --crate-type=lib --edition=2021 --emit=llvm-bc \
  -C opt-level=2 -C panic=abort languages/llvm/examples/aliases.rs \
  -o languages/llvm/examples/rust-merged-aliases.bc
~~~

Aggregate ABI examples use the host Clang ABI, an x86-64 Clang variant, and Rust:

~~~sh
clang -S -emit-llvm -O1 -fno-vectorize -fno-slp-vectorize \
  languages/llvm/examples/abi.c -o languages/llvm/examples/clang-abi.ll
clang -c -emit-llvm -O1 -fno-vectorize -fno-slp-vectorize \
  languages/llvm/examples/abi.c -o languages/llvm/examples/clang-abi.bc
clang -target x86_64-apple-macosx11.0.0 -S -emit-llvm -O1 \
  -fno-vectorize -fno-slp-vectorize languages/llvm/examples/abi.c \
  -o languages/llvm/examples/clang-byval.ll
clang -target x86_64-apple-macosx11.0.0 -c -emit-llvm -O1 \
  -fno-vectorize -fno-slp-vectorize languages/llvm/examples/abi.c \
  -o languages/llvm/examples/clang-byval.bc
rustc --crate-type=lib --edition=2021 --emit=llvm-ir \
  -C opt-level=1 -C panic=abort languages/llvm/examples/abi.rs \
  -o languages/llvm/examples/rust-abi.ll
rustc --crate-type=lib --edition=2021 --emit=llvm-bc \
  -C opt-level=1 -C panic=abort languages/llvm/examples/abi.rs \
  -o languages/llvm/examples/rust-abi.bc
~~~

Regenerate bit operations and hints (Rust 1.90.0; Clang 17):

~~~sh
clang -S -emit-llvm -O1 -fno-vectorize -fno-slp-vectorize \
  -Xclang -disable-llvm-passes languages/llvm/examples/bits.c \
  -o languages/llvm/examples/clang-bits.ll
clang -c -emit-llvm -O1 -fno-vectorize -fno-slp-vectorize \
  -Xclang -disable-llvm-passes languages/llvm/examples/bits.c \
  -o languages/llvm/examples/clang-bits.bc
rustc --crate-type=lib --edition=2021 --emit=llvm-ir \
  -C opt-level=1 -C panic=abort languages/llvm/examples/bits.rs \
  -o languages/llvm/examples/rust-bits.ll
rustc --crate-type=lib --edition=2021 --emit=llvm-bc \
  -C opt-level=1 -C panic=abort languages/llvm/examples/bits.rs \
  -o languages/llvm/examples/rust-bits.bc
~~~

Regenerate load metadata and pointer assumptions:

~~~sh
clang -S -emit-llvm -O1 -fno-vectorize -fno-slp-vectorize \
  languages/llvm/examples/contracts.c -o languages/llvm/examples/clang-contracts.ll
clang -c -emit-llvm -O1 -fno-vectorize -fno-slp-vectorize \
  languages/llvm/examples/contracts.c -o languages/llvm/examples/clang-contracts.bc
rustc --crate-type=lib --edition=2021 --emit=llvm-ir \
  -C opt-level=1 -C panic=abort languages/llvm/examples/contracts.rs \
  -o languages/llvm/examples/rust-contracts.ll
rustc --crate-type=lib --edition=2021 --emit=llvm-bc \
  -C opt-level=1 -C panic=abort languages/llvm/examples/contracts.rs \
  -o languages/llvm/examples/rust-contracts.bc
~~~

Regenerate variable-length stack-array examples:

~~~sh
clang -S -emit-llvm -O1 -fno-vectorize -fno-slp-vectorize \
  languages/llvm/examples/vla.c -o languages/llvm/examples/clang-vla.ll
clang -c -emit-llvm -O1 -fno-vectorize -fno-slp-vectorize \
  languages/llvm/examples/vla.c -o languages/llvm/examples/clang-vla.bc
clang -S -emit-llvm -O0 languages/llvm/examples/vla.c \
  -o languages/llvm/examples/clang-vla-raw.ll
clang -c -emit-llvm -O0 languages/llvm/examples/vla.c \
  -o languages/llvm/examples/clang-vla-raw.bc
~~~

Regenerate object-size and fortified-memory examples:

~~~sh
clang -S -emit-llvm -O1 -fno-vectorize -fno-slp-vectorize \
  languages/llvm/examples/objectsize.c -o languages/llvm/examples/clang-objectsize.ll
clang -c -emit-llvm -O1 -fno-vectorize -fno-slp-vectorize \
  languages/llvm/examples/objectsize.c -o languages/llvm/examples/clang-objectsize.bc
clang -S -emit-llvm -O0 languages/llvm/examples/objectsize.c \
  -o languages/llvm/examples/clang-objectsize-raw.ll
clang -c -emit-llvm -O0 languages/llvm/examples/objectsize.c \
  -o languages/llvm/examples/clang-objectsize-raw.bc
~~~

Regenerate odd-width and 128-bit examples:

~~~sh
clang -S -emit-llvm -O1 -fno-vectorize -fno-slp-vectorize \
  languages/llvm/examples/wide.c -o languages/llvm/examples/clang-wide.ll
clang -c -emit-llvm -O1 -fno-vectorize -fno-slp-vectorize \
  languages/llvm/examples/wide.c -o languages/llvm/examples/clang-wide.bc
rustc --crate-type=lib --edition=2021 -C opt-level=1 -C panic=abort \
  --emit=llvm-ir languages/llvm/examples/wide.rs -o languages/llvm/examples/rust-wide.ll
rustc --crate-type=lib --edition=2021 -C opt-level=1 -C panic=abort \
  --emit=llvm-bc languages/llvm/examples/wide.rs -o languages/llvm/examples/rust-wide.bc
~~~

`wide.c` includes `_BitInt(33)`, `unsigned __int128`, and a loop that Clang
optimizes into an i33 closed-form sum. `wide.rs` uses wrapping/saturating u128
addition and rotation. Native reference shims use pairs of u64 parts to avoid
assuming that Python's C ABI can pass a scalar i128 directly.

Regenerate fixed-vector examples:

~~~sh
clang -S -emit-llvm -O2 languages/llvm/examples/vectors.c \
  -o languages/llvm/examples/clang-vectors.ll
clang -c -emit-llvm -O2 languages/llvm/examples/vectors.c \
  -o languages/llvm/examples/clang-vectors.bc
rustc --crate-type=lib --edition=2021 -C opt-level=3 -C panic=abort \
  --emit=llvm-ir languages/llvm/examples/vectors.rs -o languages/llvm/examples/rust-vectors.ll
rustc --crate-type=lib --edition=2021 -C opt-level=3 -C panic=abort \
  --emit=llvm-bc languages/llvm/examples/vectors.rs -o languages/llvm/examples/rust-vectors.bc
~~~

The Clang example combines explicit four-lane vectors, shuffles, dynamic lane
selection, integer reduction, and a bounded scalar loop with an optimized vector
load/reduction. Stable Rust array code emits an eight-lane load/reduction in an
internal function with pointer parameters. Font entry points retain ordinary
scalar arguments, while the hand-written `vectors.ll` exposes lane registers
directly. Tests compare both frontends' `.ll` and `.bc` against native shared
libraries with optional LLVM optimization on and off.

Regenerate masked/packed examples:

~~~sh
clang -S -emit-llvm -O2 -target x86_64-unknown-linux-gnu -mavx2 \
  languages/llvm/examples/masked.c -o languages/llvm/examples/clang-masked.ll
clang -c -emit-llvm -O2 -target x86_64-unknown-linux-gnu -mavx2 \
  languages/llvm/examples/masked.c -o languages/llvm/examples/clang-masked.bc
rustc --crate-type=lib --edition=2021 -C opt-level=3 -C panic=abort \
  --emit=llvm-ir languages/llvm/examples/masked.rs -o languages/llvm/examples/rust-masked.ll
rustc --crate-type=lib --edition=2021 -C opt-level=3 -C panic=abort \
  --emit=llvm-bc languages/llvm/examples/masked.rs -o languages/llvm/examples/rust-masked.bc
~~~

Clang's x86 AVX2 target emits a real four-lane masked load for a bounded,
predicated tail loop. The font executes the resulting target-independent LLVM
operations; no AVX2 instructions execute during shaping. Its native reference
is compiled from the same C source for the host, using the same u32 arithmetic
and array layout. Rust and C byte-packing/expansion programs provide additional
native references and frontend IR/bitcode. The Rust unchecked array accesses
have a documented bound: at lane i, at most i prior lanes were selected.
The hand-written `masked.ll` computes the same word-packing operations using
masked byte memory and a runtime prefix counter, plus a two-byte tail-load
demonstration and pure vector compression.

`floating-masked-lanes.ll` combines floating-point compaction, last-active
extraction, compress-store, and expand-load. A predicated splat supplies
the passthrough values. The demo returns both the compacted and expanded
vectors and the last active value, all as integer bit patterns.
The `half-vector-search.ll` demo combines binary16 compaction and last-active
extraction with the same mask. Enabled lanes pack in input order, and unfilled
slots come from the corresponding passthrough lanes.

~~~sh
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/packed_word.ttf 0x11223344 5
# 8772 (0x2244)
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/masked_tail.ttf 0x1234 2
# 4660
~~~

Regenerate indexed-load and callback examples:

~~~sh
clang -O2 -target x86_64-unknown-linux-gnu -march=skylake -emit-llvm -S \
  languages/llvm/examples/indirect-vectors.c -o languages/llvm/examples/clang-indirect-vectors.ll
clang -O2 -target x86_64-unknown-linux-gnu -march=skylake -emit-llvm -c \
  languages/llvm/examples/indirect-vectors.c -o languages/llvm/examples/clang-indirect-vectors.bc
rustc --edition=2021 -C opt-level=3 -C panic=abort --crate-type=lib \
  --emit=llvm-ir languages/llvm/examples/indirect-vectors.rs -o languages/llvm/examples/rust-indirect-vectors.ll
rustc --edition=2021 -C opt-level=3 -C panic=abort --crate-type=lib \
  --emit=llvm-bc languages/llvm/examples/indirect-vectors.rs -o languages/llvm/examples/rust-indirect-vectors.bc
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/gather_values.ttf 7 11 13 17 0x00010203 5
# 17 0 11 0
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/compressed_call.ttf 10 5 1
# 13
~~~

The Skylake target emits a genuine masked gather for the portable indexed sum.
The same C source is compiled for host-native comparison, preserving its u32
arithmetic and array layout. The hand-written `pointer-vectors.ll` also gathers
function pointers, copies pointer vectors through memory, compresses callbacks,
and invokes the runtime-selected callback. Its pure-compress reference is an
independent native C/Rust callback-selection loop, avoiding the LLVM 20 ARM
code-generation limitation described below. No x86 machine instructions execute
during shaping.

Regenerate byte-library examples:

~~~sh
clang -O2 -emit-llvm -S languages/llvm/examples/bytes.c -o languages/llvm/examples/clang-bytes.ll
clang -O2 -emit-llvm -c languages/llvm/examples/bytes.c -o languages/llvm/examples/clang-bytes.bc
rustc --edition=2021 -C opt-level=3 -C panic=abort --crate-type=lib \
  --emit=llvm-ir languages/llvm/examples/bytes.rs -o languages/llvm/examples/rust-bytes.ll
rustc --edition=2021 -C opt-level=3 -C panic=abort --crate-type=lib \
  --emit=llvm-bc languages/llvm/examples/bytes.rs -o languages/llvm/examples/rust-bytes.bc
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/clang_byte_find.ttf 0x0102030405060708 5 8
# 5 (found byte); 256 represents no match
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/rust_byte_order.ttf 255 128 8
# 1
~~~

The C examples retain genuine byte-library calls through noinline helpers.
Rust slice equality and ordering naturally emit `memcmp`; its byte search and
length loops provide additional independent native references. Eight new fonts
exercise comparisons, unsigned bytes, pointer-returning searches, terminators,
bounded lengths and Rust's three-way comparison intrinsic. The C/Rust sources
use wrapping unsigned results for negative comparison signs.

The six `strings.c` entry points add first/last character positions, copying,
padding/truncation and end-pointer results. Regenerate their textual fixture:

~~~sh
clang -O1 -Xclang -disable-lifetime-markers -fno-discard-value-names \
  -emit-llvm -S languages/llvm/examples/strings.c \
  -o languages/llvm/examples/clang-strings.ll
# Serialize with the pinned LLVM parser for a compatible .bc fixture.
/tmp/llvmfont-env/bin/python - <<'PY'
from pathlib import Path
from llvmlite import binding as llvm
path = Path('languages/llvm/examples/clang-strings.ll')
with llvm.parse_assembly(path.read_text()) as module:
    module.verify()
    path.with_suffix('.bc').write_bytes(module.as_bitcode())
PY
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/clang_string_last.ttf 0x01020102 2
# 2
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/clang_string_pad_end.ttf 0x01020102 3
# 3
~~~

The checked-in text uses Clang 22.0.0 ROCm at `-O1`; its paired bitcode uses
LLVM 20.1.8. Disabling frontend lifetime markers avoids Clang 22's changed
intrinsic signature while retaining real string calls. All computation still
executes through the existing glyph-memory circuits. Measurements for these
six fonts are recorded separately in [string-library.json](benchmarks/string-library.json).

`string-append.c` adds eight entry points for concatenation and the six fortified
string operations. Regenerate `clang-string-append.ll` using the same Clang
options above, and serialize it to `clang-string-append.bc` with the pinned
LLVM parser. The destination sizes remain runtime inputs in these examples:

~~~sh
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/clang_checked_string_concat.ttf 0x6261 0x6463 5
# 1684234849 (the bytes "abcd" and a NUL)
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/clang_checked_string_concat.ttf 0x6261 0x6463 4
# WasmTrap: buffer_overflow
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/clang_checked_string_pad_end.ttf 0x636261 2 2
# 2
~~~

Measurements for these eight fonts are in [string-append.json](benchmarks/string-append.json).

Regenerate the C++ template and inline-variable examples:

~~~sh
clang++ -std=c++17 -O0 -fno-exceptions -fno-rtti -fno-threadsafe-statics \
  -target x86_64-unknown-linux-gnu -emit-llvm -S \
  languages/llvm/examples/templates.cpp -o languages/llvm/examples/clang-templates.ll
clang++ -std=c++17 -O0 -fno-exceptions -fno-rtti -fno-threadsafe-statics \
  -target x86_64-unknown-linux-gnu -emit-llvm -c \
  languages/llvm/examples/templates.cpp -o languages/llvm/examples/clang-templates.bc
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/cpp_template_dispatch.ttf 1 10
# 19
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/cpp_inline_constructor.ttf 5
# 22
~~~

Clang emits real ODR globals/functions, COMDATs, and an associated constructor.
The examples exercise templates, inline variables, callback tables and mutable
state. The original fonts retain `-fno-threadsafe-statics`;
`clang-templates-default.ll/.bc` demonstrate the default atomic flag loads and
`__cxa_guard_*` calls using the single-thread guard runtime described below.
Exceptions, RTTI runtimes and general C++ library calls remain outside this
subset. The handwritten `odr.ll` adds ODR aliases and aliased entry dispatch.

Regenerate the atomic examples:

~~~sh
clang -std=c11 -O1 -emit-llvm -S languages/llvm/examples/atomics.c -o languages/llvm/examples/clang-atomics.ll
clang -std=c11 -O1 -emit-llvm -c languages/llvm/examples/atomics.c -o languages/llvm/examples/clang-atomics.bc
rustc --edition=2021 -C opt-level=3 -C panic=abort --crate-type=lib \
  --emit=llvm-ir languages/llvm/examples/atomics.rs -o languages/llvm/examples/rust-atomics.ll
rustc --edition=2021 -C opt-level=3 -C panic=abort --crate-type=lib \
  --emit=llvm-bc languages/llvm/examples/atomics.rs -o languages/llvm/examples/rust-atomics.bc
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/clang_atomic_sequence.ttf 7 5 3
# 64424509447: old value 7, final value 15 in the high 32 bits
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/atomic_dispatch.ttf 1 10
# 63
~~~

C11 and Rust atomic programs retain real atomic instructions: store/load,
fetch-add/xor, fences, strong CAS and a bounded weak-CAS retry loop. The same
sources are compiled into native shared libraries for comparison. The font
chooses no spurious weak-CAS failures; its retry loop therefore succeeds on the
first uncontended attempt. `atomic-dispatch.ll` exchanges function pointers
atomically and invokes both the original and current callbacks. Numeric pointer
casts require virtual pointer mode. The font also executes floating-point
atomic arithmetic through GSUB using the closed single-thread model.

`llvm.memcpy.element.unordered.atomic`, `llvm.memmove.element.unordered.atomic`
and `llvm.memset.element.unordered.atomic` use the same model. They accept
default-space pointers, i1–i128 byte counts, and a constant i32 element size
that is a positive power of two. Every pointer needs an explicit call-site `align`
attribute at least as large as the element. These contracts are checked before
optional optimization.

The byte count must be a positive multiple of the element size. An executed
zero/non-multiple count or poison count/element control reports
`undefined_behavior` and suppresses the transfer. Pointer poison and alignment
violations report `invalid_memory`. The full source and destination spans must
be in bounds before an atomic transfer can begin. Readonly checks still apply.
Atomic `memcpy` rejects all overlap, including identical nonempty pointers;
`memmove` snapshots the source to preserve overlapping moves. This follows
LLVM's [element-wise atomic memory contracts](https://releases.llvm.org/20.1.0/docs/LangRef.html#element-wise-atomic-memory-intrinsics).

Copies preserve typed pointer payloads in opaque and virtual modes, including
within elements larger than 16 bytes when the allocation fits the memory budget.
As with scalar atomics, copied/fill poison bytes are
outside this profile: `unsupported_poison_atomic` reports them before writes.
No concurrent invocation can observe intermediate bytes because each shape
owns fresh memory. The font executes no host atomic calls. Retained operations
appear in `atomic_memory_intrinsics` alongside the existing
`atomic_memory_model: "single-thread-per-shape"`.

In opaque mode, optional LLVM normalization is bypassed for modules using these
intrinsics: SROA can turn pointer payloads into integer loads and `inttoptr`,
which require virtual-pointer mode. Manifests record
`optimization_skipped: {"reason":"atomic-memory-pointer-payloads"}`. Virtual
mode permits normalization; circuit folding and sharing are always enabled.
Clang fixtures use `-O1`/`-O2` so its alignment inference adds the mandatory
intrinsic argument attributes:

~~~sh
clang -std=c11 -O1 -Xclang -disable-lifetime-markers -fno-discard-value-names \
  -S -emit-llvm languages/llvm/examples/atomic-memory.c \
  -o languages/llvm/examples/clang-atomic-memory.ll
python languages/llvm/run.py languages/llvm/fonts/atomic_copy_pointer.ttf 42
# 42
python languages/llvm/run.py languages/llvm/fonts/atomic_copy_wide.ttf 42 19
# 42 19
~~~

The guard runtime implements the [Itanium one-time construction API](https://itanium-cxx-abi.github.io/cxx-abi/abi.html#once-ctor)
for standard `ccc` declarations through direct or finite indirect calls: `i32 __cxa_guard_acquire(ptr)` and
`void __cxa_guard_release/abort(ptr)`. Guard storage must be writable, aligned
to eight bytes, and contain eight accessible bytes in the existing little-endian,
64-bit-pointer model. Manifests record `cxx_guard_runtime: "single-thread-guard64"`.
Acquire returns one for an uninitialized guard and zero after release; abort
permits a later retry. The completion byte stays zero during initialization and
becomes one on release. Private state occupies the next byte: canonical i64
states are 0 (empty), 256 (pending), and 1 (complete). Other encodings report
`unsupported_guard_state`; observed poison reports `unsupported_poison_guard`.
Programs inspecting runtime-private guard bytes are outside this ABI subset.

Acquiring the same pending guard reports `recursive_static_initialization`.
Release/abort require a pending guard, otherwise `invalid_guard_transition`.
Different pending guards support nested initialization. Addresses, storage
lifetimes, pointer provenance, declaration/call attributes and predicated side
effects use the ordinary memory and call machinery. Custom defined guard
functions execute their bodies and bypass optional LLVM library simplification;
`nobuiltin` declarations remain explicitly rejected under builtin controls.
There is no waiting, cross-thread synchronization, exception unwinding or host
guard runtime during shaping. ARM32 guards and MSVC initialization APIs remain
unsupported. Default Clang C++ statics work without `-fno-threadsafe-statics`;
nontrivial destructors use the bounded registration/finalization profile above.

Regenerate the default-guard examples (Clang C++17, no thread-safety override):

~~~sh
clang++ -std=c++17 -O0 -fno-exceptions -fno-rtti \
  -target x86_64-unknown-linux-gnu -emit-llvm -S \
  languages/llvm/examples/guards.cpp -o languages/llvm/examples/clang-guards.ll
clang++ -std=c++17 -O0 -fno-exceptions -fno-rtti \
  -target x86_64-unknown-linux-gnu -emit-llvm -c \
  languages/llvm/examples/guards.cpp -o languages/llvm/examples/clang-guards.bc
# Repeat with templates.cpp and output clang-templates-default.ll/.bc.
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/cpp_local_once.ttf 7 99
# 120259084316: initialization from 7 is reused for the second call.
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/guard_retry.ttf 1 1
# 16842759: abort, retry, release, and selected independent guard.
~~~

Fixed-point intrinsics operate on encoded integers, without floating-point
execution. All eight `llvm.[su]{mul,div}.fix[.sat]` families accept i1–i128
scalars and vectors within the existing lane and gate limits. Scalable
vectors use the exact entry scale. The i32 arithmetic scale is a
compile-time immediate: 0 through N−1 for signed operands, 0 through N for
unsigned N-bit operands. Invalid scales are rejected before optional LLVM
optimization. Manifests record `fixed_point_model: "scaled-integer-v1"` when
fixed-point calls remain in the lowered program.

Multiplication forms an exact 2N-bit product, then discards the scale's low
bits, selecting rounding toward negative infinity (downward for unsigned).
Division scales the numerator in 2N bits, divides magnitudes, and restores the
sign, selecting rounding toward zero. The resulting wide integer is checked
against the destination range; `.sat` clamps to its signed/unsigned endpoints.
Unsaturated overflow and zero divisors report `undefined_behavior` on executed
operations. Saturating division still rejects a zero divisor. Poison payloads
propagate per lane, with poison divisors reporting undefined behavior; `freeze`
retains the defined vector lanes. Inactive control-flow paths suppress faults.
Optional LLVM optimization may remove unused arithmetic or choose a different
permitted constant-folding result; UB diagnostics are not a promise that all
undefined inputs will be detected after optimization.

The [LLVM fixed-point contract](https://releases.llvm.org/20.1.0/docs/LangRef.html#fixed-point-arithmetic-intrinsics)
allows either adjacent rounding result when precision is lost. Native tests
require exact agreement for exact results and compare inexact results with both
permitted neighbors. They also assert the backend's selected rounding. Native
references are never invoked on zero divisors or unsaturated overflow boundaries.
The ARM LLVM 20 backend cannot generate i128 fixed-point division, so bounded
wide cases use independent native integer arithmetic whose numerator fits i128.
Fully dynamic i128 fixed-point operations at scale 64 exceed the current gate
budget and fail explicitly; constant operands and narrower entries enable
useful wide specialization. No runtime inputs are used for this specialization.

Regenerate Clang's fixed-point C examples:

~~~sh
clang -ffixed-point -O1 -emit-llvm -S languages/llvm/examples/fixed.c \
  -o languages/llvm/examples/clang-fixed.ll
clang -ffixed-point -O1 -emit-llvm -c languages/llvm/examples/fixed.c \
  -o languages/llvm/examples/clang-fixed.bc
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/clang_fixed_mul.ttf 128 192
# 192: signed short _Accum, scale 7, computes 1.0 * 1.5.
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/clang_fixed_sat_div.ttf 30000 1
# 32767: division saturates at the signed endpoint.
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/fixed_wide_div.ttf 13
# 2147483648, 0: low/high parts of the i128 result.
~~~

`fixed.c` uses integer arguments/results containing raw `_Accum`/`_Fract` bit
patterns, copied with `__builtin_memcpy` to avoid C aliasing violations. Clang
emits real fixed-point intrinsics; the font performs scaled arithmetic on new
runtime values. `fixed.ll` adds signed vector saturation and a bounded i64-entry,
i128-result division. `fixed.bc` contains the same handwritten program as bitcode.

Runtime checks can terminate execution with `llvm.trap`, `llvm.ubsantrap`,
or a standard `ccc void @abort()` declaration, through direct or finite indirect
calls. They report
`explicit_trap`, `ubsantrap`, or `abort`, respectively. A predicated halt wire
stops later instructions, caller continuations, subsequent constructors and
entry execution on that input. Return promises and result-buffer reads are
suppressed after termination. Other inputs to the same font continue normally;
no halted state persists between shaping calls. Shaping still runs its lookup
stages; halt predicates mask subsequent program effects, and decoding reports
the fault instead of a numerical result. Manifests record
`termination_model: "trap-stops-shape-v1"` and the used terminating callees.
UBSan's i8 failure argument must be constant. Its integer codes are retained in
`ubsantrap_codes`; the shared register ABI reports the common `ubsantrap`
diagnostic rather than an architecture-specific trap payload. This supports
Clang sanitizer trap mode without a sanitizer runtime. Debugger traps, exception
unwinding and resumable traps remain unsupported.

A defined function named `abort` executes its actual body; recognized custom
library definitions bypass optional LLVM library simplification. Declaration
`nobuiltin` and caller builtin-control restrictions follow the existing library
policy. Other external process/runtime functions still require implementations
or explicit compiler support.

`llvm.prefetch.p0` is a no-op hint. The constant i32 arguments are read/write
0–1, locality 0–3, and data/instruction cache 0–1. The hint itself introduces no
memory read, write, pointer validity check or poison fault; call-site promises
such as `noundef` still apply. Normal loads/stores retain their bounds and
lifetime checks. `llvm.donothing` also lowers without runtime work.
`llvm.ssa.copy` preserves input values and poison for supported integers,
default-space pointers, IEEE floating-point payloads, vectors, and aggregates.
Pointer laundering and stripping preserve
address, aliasing and opaque provenance. LLVM's invariant-group optimization
identity requires no extra glyph state; the backend executes ordinary memory
operations. Manifests list these operations in `passthrough_intrinsics`.

Constant GEP `inrange(Start, End)` is accepted as an additional promise about
pointer uses, without changing the address calculation. Its extra use
constraints are not tracked by the backend; violations of this promise are not
guaranteed to be diagnosed. Existing `inbounds` poison and ordinary memory
bounds checks remain active. Manifests record `inrange_gep: "assumption-only"`.
This enables Clang's vtable address points. The strict-vtable C++ examples
exercise real virtual calls, three vtables, placement construction and object
reconstruction with changed dynamic type. Their two demo fonts use a 128-byte
memory bank for vtables and stack storage; the other demos retain 64 bytes.
These demonstrations cover 64-bit Itanium single-inheritance vtables and
trivial destruction. Integer-encoded vtable offsets require the opt-in virtual
pointer model. Clang's `-fexperimental-relative-c++-abi-vtables` uses signed
i32 entries, including references to RTTI proxies and closed function targets
spelled `dso_local_equivalent`. Virtual calls through these tables include
calls through member-function pointers. Clang's `typeid` lookup through the
RTTI proxy can retrieve the dynamic type's RTTI address. Calls to the Itanium
stubs `__cxa_pure_virtual` and `__cxa_deleted_virtual` terminate the shape with
`trap.pure_virtual` and `trap.deleted_virtual`, respectively. These stubs can
occupy named slots for C-convention virtual methods with any signature.
Bounded C++ allocation
and destructor registration are described above.
[Clang relative vtable generation](https://github.com/llvm/llvm-project/blob/llvmorg-20.1.0/clang/lib/CodeGen/CGVTables.cpp#L584)

The Itanium `__dynamic_cast` runtime reads the offset to the complete object
and its class RTTI from classic or relative vtables. It resolves downcasts
and sibling cross-casts using public inheritance paths and the identity of
each subobject. Shared virtual bases count once, and repeated nonvirtual
bases retain distinct identities. The runtime accepts source and target RTTI
selected at run time from the closed module and can ignore the ABI's offset
hint. A failed pointer cast returns null. Clang-generated failed reference
casts use `__cxa_bad_cast`, which throws `std::bad_cast` through the same
exception runtime used for other typed catches. Both vtable layouts support
the exception's virtual `what()` method. Relative vtables and pointer-encoded
offsets use `--pointer-model virtual`.
[Itanium RTTI and dynamic cast algorithm](https://itanium-cxx-abi.github.io/cxx-abi/abi.html#rtti)

Null polymorphic `typeid` expressions lower through `__cxa_bad_typeid` and
throw `std::bad_typeid`. The exception supports matching through its standard
base classes, virtual `what()`, and `typeid` on the caught object. Runtime RTTI
records expose their mangled name and type-specific fields as immutable memory
when the program reads them. These records cover fundamental types, the
ABI-provided fundamental pointer types, and supported standard exception
classes. Identity-only operations use the same RTTI addresses without
reserving the backing bytes. [Itanium RTTI layout](https://itanium-cxx-abi.github.io/cxx-abi/abi.html#rtti)

Clang's `std::type_info::name`, equality, and ordering work through their
ordinary pointer and string operations. The 64-bit libstdc++
`_Hash_bytes` implementation also supports `type_info::hash_code` and hashes
bounded byte ranges with a caller-supplied seed. The existing virtual pointer
model applies to IR that orders or converts pointers numerically.
[libstdc++ type_info](https://gcc.gnu.org/onlinedocs/libstdc%2B%2B/latest-doxygen/a00038_source.html)
[libstdc++ byte hashing](https://github.com/gcc-mirror/gcc/blob/master/libstdc++-v3/libsupc++/hash_bytes.cc)

LLVM `!type` attachments associate global or function addresses at specific
byte offsets with type identifiers. The closed module resolves string and
integer identifiers and metadata nodes, including distinct nodes with identical
contents. `llvm.type.test` and `llvm.public.type.test` check membership against
these addresses. The public form uses whole-program visibility within the
module.

`llvm.type.checked.load` and `llvm.type.checked.load.relative` test the
base address and read the function slot on success. The second operand is
a signed byte offset. The relative form follows Clang's vtable convention and
resolves the signed i32 displacement from the base address point. A failed
check returns `(null, false)`. The function pointer
still goes through the existing finite-target, signature, and memory checks.
Manifests report `type_metadata: "closed-module"`. These modules lower directly
from their type attachments when optional optimization is requested.
[LLVM type metadata](https://releases.llvm.org/20.1.0/docs/TypeMetadata.html)
[LLVM checked-load expansion](https://github.com/llvm/llvm-project/blob/main/llvm/lib/Transforms/IPO/WholeProgramDevirt.cpp#L2057)

Regenerate the runtime-check and strict-vtable examples:

~~~sh
clang -O1 -fsanitize=signed-integer-overflow,shift,integer-divide-by-zero \
  -fsanitize-trap=all -emit-llvm -S languages/llvm/examples/checks.c \
  -o languages/llvm/examples/clang-checks.ll
# Use -emit-llvm -c with the same flags for clang-checks.bc.
rustc --edition=2021 --crate-type=lib -C opt-level=1 -C panic=abort \
  --emit=llvm-ir languages/llvm/examples/checks.rs -o languages/llvm/examples/rust-checks.ll
rustc --edition=2021 --crate-type=lib -C opt-level=1 -C panic=abort \
  --emit=llvm-bc languages/llvm/examples/checks.rs -o languages/llvm/examples/rust-checks.bc
clang++ -std=c++17 -O1 -fstrict-vtable-pointers -fno-exceptions -fno-rtti \
  -target x86_64-unknown-linux-gnu -emit-llvm -S languages/llvm/examples/objects.cpp \
  -o languages/llvm/examples/clang-objects.ll
# Use -emit-llvm -c with the same flags for clang-objects.bc.
/tmp/llvmfont-env/bin/python languages/llvm/build.py \
  languages/llvm/examples/clang-objects.bc --function virtual_dispatch \
  --max-memory-bytes 128 -o /tmp/virtual.ttf
/tmp/llvmfont-env/bin/python languages/llvm/run.py /tmp/virtual.ttf 1 7 10
# 17
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/clang_ubsan_sum.ttf 2147483647 1
# Trap: ubsantrap
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/rust_checked_call.ttf 1 7 10
# 40
~~~

Supported runtime-library declarations can have their addresses taken and
participate in the same finite dispatch as supplied definitions. The profile
covers all ten byte/string operations, the three `__mem*_chk` operations, the
three `__cxa_guard_*` operations, and `abort`. Every declaration must use its
standard default-space `ccc` signature, with 64-bit size parameters and no
variadic or aggregate-ABI parameters. Unknown external and LLVM intrinsic
addresses remain rejected before optional optimization. Library entries count
toward `max_indirect_targets`; their implementations lower inline, as for direct
calls, and do not consume another function-call frame.

Library callbacks retain opaque identities through globals, SSA selects/phis,
function parameters/returns, pointer memory, full copies and atomics. They can
share a table with matching supplied bodies. Runtime target guards enable only
the selected implementation, including its memory effects, declaration
attributes and return promises. Calls reuse the existing byte scans, copies,
fortification checks, guard protocol and shape-local termination. No host
library function executes during shaping. Manifests expose the library subset
in `library_function_addresses`, alongside `function_addresses` and the complete
per-site target lists in `indirect_calls`. Library symbols receive nominal font
identities; host address values and host-linker coalescing are not encoded.

Builtin controls are checked at each potential library call site. A library
candidate disabled by declaration/call `nobuiltin`, caller `"no-builtins"`, or
`"no-builtin-NAME"` is rejected before optional optimization. `!callees` can
exclude such a candidate from an indirect site. Taking an unused address does
not execute the implementation. Defined functions with library names keep
their actual bodies and the existing LLVM-optimization protection.

Inert function personality annotations are accepted in the closed call graph.
Rust can leave these after optimizing away exception paths with
`-C panic=abort`. Manifests list them in `inert_personality_functions`.

The Itanium C++ profile accepts direct and indirect `invoke` with
`__gxx_personality_v0`, `{ ptr, i32 }` landing pads, and `resume`. A closed
call can propagate an exception through ordinary `call` instructions.
Landing pads supply an unwind handle at the opaque 32-byte header immediately
before the exception value. `__cxa_begin_catch` and `__cxa_get_exception_ptr` return
the exception object, the selected base subobject, or the adjusted value of a
caught pointer. Rethrow and exception-object destruction use the complete
object.
Cleanup landing pads run during propagation when the enclosing calls supply
a matching handler. Typed catches use `llvm.eh.typeid.for` with RTTI for
fundamental types, enums, classes, and object, function, and member pointers. A throw
may select its type from supported RTTI addresses in the closed module,
including through a PHI node or a constant table. Class and class-pointer
handlers match an unambiguous public base through single, multiple, or
virtual inheritance. Object pointer handlers also allow qualification
conversions and conversion to appropriately qualified `void*`. Function and
member-function pointer handlers allow dropping `noexcept`. A member pointer
handler preserves the declaring class in RTTI and receives the address of the
stored representation. Pointer and member-pointer handlers can match a
`nullptr_t` exception. In that case a member pointer handler reads a static
null representation with a data-member offset of −1 or a zero member-function
pointer. Clang's exact pointer and member-pointer reference catches access the
stored value, so assigning through the reference affects a rethrow. Member
function dispatch through a pointer encoded as an integer uses the virtual
pointer model.
RTTI for pointers involving incomplete classes can be duplicated in linked IR.
The matcher compares emitted mangled names when the runtime permits name-based
comparison, while each landing-pad clause retains its own selector.
The search phase adjusts base pointers before unwinding runs cleanups.
Virtual-base adjustments read pointer-width offsets from classic Itanium
vtables and signed i32 offsets from relative Itanium vtables. Clang's
relative and pointer-encoded vtable offsets use `--pointer-model virtual`. Catch-all,
nested handlers, bare rethrow, and defined `void(ptr)` exception-object
destructors use the bounded exception runtime. Apple arm64 exception
destructors can return `this` as `ptr(ptr)`. An exception that escapes the
module reports `uncaught_exception`. Unwinding across a `nounwind` boundary
reports `undefined_behavior`.

Explicit construction and throwing are supported for `std::exception`,
`std::bad_exception`, `std::bad_cast`, `std::bad_typeid`, `std::bad_alloc`,
and `std::bad_array_new_length` in the 64-bit Itanium runtime. Their external
five-slot vtables use classic pointer entries or relative i32 entries.
The runtime provides their default and copy constructors, complete and base
destructors, virtual `what()`, and scalar deleting destructors. It uses the
Apple arm64 return-this convention for imported constructors and non-deleting
destructors. Compiler-selected destructor pointers work in `__cxa_throw`,
exception-pointer ownership, and registered finalization.
[Itanium C++ virtual table layout](https://itanium-cxx-abi.github.io/cxx-abi/abi.html#vtable)

The message-bearing `std::logic_error` and `std::runtime_error` families
support construction from a C string, copying, assignment, and the GNU move
entry points. This includes `domain_error`, `invalid_argument`, `length_error`,
`out_of_range`, `range_error`, `overflow_error`, and `underflow_error`.
Construction copies the bytes through the first NUL, including that byte in
`max_heap_alloc_bytes`. Copies share the immutable message until its last
owner is destroyed. Assignment changes the message and preserves the object's
dynamic type. Virtual `what()` and the libstdc++ `__throw_*` C-string helpers
use the same storage and ownership rules.
[libc++ standard exception message storage](https://github.com/llvm/llvm-project/blob/main/libcxx/src/support/runtime/stdexcept_default.ipp)

The same exception families accept `std::string` messages. The 64-bit
libstdc++ C++11 ABI copies the string's recorded byte length, including any
embedded NUL bytes, and appends a terminator. The classic libstdc++ ABI can
share an existing copy-on-write representation, detach on a subsequent write,
or copy the recorded bytes when the source already exposes mutable storage.
The runtime models the libstdc++ allocation helpers, capacity growth, and
`std::length_error` for requests beyond the library's size limit. Allocations
within the library's size limit remain subject to the compiler's heap budget.
Both libstdc++ string ABIs support registered destructors for static strings.
[libstdc++ C++11 string implementation](https://github.com/gcc-mirror/gcc/blob/master/libstdc%2B%2B-v3/include/bits/basic_string.tcc)
[libstdc++ copy-on-write string implementation](https://github.com/gcc-mirror/gcc/blob/master/libstdc%2B%2B-v3/include/bits/cow_string.h)

For libc++, the runtime reads `c_str()` from short or long strings using the
default or alternate 64-bit layout, including the Apple arm64 alternate
layout. The exception message contains the bytes through the first NUL.
[libc++ string layout](https://github.com/llvm/llvm-project/blob/main/libcxx/include/string)

`landingpad` filters take constant RTTI arrays and match exceptions outside
the list. Catch and filter clauses run in source order. A matching filter
produces a negative selector, including when its list is empty.
`__cxa_call_unexpected` uses the handler saved when the exception was thrown.
Closed `std::set_unexpected` callbacks can throw an allowed replacement. A
rejected replacement becomes `std::bad_exception` when the filter permits it,
including a `what()` message through either Itanium vtable layout. Otherwise the
runtime terminates. An optimized throw may select its destructor from the
closed callback set as well as selecting its RTTI.
[LLVM throw filters](https://releases.llvm.org/20.1.0/docs/ExceptionHandling.html#throw-filters)
[libstdc++ personality](https://github.com/gcc-mirror/gcc/blob/master/libstdc%2B%2B-v3/libsupc%2B%2B/eh_personality.cc)
[libc++abi personality](https://github.com/llvm/llvm-project/blob/llvmorg-20.1.8/libcxxabi/src/cxa_personality.cpp)

The 64-bit libstdc++ and libc++ `std::exception_ptr` call paths retain the
primary exception until its last owner and its last active unwind release it.
`std::current_exception` captures the primary from a primary or dependent
handler. Each `std::rethrow_exception` uses its own unwind handle, so nested
rethrows can keep separate adjusted catch pointers while sharing the stored
object. The runtime also supports `std::make_exception_ptr` initialization,
cleanup after construction fails, and `std::uncaught_exceptions` during
cleanup. The primary and dependent runtime headers are opaque. The matching
libc++abi C entry points can be used directly.
[libstdc++ exception-pointer implementation](https://github.com/gcc-mirror/gcc/blob/master/libstdc%2B%2B-v3/libsupc%2B%2B/eh_ptr.cc)
[libc++abi exception runtime](https://github.com/llvm/llvm-project/blob/llvmorg-20.1.8/libcxxabi/src/cxa_exception.cpp)

Foreign personalities and funclets remain
outside this profile. Manifests record `itanium-cxx` under
`exception_handling`, and optional LLVM optimization skips exception modules.
[Itanium exception ABI](https://itanium-cxx-abi.github.io/cxx-abi/abi-eh.html)
[Itanium RTTI and vtable layout](https://itanium-cxx-abi.github.io/cxx-abi/abi.html#rtti)
[LLVM exception instructions](https://releases.llvm.org/20.1.0/docs/LangRef.html#invoke-instruction)

Regenerate library callback examples:

~~~sh
clang -O1 -emit-llvm -S languages/llvm/examples/library-pointers.c \
  -o languages/llvm/examples/clang-library-pointers.ll
clang -O1 -emit-llvm -c languages/llvm/examples/library-pointers.c \
  -o languages/llvm/examples/clang-library-pointers.bc
rustc --edition=2021 --crate-type=lib -C opt-level=1 -C panic=abort \
  --emit=llvm-ir languages/llvm/examples/library-pointers.rs \
  -o languages/llvm/examples/rust-library-pointers.ll
rustc --edition=2021 --crate-type=lib -C opt-level=1 -C panic=abort \
  --emit=llvm-bc languages/llvm/examples/library-pointers.rs \
  -o languages/llvm/examples/rust-library-pointers.bc
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/clang_library_copy.ttf 3 0x0102030405060708 4
# 84281096: copied low four bytes, selected through a local callback table.
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/rust_library_length.ttf 1 66051
# 99: the same signature can select a supplied custom body instead of strlen.
~~~

`library-pointers.c/.rs` select `memcpy`/`memmove` through returned and copied
function pointers, compare through `memcmp`/`bcmp` with portable equality
normalization, and select standard/custom length and fill routines. Clang -O0
native comparisons use a 128-byte test bank for unoptimized stack frames; the
eight bundled -O1 fonts use the existing 64-byte bank. All prior demonstration
fonts and manifests remain unchanged.

### Scalable vectors with an exact entry scale

An entry function with a singleton `vscale_range`, such as
`vscale_range(2)`, determines the number of lanes in every scalable vector
used by that compilation. For example, `<vscale x 4 x i32>` has eight lanes
at scale two. The 16-lane limit applies to the scaled length. The entry ABI
uses the same lane order as fixed vectors and records the scale in
`scalable_vector_scale`. [LLVM vector types](https://releases.llvm.org/22.1.0/docs/LangRef.html#vector-type)

Core vector instructions, supported integer intrinsics, vector structure,
typed loads and stores, and masked and VP memory can use scalable values.
Supported ordinary, constrained, and vector-predicated floating-point
intrinsics accept scalable binary16, binary32, and binary64 where their LLVM
signatures accept vectors. Integer and floating-point VP operations use the
scaled lane count to check the explicit vector length. [LLVM vector predication](https://releases.llvm.org/22.1.0/docs/LangRef.html#vector-predication-intrinsics)

Storage supports individual vectors, arrays, and structures whose fields all
have the same scalable vector type.
A scalable allocation or GEP scales the ABI stride of the minimum vector,
including its padding. Scalable carriers in variadic calls still require
target-specific ABI support. [LLVM DataLayout size rules](https://github.com/llvm/llvm-project/blob/llvmorg-22.1.0/llvm/lib/IR/DataLayout.cpp#L860-L893)

### Vector structure

Vector structure intrinsics use the same 1–16-lane limit as other vector
operations. `reverse`, the splice forms, `insert`, `extract`, and the interleave
and deinterleave forms support i1–i128, default-space pointer, bfloat, binary16,
binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128` lanes. Floating data move as raw bits, including
signaling NaNs and signed zeros. Every source, subvector, and result must fit
the lane limit. These operations preserve poison and pointer provenance in
each selected lane.
There is no input/output enumeration or runtime host-library call.

`interleave2` through `interleave8` take equally sized vectors and group the
first lane of each input, followed by the second lane of each input, and so
on. The corresponding `deinterleave` intrinsics split the wide input into
an aggregate of vectors by taking every Nth lane from each starting position.
LLVM 22 recognizes all factors, and the compiler also accepts the wider
forms read as function declarations by LLVM 20. The compiler checks textual
signatures before LLVM canonicalizes the declarations.
[LLVM 22 vector interleave](https://releases.llvm.org/22.1.0/docs/LangRef.html#llvm-vector-interleave2-3-4-5-6-7-8-intrinsic)

Legacy `splice` requires a constant i32 immediate in `[-N,N)` and selects `N`
lanes from the concatenated inputs at the signed immediate modulo `N`. Thus
`-N` and zero both select the first input. `splice.left` starts at
the unsigned i32 immediate in `[0,N)`. `splice.right` starts at `N` minus its
unsigned i32 immediate in `[0,N]`, so zero selects the second input. LLVM 22
also upgrades legacy splices when reading existing IR and bitcode. Both
readers support directional splices in text IR and bitcode. With LLVM 20,
the compiler preserves the directional declarations before the reader can
reinterpret them as legacy splices. It checks legacy text before the LLVM 22
upgrade so invalid immediate operands produce diagnostics.
[LLVM 22 directional splices](https://releases.llvm.org/22.1.0/docs/LangRef.html#llvm-vector-splice-left-intrinsic)

Subvector insert/extract require constant i64 indices that are multiples of
the subvector's minimum length. A scalable subvector's index is multiplied
by the entry scale. Fixed subvectors inserted into or extracted from a
scalable vector use the original index. An access outside the actual
scalable vector produces poison. For fixed enclosing vectors, validation
checks that the complete subvector fits before optional LLVM optimization.
These rules follow the
[LLVM 20 vector-intrinsic contracts](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-vector-insert-intrinsic).

`stepvector` produces lane indices starting at zero, with integer elements
at least 8 bits wide. Under the 16-lane limit, every generated index fits.
`get.active.lane.mask` accepts equal-width i1–i128 base/bound arguments and
returns i1 lanes. Its widened unsigned comparisons implement `base + lane < n`
without machine-integer wraparound. A zero bound or poisoned scalar argument
poisons every mask lane, following
[LLVM 20 mask semantics](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-get-active-lane-mask-intrinsics).
The mask can drive existing select and masked-memory operations. The example
`active_tail_sum` branches around a zero count before constructing its mask.
Manifests identify retained operations in `vector_structure_intrinsics`.

Regenerate the vector-structure examples:

~~~sh
clang -target aarch64-unknown-linux-gnu -O0 -Xclang -disable-O0-optnone -emit-llvm -S \
  languages/llvm/examples/vector-structure.c \
  -o languages/llvm/examples/clang-vector-structure.ll
clang -target aarch64-unknown-linux-gnu -O0 -Xclang -disable-O0-optnone -emit-llvm -c \
  languages/llvm/examples/vector-structure.c \
  -o languages/llvm/examples/clang-vector-structure.bc
rustc --edition=2021 --crate-type=lib -C opt-level=1 -C panic=abort \
  --emit=llvm-ir languages/llvm/examples/vector-structure.rs \
  -o languages/llvm/examples/rust-vector-structure.ll
rustc --edition=2021 --crate-type=lib -C opt-level=1 -C panic=abort \
  --emit=llvm-bc languages/llvm/examples/vector-structure.rs \
  -o languages/llvm/examples/rust-vector-structure.bc
/tmp/llvmfont-env/bin/python - <<'PY'
from pathlib import Path
from llvmlite import binding as llvm
path = Path('languages/llvm/examples/vector-structure.ll')
with llvm.parse_assembly(path.read_text()) as module:
    module.verify()
    path.with_suffix('.bc').write_bytes(module.as_bitcode())
PY
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/vector_active_tail.ttf 2 3 5 7 3
# 13: the first three values plus their lane indices.
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/clang_shape_mix.ttf 1 2 3 4
# 64: reverse/splice/subvector/interleave arithmetic on runtime inputs.
~~~

The Clang source explicitly names LLVM intrinsics with `__asm__` declarations;
its -O0 IR retains all five calls, while -O1 can canonicalize them to shuffles.
The unoptimized bundled Clang font uses 128 memory bytes. The Rust source uses
portable array/iterator operations and wrapping arithmetic; its native library
independently checks both the Rust-generated IR and the hand-written mask and
window programs. These new Rust and hand-written fonts use 64-byte banks.

Fixed and scalable vectors have 1–16 actual lanes. The supported element
types depend on the operation.

| VP family | Supported operations after `llvm.vp.` |
| --- | --- |
| Arithmetic/bitwise | `add`, `sub`, `mul`, `udiv`, `sdiv`, `urem`, `srem`, `and`, `or`, `xor`, `shl`, `lshr`, `ashr` |
| Integer intrinsics | `abs`, `smin`, `smax`, `umin`, `umax`, `bswap`, `bitreverse`, `ctpop`, `ctlz`, `cttz`, `fshl`, `fshr` |
| Saturation | `sadd.sat`, `uadd.sat`, `ssub.sat`, `usub.sat` |
| Conversion/comparison | `trunc`, `zext`, `sext`; opt-in `ptrtoint`, `inttoptr`; integer/pointer `icmp` with a literal metadata predicate string |
| Floating-point arithmetic and signs | Bfloat, binary16, binary32, binary64, `x86_fp80`, and binary128 `fadd`, `fsub`, `fmul`, `fdiv`, `fma`, `fmuladd`, `sqrt`, `fneg`, `fabs`, and `copysign` |
| Floating-point remainder | Binary16/binary32 `frem`. Binary64, `x86_fp80`, and binary128 `frem` accept a literal divisor or two operands directly widened from binary32. |
| Floating-point min/max | Bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128` `minimum`, `maximum`, `minnum`, and `maxnum` |
| Floating-point predicates | Bfloat, binary16, binary32, binary64, binary128, `x86_fp80`, and `ppc_fp128` `fcmp` with a literal metadata predicate string and `is.fpclass` with a constant i32 class mask in [0,1023] |
| Floating-point casts | `fpext` and `fptrunc` among bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128` where the cast changes storage width. `sitofp`, `uitofp`, `fptosi`, and `fptoui` between those formats and integers. |
| Floating-point integral rounding | Bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128` `ceil`, `floor`, `rint`, `nearbyint`, `round`, `roundeven`, and `roundtozero`, plus `lrint` and `llrint` to supported signed integer widths |
| Integer reductions | `reduce.add/mul/and/or/xor/smin/smax/umin/umax`, including the scalar starting value |
| Floating-point reductions | Bfloat, binary16, binary32, binary64, `x86_fp80`, and binary128 `reduce.fadd/fmul/fmin/fmax/fminimum/fmaximum`, including the scalar starting value. `ppc_fp128` supports the four extrema reductions. |
| Selection | `select` and `merge` for integer, default-space pointer, bfloat, binary16, binary32, binary64, and binary128 vectors |
| Memory | `load`, `load.ff`, `store`, `gather`, and `scatter`, including typed pointer, bfloat, binary16, binary32, binary64, and binary128 payloads |

The experimental families are `llvm.experimental.vp.strided.load/store`,
`llvm.experimental.vp.splat`, `llvm.experimental.vp.reverse`, and
`llvm.experimental.vp.splice`. Splat repeats a scalar across enabled lanes.
Reverse reverses the prefix of length EVL and applies the mask in output-lane
order. Splice takes separate first-input and output lengths, using a constant
signed offset to copy a window from the first input's prefix and then the
second input. A negative offset counts backward from the first prefix's end.
Both lengths must be in `[0,N]`, and the offset must be in
`[-first_length,first_length)` for an executed splice. Masked-off output
lanes inside the output length are poison. Splat and reverse tails are
poison. The backend refines the undefined splice tail to zero or null.
The `half-vector-structure.ll` demo combines the fixed-vector permutations
with VP splat, reverse, and splice. It freezes disabled lanes to zero so the
mask and explicit lengths can be inspected in the returned vectors.
[LLVM 20 experimental VP lane operations](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-experimental-vp-splice-intrinsic) define these lane mappings.

Ordinary VP arithmetic, casts, comparisons and class tests produce poison on disabled
lanes. Only lanes selected by both the mask and explicit vector length execute;
disabled zero divisors and signed division overflows do not trigger faults.
Reductions ignore disabled operands and retain the scalar start when no lane is enabled.
`vp.select` tails are undefined; this backend refines them to zero/null.
`vp.merge` takes its fallback outside the pivot. Selected lanes retain poison
and pointer provenance. These behaviors follow the
[LLVM 20 VP contracts](https://releases.llvm.org/20.1.0/docs/LangRef.html#vector-predication-intrinsics).

Explicit lengths are unsigned i32 values in `[0,N]`; larger lengths report
`undefined_behavior`. The supported merge-pivot profile is also `[0,N]`, with
larger pivots reporting `unsupported_vp_pivot`. A poisoned length, or poison
in a mask lane below the explicit length, reports the support diagnostic
`unsupported_poison_vp_control`. Tail mask poison is ignored. Selection
conditions instead have ordinary per-lane select poison semantics.
`ctlz`/`cttz` require constant i1 zero-poison flags; `bswap` elements must be
positive multiples of 16 bits. Integer conversions must strictly shrink or
grow their elements. Validation precedes optimization.
Manifests list retained operations in `vp_intrinsics`.

`llvm.vp.fadd`, `vp.fsub`, `vp.fmul`, and `vp.fdiv` use the ordinary
floating-point arithmetic circuits on enabled lanes, including round-to-nearest
ties-to-even and the calling function's static input and output denormal modes.
`vp.fneg` flips the sign bit, and `vp.fabs` clears it. Both preserve the
remaining payload bits, including those of NaNs and subnormals. Circuit and font
capacity limits apply to the complete vector operation. The `vp-floating-add.ll`
demo adds two binary32 vectors and selects zero for lanes disabled by the mask
or explicit length before returning the integer bit patterns.
The `vp-half-arithmetic.ll` demo selects addition, subtraction, multiplication,
division, or remainder for two binary16 lanes and freezes disabled lanes to zero.

`vp.fma` computes the product and sum with a single rounding step, and
`vp.fmuladd` takes the fused result permitted by LLVM's contraction rules.
Both apply static input and output denormal modes. The `vp-half-fused.ll` demo
shows how fusion preserves a subnormal residual that separate multiplication
and addition would round to zero. `vp.copysign` copies the
sign bit from the second operand and preserves the remaining bits of the first.
The `vp-half-sign.ll` demo uses all three sign operations with binary16
vectors. It freezes disabled result lanes to zero and preserves signaling
NaN payloads in enabled lanes.
Floating `vp.select` and `vp.merge` preserve the selected bit pattern, including
signaling NaNs and signed zeros. The `vp-floating-fused-selection.ll` demo shows
all five operations and the difference between a zeroed `vp.select` tail and
a `vp.merge` tail drawn from the fallback vector.

`vp.frem` applies the exact binary16 or binary32 remainder circuit to each
enabled lane, including static denormal modes and the dividend sign on a zero
remainder. The circuit and font limits determine how many dynamic lanes fit.
One fully dynamic binary32 lane fits the default limits. Two binary32 lanes
with independent dynamic dividends and divisors exceed the OpenType glyph
limit even with the construction budget raised. Binary64 lanes use the same
literal-divisor or direct-widening profile as ordinary `frem`. The
`vp-floating-remainder.ll` demo fits two lanes using constant divisors.

`vp.minimum` and `vp.maximum` propagate NaNs. `vp.minnum` and `vp.maxnum`
return the numeric operand when exactly one operand is NaN. Minimum operations
choose negative zero and maximum operations choose positive zero when the two
operands are opposite signed zeros. All four apply static input and output
denormal modes. The `vp-half-minmax.ll` demo contrasts the results for opposite
signed zeros and a numeric operand paired with a signaling NaN.

`vp.sqrt` rounds to nearest with ties to even, preserves signed
zero and applies the input denormal mode. Binary16 VP arithmetic, fused
multiply-add and square root use the generic denormal mode.
The `vp-floating-extrema-sqrt.ll` demo selects among the four extrema operations
and square root, then returns zero for disabled lanes.
The `vp-half-square-root.ll` demo can return the raw result to expose poison
from disabled lanes or freeze those lanes to zero.

`vp.reduce.fadd` and `vp.reduce.fmul` accumulate enabled lanes in vector
order. Each step rounds to nearest with ties to even and applies the
denormal modes. `vp.reduce.fmin` and `vp.reduce.fmax` prefer numbers over NaNs.
`vp.reduce.fminimum` and `vp.reduce.fmaximum` propagate NaNs and order negative
zero below positive zero. All four extrema reductions apply input denormal
handling before comparing and output denormal handling once at the end. If no
lane contributes, all six return the original scalar start bit pattern.
The `vp-floating-reductions.ll` and `vp-half-reductions.ll` demos return all six
results using the same starting value, mask, and explicit length. The binary16
demo shows how lane order affects rounding and how an empty reduction preserves
a signaling NaN or subnormal start bit for bit.

`llvm.vp.fcmp` supports the fourteen predicates accepted by LLVM 20.1 and uses
the calling function's input denormal mode. Binary16 uses the generic mode,
and binary32 can use its format-specific override.
`llvm.vp.is.fpclass` tests the stored IEEE payload, including the sign of zeros
and whether a NaN is signaling. The `vp-floating-predicates.ll` demo accepts
integer bit patterns and selects zero in disabled lanes before returning both
predicate vectors. The `vp-half-predicates-selection.ll` demo adds the two
selection operations and shows how their tails differ. Native tests compare
predicate results with ordinary LLVM comparisons and classification under the
same mask and length.

`vp.fpext` and `vp.fptrunc` use the source type's input denormal mode
and the destination type's output mode. Binary64 to binary16 narrowing
rounds directly to binary16. Integer-to-float casts round to nearest with ties
to even. Float-to-integer casts truncate toward zero and produce lane-local
poison for NaNs, infinities and values that cannot fit after truncation.
The `vp-floating-conversions.ll` and `vp-half-conversions.ll` demos exercise
all six casts and return zero for disabled lanes. The binary16 demo includes
narrowing from both wider formats near a binary16 midpoint.

Floating-point VP rounding operates on enabled lanes and leaves masked and
tail lanes poison. The floating-result forms use the function's input
denormal mode and preserve the sign of a zero result. `rint`, `nearbyint`,
and `roundeven` round ties to even. `round` rounds ties away from zero.
`roundtozero` truncates, and `lrint` and `llrint` round ties to even before
converting to signed integers. The compiler chooses zero for invalid integer
conversions. [LLVM vector predication](https://releases.llvm.org/22.1.0/docs/LangRef.html#llvm-vp-ceil-intrinsics)

`llvm.vp.ptrtoint.vNiW.vNp0` and `llvm.vp.inttoptr.vNp0.vNiW` support integer
widths i1–i128 with `--pointer-model virtual`. They use the same 64-bit truncation,
zero extension and allocation authority as ordinary pointer casts. Source,
result and mask lane counts must match. Disabled results remain poison until
selected away or frozen. Origins stay with their contributing lanes through
integer operations, byte views and memory; casts cannot acquire another
allocation by stepping into its virtual address bank. The operations follow the
[LLVM 20 pointer-to-integer](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-vp-ptrtoint-intrinsics)
and [integer-to-pointer](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-vp-inttoptr-intrinsics)
VP rules within the virtual-pointer profile.

`llvm.vp.icmp.vNp0` supports `eq`/`ne` in opaque mode and all ten predicates in
virtual mode. Pointer comparison follows the selected pointer model; ordered
native comparisons are validated within one live allocation. Disabled pointer
comparisons do not inspect poison data or stack-save tokens. Enabled token
comparisons keep the `stack_token_as_pointer` diagnostic. The pointer overload
is validated against the
[LLVM 20 intrinsic definition](https://github.com/llvm/llvm-project/blob/llvmorg-20.1.8/llvm/include/llvm/IR/Intrinsics.td#L2094)
and native LLVM lowering. Pointer entry parameters/results, other address spaces
and scalable pointer vectors remain outside the profile.

`vp-pointer-casts.ll` adds four virtual-mode fonts: pointer round trips through
VP gathers/reduction, runtime offsets with allocation checks, ordered comparisons,
and masked poisoned pointers. `vp-pointer-equality.ll` adds two opaque-mode
fonts: identity comparisons and conditional callback dispatch. Results that may
contain inactive poison are sanitized before scalar observation. All six
font/manifest pairs reproduce from paired LLVM 20.1.8 bitcodes; native HarfBuzz
measurements are in [vp-pointers.json](benchmarks/vp-pointers.json).

~~~sh
python languages/llvm/build.py languages/llvm/examples/vp-pointer-casts.bc \
  --function pointer_roundtrip --pointer-model virtual -o /tmp/vp-pointers.ttf
python languages/llvm/run.py /tmp/vp-pointers.ttf 10 20 3 2
# 30: both lanes are enabled
python languages/llvm/run.py /tmp/vp-pointers.ttf 10 20 2 1
# 0: lane zero is masked and lane one is beyond the explicit length
~~~

`vp.ll` composes masked widening, multiplication, division and reductions on
runtime byte lanes, and merges packed words. Counts are bounded by `n % 5`.
`vp.c` and `vp.rs` independently implement the same defined inputs using scalar
loops. Their Clang/Rust IR is compiled separately into fonts; it does not need
to contain VP intrinsics. Rust uses checked division and returns zero for an
enabled zero divisor, while the VP/C programs have undefined behavior there;
native comparisons exclude that case. Zero divisors on disabled lanes are
included. All nine new demonstration fonts use 64-byte banks.

~~~sh
clang -O2 -emit-llvm -S languages/llvm/examples/vp.c \
  -o languages/llvm/examples/clang-vp.ll
clang -O2 -emit-llvm -c languages/llvm/examples/vp.c \
  -o languages/llvm/examples/clang-vp.bc
rustc --edition=2021 --crate-type=lib -C opt-level=2 -C panic=abort \
  --emit=llvm-ir languages/llvm/examples/vp.rs \
  -o languages/llvm/examples/rust-vp.ll
rustc --edition=2021 --crate-type=lib -C opt-level=2 -C panic=abort \
  --emit=llvm-bc languages/llvm/examples/vp.rs \
  -o languages/llvm/examples/rust-vp.bc
/tmp/llvmfont-env/bin/python - <<'PY'
from pathlib import Path
from llvmlite import binding as llvm
path = Path('languages/llvm/examples/vp.ll')
with llvm.parse_assembly(path.read_text()) as module:
    module.verify()
    path.with_suffix('.bc').write_bytes(module.as_bitcode())
PY
/tmp/llvmfont-env/bin/python languages/llvm/build.py \
  languages/llvm/examples/vp.bc --function vp_dot -o /tmp/vp-dot.ttf
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  /tmp/vp-dot.ttf 0x04030201 0x08070605 5 4 7
# 33: start 7 plus byte products 1*5 and 3*7.
~~~

VP memory operations use the existing bounded glyph-memory backend. `load`
and `store` support fixed and scalable i8/i16/i32/i64/i128, default-space
pointer, bfloat, binary16, binary32, binary64, `x86_fp80`, binary128, and `ppc_fp128` vectors.
Contiguous `x86_fp80` lanes occupy ten bytes. `gather` and `scatter` also support odd/sub-byte
integer widths through i128, with independent scalar accesses and ABI-sized GEP
strides. Every vector has
1–16 lanes. Both the mask bit and `lane < evl` must be true for an access.
Disabled loads/gathers return poison; disabled stores/scatters have no effect.
Disabled null, poison, out-of-bounds and misaligned addresses are not accessed.
These operations follow the [LLVM 20 VP memory contracts](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-vp-load-intrinsic).

Call-site `align` promises control access alignment. Without an explicit
alignment, contiguous operations use vector ABI alignment and indexed operations
use scalar ABI alignment, matching the
[LLVM 20 SelectionDAG lowering](https://github.com/llvm/llvm-project/blob/llvmorg-20.1.8/llvm/lib/CodeGen/SelectionDAG/SelectionDAGBuilder.cpp).
Use `align 1` for byte-aligned accesses. Contiguous alignment applies to the
base when any lane executes; indexed alignment applies to each enabled pointer.
Argument promises such as `noundef` apply independently of the mask, including
empty operations. Contracts are taken from verified call sites and retained
declaration attributes; LLVM's intrinsic upgrader can canonicalize declarations.
Unsupported ABI attributes reject before optional optimization.

Typed pointer payloads retain opaque provenance across VP load/store and
indexed gather/scatter, including function-pointer tables followed by indirect
calls. Floating accesses preserve the stored payload bits for bfloat,
binary16, binary32, and binary64. Aliasing
scatter lanes execute in ascending lane order; the last enabled
lane wins. Existing bounds, lifetime, readonly and poison checks remain in force
for enabled accesses. Length/control-poison diagnostics match the arithmetic
VP profile. Contiguous layout support requires whole-byte elements of the
listed widths in the default address space.

`llvm.vp.load.ff` returns a vector and an i32 length. It reads the longest
prefix permitted by the enabled lanes and the first lane's allocation.
An enabled lane zero uses the ordinary invalid-memory diagnostic. A later
unreadable enabled lane ends the read and supplies its index as the length.
Masked lanes and lanes at or beyond that length are poison. A nonzero EVL
returns a length of at least one, including when lane zero is masked off.
The base alignment defaults to the vector ABI alignment. The compiler
validates the two-field signature on readers before LLVM 22.
[LLVM fault-only-first loads](https://releases.llvm.org/22.1.0/docs/LangRef.html#llvm-vp-load-ff-intrinsic)

`llvm.loop.dependence.war.mask` and `llvm.loop.dependence.raw.mask` compare
byte distances. The LLVM 22 pointer forms use the virtual pointer address
width. The LLVM 23 integer-address overloads use the operand's width and
work with either pointer model. For a WAR mask, a destination at or before
the source enables every lane. A RAW mask enables every lane when the
addresses are equal. Other cases enable lanes whose byte offsets are smaller
than the absolute address distance. Overlapping spans that wrap the address
width make every result lane poison. [LLVM 22 dependence masks](https://releases.llvm.org/22.1.0/docs/LangRef.html#llvm-loop-dependence-war-mask-intrinsics), [LLVM 23 dependence masks](https://releases.llvm.org/23.1.0/docs/LangRef.html#llvm-loop-dependence-war-mask-intrinsics)

The `vp-floating-memory-structure.ll` demo reverses a masked binary32 load,
reverses its activity mask, and stores the enabled values to a zeroed vector.

`vp-memory.ll` demonstrates a tail sum from a masked load, overlapping byte
scatter, and a copied callback table loaded/stored/gathered through VP memory.
`vp-memory.c/.rs` supply independent scalar implementations and frontend IR.
All nine new fonts use 64-byte banks. Reproduce them with:

~~~sh
clang -O2 -emit-llvm -S languages/llvm/examples/vp-memory.c \
  -o languages/llvm/examples/clang-vp-memory.ll
clang -O2 -emit-llvm -c languages/llvm/examples/vp-memory.c \
  -o languages/llvm/examples/clang-vp-memory.bc
rustc --edition=2021 --crate-type=lib -C opt-level=2 -C panic=abort \
  --emit=llvm-ir languages/llvm/examples/vp-memory.rs \
  -o languages/llvm/examples/rust-vp-memory.ll
rustc --edition=2021 --crate-type=lib -C opt-level=2 -C panic=abort \
  --emit=llvm-bc languages/llvm/examples/vp-memory.rs \
  -o languages/llvm/examples/rust-vp-memory.bc
/tmp/llvmfont-env/bin/python - <<'PYCODE'
from pathlib import Path
from llvmlite import binding as llvm
path = Path('languages/llvm/examples/vp-memory.ll')
with llvm.parse_assembly(path.read_text()) as module:
    module.verify()
    path.with_suffix('.bc').write_bytes(module.as_bitcode())
PYCODE
/tmp/llvmfont-env/bin/python languages/llvm/build_examples.py --iterations 20
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/vp_mem_scatter.ttf 0x04030201 0x01010101 15 4
# 1024: four enabled bytes target slot one; the last byte (4) wins.
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/vp_mem_call.ttf 10 0x00010203 15 4 1
# 13: gather callback xor7 through a copied pointer table, then call it with 10.
~~~

Font rebuilding uses checked-in IR and needs neither frontend installed.
Strided VP memory follows the
[LLVM 20 strided load/store contracts](https://releases.llvm.org/20.1.0/docs/LangRef.html#llvm-experimental-vp-strided-load-intrinsic).
Both operations share the mask/length checks, typed pointer payloads and
bounded memory backend used by VP gather/scatter. Lane `i` accesses the byte
address `base + i * stride`. Strides are signed integers of i1–i128, sign
extended or truncated to the data layout's pointer index width. Arithmetic
wraps at that width, as ordinary non-inbounds byte GEP arithmetic does.
Negative strides traverse backward; zero strides broadcast loads or make the
last enabled stored lane win. Partially overlapping stores also run in lane
order. Each access uses one i1–i128, default-space pointer, or
binary16/binary32/binary64 element. Odd integer widths use their scalar storage size.

Only lanes enabled by both controls access memory. Disabled load results are
poison and must be selected away or frozen before being returned. A base
`align` promise applies to the base pointer; later addresses may be less aligned
because of the stride. Without a promise, the base uses scalar ABI alignment.
Bounds, lifetimes, readonly storage and pointer representation checks apply to
enabled accesses. A poison stride with an enabled lane produces
`trap.unsupported_poison_vp_stride`; an empty operation ignores it unless an
explicit `noundef` contract applies. Scalable lanes, other address spaces and
unsupported ABI attributes remain rejected. Wide dynamic byte-addressed stores
can exceed the explicit circuit budget; naturally aligned address calculations
often reduce the generated circuit substantially.
The `vp-half-memory.ll` demo combines binary16 contiguous, indexed, and
backward strided memory operations under one mask and explicit length.

`vp-strided.ll` contains runtime reverse/interleaved byte traversal, zero-stride
overlapping stores, and reverse traversal of a function-pointer table followed
by an indirect call. `vp-strided.c/.rs` implement independent scalar versions.
The nine new fonts use 64-byte memory budgets. Generate their frontend IR with:

~~~sh
clang -O2 -emit-llvm -S languages/llvm/examples/vp-strided.c \
  -o languages/llvm/examples/clang-vp-strided.ll
clang -O2 -emit-llvm -c languages/llvm/examples/vp-strided.c \
  -o languages/llvm/examples/clang-vp-strided.bc
rustc --edition=2021 --crate-type=lib -C opt-level=2 -C panic=abort \
  --emit=llvm-ir languages/llvm/examples/vp-strided.rs \
  -o languages/llvm/examples/rust-vp-strided.ll
rustc --edition=2021 --crate-type=lib -C opt-level=2 -C panic=abort \
  --emit=llvm-bc languages/llvm/examples/vp-strided.rs \
  -o languages/llvm/examples/rust-vp-strided.bc
~~~

The hand-written `.bc` is assembled from its `.ll` with llvmlite, as in the VP
memory build above. Native tests use ordinary, branch-guarded scalar loads and
stores because LLVM 20's ARM backend cannot select the strided intrinsics
directly. Independent native C and Rust libraries check all three program
versions across masks, lengths and runtime modes, for text and bitcode inputs,
with optional LLVM optimization enabled and disabled.

~~~sh
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/vp_strided_sum.ttf 0x0807060504030201 1 5 3
# 12: backward lanes zero and two read bytes eight and four.
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/vp_strided_store.ttf 0x04030201 2 15 4
# 1024: all four lanes write byte one; the final byte is four.
/tmp/llvmfont-env/bin/python languages/llvm/run.py \
  languages/llvm/fonts/vp_strided_call.ttf 10 1 1
# 13: reverse-table slot one selects xor7.
~~~

The example builder validates outputs, rebuilds 435 fonts and manifests, writes
`benchmarks/latest.json` and captures a full HarfBuzz before/after tape in
`benchmarks/max-trace.json`. Font bytes/manifests are deterministic with pinned
dependencies; timings are kept separately.
Independent-process tests also vary `PYTHONHASHSEED` to verify that overflow
flag handling cannot change font bytes or manifests through set iteration order.

## Validation

The font packing checks additionally require the FontTools WOFF dependencies
(including Brotli). Install `fontbuild/requirements.txt` into the same
environment used for LLVM validation before running `fontbuild/tests`.

~~~sh
/tmp/llvmfont-env/bin/python -m pip install -r fontbuild/requirements.txt
/tmp/llvmfont-env/bin/python -m pytest languages/llvm/tests -q
/tmp/llvmfont-env/bin/python -m pytest \
  languages/shared/tests languages/verilog/tests languages/wasm/tests -q
/tmp/llvmfont-env/bin/python -m pytest fontbuild/tests -q
node --test languages/wasm/tests/test_playground.mjs \
  languages/verilog/tests/test_playground.mjs
node --test languages/llvm/tests/test_harfbuzzjs.mjs languages/llvm/tests/test_pixel_art_filter.mjs \
  languages/llvm/tests/test_tiny_expression.mjs languages/llvm/tests/test_binary_telemetry.mjs \
  languages/llvm/tests/test_tinygo_sparkline.mjs
~~~

The suite exhaustively checks all 65,536 input pairs for each 8-bit arithmetic,
bitwise, shift and division operation and all comparison predicates using the
test-only circuit evaluator. HarfBuzz tests cover random 1/8/16/32/64-bit
arithmetic. All integer operations at 32/64 bits are checked against LLVM MCJIT.
Clang native functions provide references for maximum, mixing, loops and dynamic
array memory. Tests cover Clang/Rust IR and bitcode, recursion, phi snapshots,
aggregate values, caller memory, poison/freeze/select, attributes, rejection
and bounds. Disabled GSUB cannot yield a decoded result. An optional test
regenerates Rust IR when `rustc` is installed. The intrinsic tests also compile
the optimized Rust examples as a native shared library using the standard
library (`--cfg native_reference`) and compare `.ll`/`.bc` font results against
it. Set `RUSTC` to an explicit compiler path if necessary. All six overflow
intrinsics receive exhaustive 8-bit tests and native LLVM differential checks
at 1/16/32/64 bits. Dynamic bulk-memory lengths are checked against native LLVM,
alongside lifetime restarts, overlap, zero-length copies, argument contracts,
poison propagation and rejected global storage forms.
All six saturating add/sub/shift intrinsics receive exhaustive 8-bit checks and
native LLVM comparisons at 1/8/16/32/64 bits. Optimized C/Rust state programs
are tested through both `.ll` and `.bc` against native shared libraries. Further
checks cover fresh global initialization, cross-call effects, cyclic pointer
initializers, aggregate pointer copies, zeroing, unaligned memmove, dangling
pointer access and explicit representation limits.
Callback tests compare optimized Clang/Rust `.ll` and `.bc` against native shared
libraries, including copied tables and guarded global side effects. Constructor
priority ordering is compared with a native Clang-linked library and its loader;
MCJIT's constructor helper runs raw array order and is not used as a priority
oracle. Tests also cover function-pointer parameters/returns, `select`/`phi`,
void/aggregate callbacks, `fastcc`, null/poison/incompatible callees, fixed-point
target discovery, indirect recursion, section-based startup, constructor-installed
callbacks and startup fault/resource diagnostics.
Alias tests compare native LLVM with shared data/code identity, alias chains,
interior data offsets and cyclic relocations. Rust `-O1` and `-O2` builds are
tested as both `.ll` and `.bc` against native shared libraries, including alias
entry selection and `!callees`. Rejection tests cover unsupported alias forms,
metadata violations and alias depth bounds.
Aggregate ABI tests compare Clang/Rust struct results and callback results against
native shared libraries through `.ll` and `.bc`. The Clang x86-64 variant adds
`byval` entry and internal-call tests, compared with the same C values under the
native host ABI. Native LLVM checks hidden-copy identity/lifetime; other checks
cover pointer fields, padding, poison, guarded invalid buffers, ABI mismatches,
memory bounds and deterministic named types across repeated builds and failures.
Validation regressions cover 64-bit array lengths and aggregate limits before
expansion, quoted types and keyword-like string data, long zero-GEP lifetime
chains, and safe collection of failed parsing/verification tracebacks.
Symbol/layout regressions compare numbered globals, direct/indirect calls and
relocations with native LLVM through `.ll`/`.bc`, plus aliased constructors with a
native linked loader. Custom-layout tests cover scalar/pointer store spans,
aggregate alignment/stride, padding poison and global allocation padding. For
native comparison of custom layouts, LLVM first eliminates all memory accesses
under the original layout; host JIT code generation runs only after those
layout-dependent instructions and calls are gone.
Startup parsing regressions compare quoted global names and ELF/Mach-O initializer
tables against a native linked loader. Resource tests check source byte limits
at the exact boundary and reject oversized scalar/`byval` input interfaces early.
Bit/hint tests compare supported-width permutations, integer expectations and
all ten same-sign predicates against native LLVM and actual HarfBuzz shaping.
They exhaust all i8 bit-reversal inputs, all i16 byte-swap inputs and all i8
same-sign unsigned-less-than operand pairs. Clang at `-O1`, Clang with LLVM passes
disabled, and Rust at `-O1` compile the new examples to `.ll` and `.bc`; each font
is compared with native shared-library results. Assumption tests cover nested
calls, inactive branches and false/poison inputs.
Probability boundary/rejection tests restrict that intrinsic's floating operand
to constant hints. Browser tests cover both sides of runtime bit selection and
the invalid-input diagnostics of the assumption examples.
Load/call contract tests compare integer range unions, pointer alignment and
dereferenceability against native LLVM, and exhaust all i8 values for union
membership. They distinguish unused poison, frozen poison and immediate
`noundef` violations. Pointer assumption tests cover alignment offsets, inactive
branches, nulls, poison and explicit rejection of unsupported bundles.
Clang and Rust boolean/reference examples are tested as `.ll` and `.bc` against
native shared libraries. Cross-function regressions ensure LLVM's differing
instruction/module metadata numbers resolve correctly for ranges and `!callees`,
including quoted identifiers and optional LLVM optimization.
Native comparisons use defined inputs; poison and undefined-behavior cases
check the documented font diagnostics or allowed deterministic refinements.
Dynamic-stack tests compare integer and aggregate arrays, pointer-valued copies,
zero/maximum counts, nested restoration, selected tokens and bounded allocation
loops against native LLVM. Diagnostic tests cover logical extent violations,
overflow-sized counts, poison, invalid/foreign/popped tokens, lifetime behavior,
and limits before code generation. Clang C99 VLAs are tested as `.ll` and `.bc`
at `-O0` and `-O1` against native shared libraries. Browser checks include
multiple runtime array sizes and allocation-cap diagnostics from one font.
Object-size tests compare static/dynamic modes, null/unknown handling, negative
and out-of-object offsets, finite select/phi bounds, precision limits and dead
stack-object queries against native LLVM. Checked-memory tests compare native
C-library copies, overlapping moves, fills, zero-length calls and return
pointers. Diagnostics cover declared bounds, actual memory, poison, overlap,
signature mismatches and `nobuiltin` restrictions. Clang text/bitcode at `-O0`
and `-O1` is tested against native shared libraries; browser tests include
runtime size queries and checked-call overflow diagnostics.
The 435 bundled fonts also execute in the independent browser HarfBuzz build
through the unchanged shared JavaScript register runtime.

[Benchmark results](benchmarks/latest.json) record build/shaping time, bytes,
glyphs, gates and lookups. The initial 32-bit maximum uses 98 gates, 426 glyphs,
99 lookups and 18,024 font bytes. Its 64 input bits represent 2^64 possible
argument pairs without enumeration. Timing varies with CPU, concurrent work
and HarfBuzz version.

The four 2026-11-04 storage reviews reduce the maximum font to 17,972 bytes and
the 169 bundled fonts from 16,305,960 to 16,191,316 bytes. Complete logical
layout tables, glyph data, manifests' computational metadata and native results
agree before and after packing. The benchmark timing measurements above remain
historical; current individual sizes are in the paired manifests and repository
font-size audit.

## Further coverage investigations

Fully dynamic binary16 fonts with one 16-lane operation each build under
the default limits. These measurements use the typed floating entry ABI.

| Operation | Gates | Glyphs |
| --- | ---: | ---: |
| `fdiv` | 12,994 | 40,010 |
| `frem` | 18,802 | 57,434 |
| `llvm.sqrt` | 6,466 | 19,914 |
| `llvm.fma` | 20,834 | 64,042 |

The fully dynamic scalar binary32 remainder example uses 14,273 live gates
and 42,951 glyphs. Two binary64 experiments exceeded the 32,000-gate
construction ceiling before floating-point packing. The wide shifted divider
reached 226 of 2,045 remainder steps after its initial prefix. The modular
squaring approach reached 22,836 gates after processing the first of six
high exponent bits and exceeded the ceiling on the next squaring step.
A radix-4 binary64 prototype reached 41 of 1,023 remainder steps at the
same ceiling, even with the maximum exponent gap known and before floating-point
packing. Literal divisors with long odd significands can also exhaust the
construction budget. The `1.1` case reached that limit.

The capacity extensions fit these scalar examples at the default limits.

| Example | Construction gates | Emitted glyphs |
| --- | ---: | ---: |
| Binary64 remainder by `−3.0` | 2,277 | 6,621 |
| Binary64 remainder of two runtime values widened from binary32 | 17,141 | 50,487 |
| Binary32 `powi` with a runtime exponent from 0 through 3 | 5,073 | 15,366 |

Indirect calls use closed target sets and predicated dispatch. Next frontend
extensions include additional widths, external/library calls and broader ABI handling.

References: [LLVM 20.1 language reference](https://releases.llvm.org/20.1.0/docs/LangRef.html),
[LLVM UB manual](https://llvm.org/docs/UndefinedBehavior.html),
[llvmlite parsing](https://llvmlite.readthedocs.io/en/v0.46.0/user-guide/binding/modules.html).

Odd/wide integer tests compare i3/i7/i33/i65/i128 arithmetic with Clang-linked
native LLVM wrappers and actual HarfBuzz results, including wide multiply and
divide. Exhaustive i3 checks cover ordinary overflow, shifts and division faults.
Additional native checks cover all comparisons, conversions, count/reversal,
byte swaps and funnel shifts at widths through i128, plus overflow/saturation,
range promises, memory, aggregate results and byval/sret splitting. No-wrap and
exact shift flags receive explicit poison checks. Clang `_BitInt(33)` and
optimized summation, plus Clang/Rust u128 programs, are tested as both `.ll` and
`.bc` against native shared libraries. Five new fonts run with multiple inputs
in the independent browser HarfBuzz build.

Fixed-vector validation adds native references with generated i64-buffer shims,
so tests do not assume a particular host vector calling convention. Arithmetic
and comparisons include i3/i8/i33/i65 lanes; reductions, elementwise intrinsics,
conversions and bitcasts cover masks and wide values. Tests exercise dynamic
lane indices (including i1 and i128), shuffle length changes and splat masks,
per-lane poison, division faults in unused lanes, vector memory and allocation
padding, globals, range contracts, phi/indirect calls and byval/sret fields.
Exhaustive i3 lane-pair checks run through both the circuit evaluator and
HarfBuzz. Scalable storage-source regressions run in subprocesses so a future
LLVM layout assertion fails a test rather than terminating the test runner.
Seven new demo fonts also execute with multiple inputs in browser HarfBuzz.

Masked-memory validation exhausts four-lane masks across negative/positive
base offsets at i8/i16/i32/i64/i128. Defined cases compare actual shaping with
native LLVM; invalid accesses check diagnostics. Tests cover short allocations,
all-off null/poison bases, alignment, readonly destinations, passthrough/stored
poison, unsupported masks and widths/layouts, and call-site contracts. Clang
predicated-tail IR/bitcode and Clang/Rust packing programs are compared with
native shared libraries, with optional LLVM optimization on and off. The
experimental pure-compress intrinsic is checked against an independent
compiled C lane-copy loop: LLVM 20's ARM code generator aborts while attempting
to lower that intrinsic, so it is not used as this operation's native oracle.
Seven further fonts run with multiple inputs in browser HarfBuzz, including
an out-of-bounds tail diagnostic.

Pointer-vector validation adds 84 tests for masked gather/scatter at i1/i3/i8/
i24/i33/i64/i128, all four-lane masks, repeated destinations, enabled-address
alignment, invalid inactive addresses, padded scalar stride, pointer payloads
and opaque provenance. Tests compare vector GEPs over different allocations,
pointer shuffles/selects/phis, function-pointer gathers/compression and real
Clang/Rust programs against native execution, through text and bitcode with
optimization on/off. A vector-GEP global initializer uses equivalent scalar
relocations in its native reference: LLVM 20's ARM object generator cannot emit
the vector constant relocation. Pointer-valued entry ABI, numeric views,
ordered comparisons and non-default address spaces receive rejection tests.
Seven additional fonts execute in browser HarfBuzz, including masked-off bad
indices and active invalid-memory diagnostics. All 85 preceding font/manifest
pairs remain byte-identical.

Byte-library validation adds 95 cases for native linked `memcmp/bcmp`,
`strcmp/strncmp`, `memchr`, `strlen/strnlen` and ordinary memory calls. Sign
comparisons cover high unsigned bytes and every short length; searches check
first matches, conversion of the search character, pointer results and bounds.
Other cases cover overlap, full comparison spans, zero-length invalid bases,
early termination under huge bounds, unterminated storage, unread poison tails,
opaque pointer copies/views, declaration contracts, custom defined bodies and
strict signatures. Builtin controls are checked before optimization, including
quoted attribute values that must not act as attribute keys or keywords.
Native regressions also check custom library definitions under requested
optimization, without requiring explicit builtin-control attributes. A custom
fortified-memory function uses `nobuiltin` only in its native oracle to prevent
the native code generator from making the same libc substitution.
Clang byte/string programs and Rust slice comparisons run as text and bitcode
against native shared libraries, with optimization on/off. Eight new fonts run
in browser HarfBuzz, and their checked-in bitcode reproduces the text fonts.

Three-way comparison validation adds 73 native LLVM cases for `scmp`/`ucmp`,
with independent input/result widths, i1/i3/i8/i32/i64/i65/i128 inputs,
i2 through i128 results, exhaustive i3 pairs, random vectors, per-lane poison
and freeze. References use generated integer-buffer shims rather than a host
vector ABI. All 92 preceding font/manifest pairs remain byte-identical.

ODR/COMDAT validation adds 70 cases for defined ODR functions, mutable globals,
aliases, callback identity, aliased entries and retained associated constructors.
Tests cover `any`/`nodeduplicate`, named and implicit group references, quoted
keys, keyword-like identifiers/data and rejection of unsupported selection or
linkage before optimization. Native LLVM references use equivalent strong aliases
and omit COMDAT decorations where Mach-O cannot represent them; the retained
single-module computations and fresh-invocation guard behavior are unchanged.
Real Clang C++17 programs at `-O0`/`-O1`, from both host and ELF-target IR/bitcode,
match native shared libraries with font optimization on/off. Two C++ translation
units are also linked with LLVM before compilation, then compared with a native
two-file library: shared ODR state and initialization exactly once must agree.
Default ABI guards are covered by the subsequent guard-runtime tests. Six ODR fonts
run in browser HarfBuzz, all four C++ bitcode fonts reproduce their text versions,
and all 100 preceding font/manifest pairs remain byte-identical.

Atomic validation adds 284 cases using actual LLVM native object code and
Clang/Rust shared libraries. RMW tests cover all fifteen supported operations
at i8/i16/i32/i64/i128, unsigned/signed boundaries, reduced exhaustive i8 pairs,
and random values; they compare both the original and final memory values.
CAS tests cover success/failure, weak refinement, ordering pairs, text/bitcode
and optimization. Isolated weak-CAS references use native strong CAS to check
the chosen no-spurious-failure refinement. Pointer tests cover nulls, provenance,
pointer comparisons and function-pointer exchange followed by indirect calls.
Tests also check load/store orderings, fences, scopes, invalid addresses,
alignment, readonly targets, stack tokens, poison support diagnostics and
predication. Real C11 and Rust atomic sequences and retry loops match native
libraries through `.ll` and `.bc`, with optional optimization on/off. Seven new
fonts execute multiple inputs in browser HarfBuzz. All six frontend bitcodes
reproduce their bundled text fonts, and all 106 preceding pairs remain unchanged.


C++ guard validation adds 84 cases plus four additional two-translation-unit
ODR cases. Clang C++17 local statics at `-O0`/`-O1`, host and ELF-target text
and bitcode, match fresh native executable processes with font optimization
on/off. Fresh processes matter: native statics persist across function calls,
whereas each shape starts with fresh globals. Tests cover input-dependent
initialization, repeated access, conditional first access, initialization counts
and nested distinct guards. Handwritten acquire/release/abort sequences match
both independent native C++ and the actual LLVM program linked with the system
ABI runtime; only the ABI completion byte is compared, not runtime-private
lock bytes. Tests also cover invalid states, recursive initialization,
transitions, bounds/alignment, readonly/expired storage, opaque pointer bytes,
poison, declaration/call contracts, builtin controls and custom defined bodies.
Six checked-in frontend bitcodes reproduce their text fonts; seven new fonts
run in browser HarfBuzz, and all 113 preceding font/manifest pairs are unchanged.


Fixed-point validation adds 200 cases: exhaustive i3 operand pairs, endpoint
scales including signed/unsigned i1, odd i7/i33/i65 widths, native LLVM i8/i16/
i32/i64 arithmetic, bounded i128 specialization, fixed vectors, lane poison and
freeze, predicated UB, scale rejection and explicit gate limits. Random native
comparisons include deliberately nonoverflowing operands; wide circuits use the
circuit evaluator across many inputs and selected real HarfBuzz invocations.
Clang `-ffixed-point` C at `-O0`/`-O1`, text/bitcode and optional optimization
on/off, is compared with native shared libraries. Eight new fonts run through
browser HarfBuzz, all eight bitcode demos reproduce their text fonts, and all
120 preceding font/manifest pairs remain byte-identical. Native inexact results
are compared against the LLVM-permitted adjacent rounding values rather than
assuming a universal target rounding mode.


Runtime-check, hint and object validation adds 153 cases. Actual native LLVM
and Clang/Rust child executables check both successful values and trap/abort
termination; native C signal handlers exit cleanly on intentional traps. Tests
cover transitive direct/indirect calls, constructors, sret results, poison return
contracts, post-trap invalid memory and loop limits, fresh subsequent shapes,
UBSan code recording, all prefetch hint combinations and nonfaulting invalid
hint addresses. SSA copies use equivalent native returns because they are
optimizer-temporary intrinsics. Pointer identities retain aliases, callbacks
and poison; inrange GEPs are checked on defined uses. Clang UBSan trap-mode C at
-O0/-O1 and Rust FFI abort programs run as text/bitcode with optional optimization
on/off. Clang strict-vtable C++ host/ELF text/bitcode matches native libraries
through virtual dispatch and reconstruction. Nine new fonts run in browser
HarfBuzz and their bitcodes reproduce text fonts; all 128 preceding pairs remain
byte-identical. A metadata regression verifies that function/module call-site
attribute-group numbers differ while range and callees still resolve correctly;
quoted inrange-like names remain literal.


Library callback validation adds 125 cases covering all 17 supported library
declarations in mixed library/definition dispatch. Native LLVM comparisons
cover byte comparisons/searches, pointer-returning copies/fills, fortified
operations, C++ guard function tables and indirect abort termination. Tests
check global/memory/atomic/phi identity, builtin controls, callee constraints,
selected parameter/return contracts, readonly memory, invalid targets,
signatures/address spaces, target/call-depth budgets and custom named bodies.
Normal control flow with a personality matches native code; actual EH
instructions still reject. Clang -O0/-O1 and Rust -O1 text/bitcode programs match
native shared libraries with optional LLVM optimization on/off. Eight new fonts
pass browser HarfBuzz and their bitcodes reproduce text fonts; all 137 preceding
font/manifest pairs remain byte-identical.


Fixed-vector structure adds 197 cases in `tests/test_vector_structure.py`:
integer lane routing at i1/i3/i8/i33/i65/i128, odd-sized vectors, every positive
and negative splice immediate at N=1/3/4/7/16, subvector overwrites, local poison
and dropped poisoned inputs, pointer-vector memory/copies followed by indirect
calls, step vectors, and active-lane masks. Small mask widths are exhaustively
checked; i32/i64 boundaries and random cases compare directly with native LLVM
intrinsic execution. Unusual mask widths use an independent widened scalar
LLVM reference. Step-vector references use LLVM constant sequences. Native
vector helpers run LLVM's standard optimization pipeline where fixed subvector
intrinsics need conversion to shuffles before ARM code generation; the font
compiler is tested with optimization both off and on. The host ARM selector
cannot handle a one-lane i128 vector ABI, so native step-vector i128 checks use
2/3/16 lanes. Invalid immediates, too-small step elements, scalable types and
lane budgets reject explicitly before optional optimization.

Clang -O0/-O1 and Rust -O1 text/bitcode programs match native shared libraries.
The Rust array implementations also independently check the hand-written
intrinsic programs. Six new bitcodes reproduce their text fonts byte-for-byte;
all 151 fonts run through browser HarfBuzz, and all 145 preceding font/manifest
pairs remain unchanged. Current measurements and validation runs are recorded
in `benchmarks/latest.json` and `benchmarks/validation.json`.


Vector predication adds 299 cases in `tests/test_vp.py`: 290 operation/semantics
cases and nine bundled-bitcode reproductions. All 44 supported families are
covered. Native LLVM comparisons cover arithmetic, integer intrinsics,
reductions, conversions and all ten comparison predicates across masks and
explicit lengths. i3 binary operations are exhaustively checked; i64/i128
lanes, signed division overflow, disabled zero divisors, oversized shifts,
poison data/controls, undefined select tails, pointer selection through memory
and indirect calls, invalid widths and resource limits receive focused checks.
The ARM native selector cannot lower VP select/merge directly, so those tests
use their ordinary-select LLVM expansions as an independent native reference.
Other operation tests compile the VP intrinsics themselves to native code.

Clang/Rust -O2 text and bitcode examples, with font optimization on/off, match
native shared libraries. Their scalar loops also independently check chained
VP widening/multiplication/reduction, predicated division/reduction, and merge.
Native references exclude enabled zero divisors; disabled zeros are exercised.
All nine new bitcodes reproduce their text fonts. The 151 preceding pairs
remain unchanged; current measurements cover 160 fonts. The previous full LLVM
suite report remains historical, with current VP and existing vector regression
runs recorded separately in `benchmarks/validation.json`.


VP memory adds 152 cases in `tests/test_vp_memory.py`: 143 native/semantics
cases and nine bundled-bitcode reproductions. Native LLVM directly executes all
four VP memory operations, including integer and pointer payloads. Tests vary
all four-lane masks and lengths, contiguous offsets, indexed aliases, odd and
wide scalar types through i128, disabled invalid addresses, explicit/default
alignment, poisoned controls/data, immutable memory, call promises and limits.
Overlapping pointer scatter followed by gather and indirect calls checks opaque
provenance; malformed/unimplemented layouts and ABI forms reject explicitly.
Clang/Rust -O2 .ll/.bc programs and the hand-written VP implementations match
native shared libraries with font optimization both off and on. Native execution
excludes undefined memory accesses. All 160 preceding font/manifest pairs are
unchanged; measurements at that stage covered 169 fonts. That increment's
targeted validation is recorded separately from the historical full LLVM run.


Review fixes add 40 native regression cases in `tests/test_review_fixes.py`.
They cover packed GEP load/store at i24/i40/i48/i56/i72/i120, nested structs and
arrays, constant pointer relocations, over-aligned integer and pointer layouts,
text/bitcode and optional optimization, plus rejection of sub-byte/odd-bit
vector-lane GEPs before LLVM passes. The existing 169 font/manifest pairs remain
unchanged. `benchmarks/review-fixes.xml` records the focused run; the review's
complete LLVM suite is recorded separately in `benchmarks/review-junit.xml`.


Strided VP memory adds 99 cases in `tests/test_vp_strided.py`. Reduced-width
matrix tests cover every four-lane mask, lengths 0–4, forward/reverse/broadcast
addresses and enabled out-of-bounds accesses. Scalar strides span i1/i3/i8/i32/
i64/i128, including pointer-width wrapping. Further native cases check odd and
wide payloads, high bits/random values, base alignment, partial-byte store
overlap, typed pointer stores/loads, callback tables and fresh mutable memory.
Poison masks, lengths, strides and data, empty operations, readonly memory,
explicit `noundef`, unsupported ABI attributes and resource limits are checked.
Clang/Rust native libraries check all three program versions through `.ll` and
`.bc`, with optimization on/off. Nine bundled bitcodes reproduce their fonts.
The 192 preceding VP memory/GEP regressions pass. All 178 font/manifest bundles
were rebuilt and checked with native HarfBuzz; the 169 preceding pairs remain
byte-identical after this compiler change. All 178 fonts also pass browser
HarfBuzz. Current targeted results are in `benchmarks/validation.json`; the
previous 3,102-test full-suite report is historical and was not rerun for this
increment.

String search/copy support adds 116 cases in `tests/test_string_library.py`,
covering native libc comparisons, text/bitcode, optional optimization, dynamic
offsets, returned pointers, finite indirect dispatch and supplied custom bodies.
Diagnostics cover overlap (including padding), invalid/readonly memory,
unterminated sources, poison bytes, return contracts and resource bounds.
Clang `strings.c` is checked against a native shared library; its six bundled
bitcode builds reproduce their text fonts and manifests exactly.

This increment passes 329 targeted Python checks and all 184 browser font tests.
Eight existing Rust frontend checks skip because `rustc` is unavailable here;
the checked-in Rust bundles still reproduce and execute in browser HarfBuzz.
All 184 font/manifest pairs reproduce, and the 178 preceding pairs are unchanged.
Native shared-object references use PIC and bind supplied function definitions
locally to avoid ELF libc interposition. The legacy frontend checks use Clang 22
with lifetime markers disabled for LLVM 20 compatibility; static native
executable references use non-PIE linking. The full LLVM and shared-backend
suites were not rerun. Exact commands, environment and JUnit reports are in
[string-library-validation.json](benchmarks/string-library-validation.json).

Concatenation and fortified strings add 124 cases in `tests/test_string_append.py`.
Native libc comparisons cover text/bitcode, optional LLVM optimization, returned
pointers, padding/truncation, zero and enormous source counts, prefix scanning,
overlap, poison, readonly/invalid memory, builtin controls and finite indirect
dispatch. Supplied definitions retain their bodies. Native fortified failures
abort under a signal-catching driver; the corresponding fonts report buffer
overflow. Tests check exact bounds including terminators, prefixes and padding,
verify that rejected copies leave the destination unchanged, and ensure that
truncated concatenation overwrites stale tail bytes with a NUL.

Clang `string-append.c` is checked against a linked native library through `.ll`
and `.bc`, with optimization on/off. All eight new bitcodes reproduce their
text fonts and manifests. This increment passes 241 targeted Python checks,
including the complete 116-case preceding string suite and all-font reproduction,
plus all 192 browser font tests. All 184 preceding font/manifest pairs remain
unchanged. The full LLVM and shared-backend suites were not rerun; commands,
environment and reports are in
[string-append-validation.json](benchmarks/string-append-validation.json).

Bounded C/C++ cleanup adds 85 cases in `tests/test_destructors.py`: reverse
registration order, selective/repeated/nested finalization, callback-created
registrations, module priorities/aliases and reverse finalizer arrays, return
and `sret` snapshots, cleanup-time termination, success codes, invalid callbacks,
expired arguments, builtin controls, supplied bodies and capacity/step/depth
bounds. Native Clang C++17 `-O0`/`-O1` text and bitcode are compared with fresh
processes under both font optimization modes. Signal-catching drivers test
native abort/trap behavior without leaving callbacks registered in Python.
Native module references use Clang's init/fini-array configuration; Mach-O tables
are checked against equivalent ELF tables. A teardown-created callback test
verifies that registrations made by module destructors also run before exit.

This increment passes 348 unique targeted Python checks and all 200 browser
font tests. Eight existing Rust cases skip because `rustc` is unavailable.
All 200 font/manifest pairs reproduce, all 192 preceding pairs are unchanged,
and eight new bitcodes reproduce their text bundles. The full LLVM and shared
backend suites were not rerun. Exact selections, environment and JUnit reports
are in [destructor-validation.json](benchmarks/destructor-validation.json).

Virtual pointer validation adds 108 checks in `tests/test_pointer_casts.py`:
scalar/vector casts and relocations, integer and byte memory views, tagging and
masking, partial pointer writes, callbacks, lane isolation, selected origins,
poison/freeze, atomics, dereferenceability and provenance budgets. Native LLVM
and Clang `-O0`/`-O1` text/bitcode references cover both font optimization modes.
Absolute native addresses are not compared with the compiler's virtual map;
checks use relative offsets, alignment and portable observable results.

This increment passes 642 unique targeted Python checks and all 210 browser
font tests. Ten existing Rust frontend checks skip because `rustc` is unavailable.
All 210 font/manifest pairs reproduce, the 200 preceding pairs are unchanged,
and all ten new bitcodes reproduce their text bundles. Native i128 atomic
references require GCC `libatomic` loaded globally on this host. The complete
LLVM and shared-backend suites were not rerun. Commands, environment and JUnit
reports are in [pointer-validation.json](benchmarks/pointer-validation.json).

Bounded heap validation adds 89 checks in `tests/test_heap.py`: escaping and
selected allocations, pointer/poison preservation through resizing, clearing,
full-width multiplication overflow, invalid releases, access bounds, zero-size
choices, resource limits, builtin controls and supplied bodies. Native LLVM/C
references cover both pointer models; Clang `-O0`/`-O1` text and bitcode cover
both font optimization modes. Constructor-allocated storage is checked through
module cleanup against fresh native processes.

This increment passes 427 unique targeted Python checks and all 219 browser
font tests. Four existing Rust frontend checks skip because `rustc` is unavailable.
All 219 font/manifest pairs reproduce, the 210 preceding pairs are unchanged,
and all nine new bitcode entry points reproduce their text bundles. The complete
LLVM and shared-backend suites were not rerun. Commands, environment and reports
are in [heap-validation.json](benchmarks/heap-validation.json).

C++ allocation validation adds 135 checks in `tests/test_new_delete.py`: all
twelve imported ABI operators, scalar/array and sized/aligned combinations,
zero-size identities, matching-family/size/alignment checks, null/poison,
capacity, forged pointers, builtin controls, paired replacements and bitcode
reproduction. Native LLVM checks cover both pointer models and optimization
modes. Six generated C++ entry functions are compared with native libraries
for all sixteen frontend combinations of `-O0`/`-O1`, sized deletion on/off,
text/bitcode and font optimization. Separate runtime-length array checks cover
cookies and reverse destruction within an explicit twelve-block budget.

This increment passes 418 distinct targeted Python checks without skips and
all 228 browser font tests. All 228 font/manifest pairs reproduce, the 219
preceding pairs are unchanged, and all nine new bitcode entry points reproduce
their text bundles. The full LLVM and shared-backend suites were not rerun.
Commands, environment, test selections and JUnit reports are in
[new-delete-validation.json](benchmarks/new-delete-validation.json).

Nothrow and placement validation adds 151 checks in
`tests/test_nothrow_placement.py`: imported ABI variants, ordinary/nothrow
delete compatibility, null failure, zero-size success, readonly and custom-layout
tag imports, poisoned/invalid arguments, resource boundaries, family checks,
placement callbacks, preserved allocation authority and interior offsets, and
unchanged heap lifetime after placement delete. Native placement references
use the actual standard `<new>` inline operators. Eight frontend combinations
of `-O0`/`-O1`, text/bitcode and font optimization compare six C++ entry functions
with native libraries.

This increment passes 551 distinct targeted Python checks without skips and all
236 browser font tests. All 236 font/manifest pairs reproduce, the 228 preceding
pairs are unchanged, and all eight new bitcode entry points reproduce their
text bundles. The full LLVM and shared-backend suites were not rerun. Commands,
environment, selections and JUnit reports are in
[nothrow-placement-validation.json](benchmarks/nothrow-placement-validation.json).

VP pointer validation adds 108 checks in `tests/test_vp_pointers.py`: masked
pointer/integer conversions at i1–i128, integer-memory and byte-view round trips,
all pointer comparison predicates, opaque equality and callback filtering,
mask/length guards, poison/freeze, source/result shape validation, and rejection
of raw-address and cross-lane allocation forgery. Native LLVM VP operations
provide the reference; comparison outputs and disabled lanes are sanitized
before scalar observation. The callback example uses ordinary conditional
dispatch after VP comparison to avoid LLVM 20's pointer `vp.select` code-generation
limitation.

This increment passes 466 distinct targeted Python checks and all 242 browser
font tests. Eight existing Rust frontend checks skip because `rustc` is unavailable.
All 242 font/manifest pairs reproduce, the 236 preceding pairs are unchanged,
and all six new bitcode entry points reproduce their text bundles. The full
LLVM and shared-backend suites were not rerun. Commands, environment, exact
regression selections and JUnit reports are in
[vp-pointers-validation.json](benchmarks/vp-pointers-validation.json).

Computed-goto validation adds 103 checks in `tests/test_indirect_branches.py`:
native label-table dispatch, SSA joins and loops, pointer memory/copies/vectors,
quoted and numeric symbols, alias entries, null checks, virtual integer round
trips, guarded invalid labels, forgery rejection and resource limits. The matrix
covers both pointer models, text/bitcode and optional compiler optimization.
Eight frontend configurations compare four GNU C entry functions against native
Clang libraries at `-O0`/`-O1`. Seven bitcode entries reproduce their bundled
text fonts. Commands, environment and reports are in
[indirect-branches-validation.json](benchmarks/indirect-branches-validation.json).

This increment passes 287 distinct targeted Python checks and all 249 browser
font tests. Three existing Rust frontend checks skip because `rustc` is
unavailable. All 249 font/manifest pairs reproduce, and all 242 preceding pairs
remain unchanged. The full LLVM and shared-backend suites were not rerun.

Vector-search validation adds 156 checks in `tests/test_vector_search.py`:
first-nonzero search, independent result widths and all-zero poison contracts,
unequal vector lengths in masked membership, last-active passthrough, poison
data/control, inactive calls, callbacks, block labels and selected pointer
authority. It covers i1–i128 data, lane counts through 16, text/bitcode,
optimization and all five bundled bitcode reproductions. Actual native LLVM
provides first-search and canonical membership references; independent native
`ctlz`/element extraction and scalar C loops cover host selector limitations.

The existing Clang vector-structure fixture now emits AArch64 IR so its C
two-lane vector arguments keep the intrinsic signatures. Its host-native
reference uses standard C vector shuffles; x86 SysV coerces those small vector
arguments to `double` in the original named calls. The changed native reference
also avoids Clang 22 subvector-selector crashes. Commands, environment and
reports are in [vector-search-validation.json](benchmarks/vector-search-validation.json).

This increment passes 453 distinct targeted Python checks and all 254 browser
font tests. Eight existing Rust frontend checks skip because `rustc` is
unavailable. All 254 font/manifest pairs reproduce, and all 249 preceding pairs
remain unchanged. The full LLVM and shared-backend suites were not rerun.

The vector-search review fixes poisoned computed-goto targets that still
enabled matching destination blocks. A conditional invalid branch could expand
an unreachable i128 multiplication loop past the default gate budget, rejecting
the entire program even for valid inputs. Branch matching now checks poison
before enabling successors, as finite indirect calls already do.

Forty new regressions cover constant and dynamic poisoned labels transported
directly or through last-active extraction, rejected aborts/writes, a 1,024-gate
budget, fresh calls after traps, both pointer models and text/bitcode. They also
check first-search priority with multiple nonzero lanes and membership lists
longer than the input vector. The indirect-loop bundle now uses 1,887 gates and
287,444 bytes; its paired bitcode reproduces the corrected font and manifest.
Review commands and results are in
[vector-search-review-validation.json](benchmarks/vector-search-review-validation.json).

The review passes 292 distinct targeted Python checks without skips and all
254 browser font checks. All 254 pairs reproduce; the 253 other font/manifest
pairs remain byte-identical. The full LLVM and shared-backend suites were not rerun.

Integer matrix validation adds 152 checks in `tests/test_matrices.py`, comparing
real LLVM matrix lowering and Clang matrix-extension libraries with circuit
and HarfBuzz execution. It covers rectangular shapes, odd/wide element widths
through i128, wrapping, per-output poison, pointer authority, invalid shapes and
resource bounds. Eight Clang frontend configurations exercise `-O0`/`-O1`,
text/bitcode and compiler optimization. Seven paired bitcode examples reproduce
their text bundles. Additional native/font checks cover 4×4 i1/i3 products.

This increment passes 454 distinct targeted Python checks and all 261 browser
font tests. Four existing Rust frontend checks skip because `rustc` is
unavailable. All 261 font/manifest pairs reproduce, and all 254 preceding pairs
remain byte-identical. The full LLVM and shared-backend suites were not rerun.
Commands, environment and reports are in
[matrices-validation.json](benchmarks/matrices-validation.json).

The matrix review fixes loss of poison on dimension arguments. A literal
dimension can become poison through a call-site `range` contract even though
its bits still describe a valid shape. Transpose and multiplication now taint
every output with dimension poison, preserving later `noundef` checks.
Discarding a poison result or freezing it remains allowed; inactive calls do
not report faults.

Fifty-eight new checks cover all five dimension positions, both pointer models,
text/bitcode, observed/discarded/frozen poison, `noundef` returns and fresh calls
after traps. Valid dimension contracts also match native LLVM with optional
optimization. Review results are recorded in
[matrices-review-validation.json](benchmarks/matrices-review-validation.json).

The review passes 338 distinct targeted Python checks, with one Rust frontend
skip because `rustc` is unavailable. All 261 browser checks and all bundled
reproductions pass; every font/manifest pair remains byte-identical.

Matrix column-major memory adds 148 checks in `tests/test_matrix_memory.py`.
Actual native LLVM lowering and Clang builtins check packed rows, padded
columns, byte-aligned widths through i128, runtime/constant strides, alignment,
and load/transpose/store composition. Boundary cases cover stride-width
wrapping and signed GEP indices, unsigned minimum checks, control/payload
poison, readonly storage, pointer-byte transport and authority isolation.
All eight frontend optimization/text/bitcode configurations pass, and seven
new bitcode examples reproduce their bundled fonts.

This increment passes 459 distinct targeted Python checks and all 268 browser
font tests. Four existing Rust frontend checks skip because `rustc` is
unavailable. All 268 font/manifest pairs reproduce; the 261 preceding pairs
remain byte-identical. Existing matrix, matrix-contract and VP memory tests
pass; the large VP mask/length/location grid and full LLVM/shared-backend
suites were not rerun. Commands, environment and reports are in
[matrix-memory-validation.json](benchmarks/matrix-memory-validation.json).

Masked histogram validation adds 65 checks in `tests/test_histograms.py`.
Actual native LLVM intrinsics and independent scalar C/Python references cover
all four-lane masks, repeated buckets, wrapping, odd/wide counters through i128,
1–16 lanes, pointer-byte authority, poison, readonly storage, alignment, excluded
partial overlaps, malformed overloads and resource bounds. Eight Clang scalar
frontend configurations exercise text/bitcode, `-O0`/`-O1` and optional compiler
optimization. Four new bitcodes reproduce their text bundles.

Review also fixes a pre-existing layout mismatch: LLVM passes previously used
an empty layout for layout-less input while circuit lowering used the documented
fallback. Wide array stores could consequently use twelve-byte i65 spacing
while surviving GEPs used sixteen bytes. LLVM optimization now receives the
same fallback layout. Eight additional native/font checks cover array strides
and structure offsets. Histogram modules bypass LLVM 20 optimization because
its alias analysis can incorrectly reuse values across pointer-vector writes;
the stored-pointer example verifies this protection with `--optimize`.

This increment passes 253 distinct targeted Python checks and all 272 browser
font tests, with no skips. All 272 font/manifest pairs reproduce, and all 268
preceding pairs remain byte-identical. The full LLVM and shared-backend suites
were not rerun. Commands, review evidence and reports are in
[histograms-validation.json](benchmarks/histograms-validation.json).

Element-wise atomic bulk memory adds 113 checks in `tests/test_atomic_memory.py`.
Native LLVM lowering and libc-backed runtime helpers check final copy/move/set
bytes for all five element sizes and both count widths. Further circuit and
HarfBuzz checks cover positive/multiple counts, alignment, bounds, strict copy
overlap, overlapping moves, poison controls/payloads, readonly storage, inactive
calls, pointer authority in both modes, whole 16-byte elements and resource
bounds. Eight Clang `-O1`/`-O2` text/bitcode and requested-normalization
configurations pass, and all five new bitcodes reproduce their text bundles.

This increment passes 297 distinct targeted Python checks and all 277 browser
font tests. Five existing Rust frontend checks skip because `rustc` is
unavailable. Eight native i128 CAS regression cases initially could not resolve
`__atomic_store_16`; loading the installed `libatomic` resolved all eight.
The final regression XML combines the original passing/skipped cases with that
focused retry and identifies both preserved source reports.

All 277 font/manifest pairs reproduce; the 272 preceding pairs remain
byte-identical. Native checks validate the closed single-thread result and do
not test concurrent atomicity. The large scalar atomic RMW grid and full
LLVM/shared-backend suites were not rerun. Commands, environment, retry details
and measurements are in
[atomic-memory-validation.json](benchmarks/atomic-memory-validation.json).

Thread-local storage adds 71 checks in `tests/test_thread_local.py`, comparing
font/circuit execution with genuine native TLS instances on fresh OS threads.
They cover four storage models, direct and intrinsic addressing, scalar widths
through i128, wrapping, shared helper-call state, pointer slots, callbacks,
checked array offsets, constructors, fresh state after traps, readonly storage,
memory budgets, metadata/name parsing and unsupported storage forms. All eight
Clang `-O0`/`-O1`, text/bitcode and normalization configurations pass; five new
bitcodes reproduce their text bundles.

This increment passes 180 distinct targeted Python checks and all 282 browser
font tests. One existing Rust frontend check skips because `rustc` is unavailable.
Global-state, symbol/layout and validation regressions pass. All 282 bundled
font/manifest pairs reproduce, and all 277 preceding pairs remain byte-identical.
The full LLVM and shared-backend suites were not rerun. Commands, environment,
native storage-model normalization and measurements are in
[thread-local-validation.json](benchmarks/thread-local-validation.json).

Predicated vector search adds 78 tests for fixed lanes and independent input/
result widths, runtime masks and EVL, empty searches, original lane indices,
zero-poison contracts, enabled/disabled poison, guarded control diagnostics,
freeze/unused results, call-site promises, pointer authority and resource
limits. Independent scalar C at `-O0`/`-O1` agrees with both the VP fonts and
fonts compiled from the C reference. Native LLVM uses packed active-nonzero
masks and scalar `cttz` to avoid its x86 VP mask legalization failure. Four new
text/bitcode bundles include a 65-bit result and ignored poison tails. Commands,
environment, native reference limitations and measurements are recorded in
[vp-search-validation.json](benchmarks/vp-search-validation.json).

This increment passes 569 distinct targeted Python checks and all 286 browser
font tests. Four existing Rust frontend configurations skip because `rustc` is
unavailable. Existing vector-search, VP and validation regressions pass. All
286 bundled font/manifest pairs reproduce; the 282 preceding pairs remain
byte-identical. The full LLVM and shared-backend suites were not rerun.

Integer partial reductions add 123 tests covering native LLVM arithmetic at
six widths and six lane/factor combinations, text/bitcode and optional
normalization, wrapping, per-output poison, freeze/unused values, guarded
`noundef` contracts, isolated pointer authority, malformed shapes and resource
budgets. Independent Clang scalar references at `-O0`/`-O1` agree with both the
intrinsic and scalar fonts. Six new font bundles reproduce from paired bitcode.
Commands, environment and measurements are in
[partial-reduction-validation.json](benchmarks/partial-reduction-validation.json).

This increment passes 197 distinct targeted Python checks and all 292 browser
font tests, with no skips. Selected existing reduction, conversion, range,
structural-poison and pointer-memory/indirect-call regressions pass, along with
all validation tests. All 292 bundled font/manifest pairs reproduce; the 286
preceding pairs remain byte-identical. The complete LLVM, VP and shared-backend
suites were not rerun.

Fixed-vector chunk lengths add 108 tests for eight count widths and four
factors, text/bitcode with optional normalization, native specification bounds,
all i8 inputs and full chunk sequences, wide-count saturation, poison and
call-site promises, discarded results and rejected profiles. Complete VP
load/reduction loops agree with native LLVM; independent Clang C checks the
font's exact selection policy and final sums. Five new bitcode bundles reproduce
their fonts and manifests. Commands, environment, native bounds checks and
measurements are in
[vector-length-validation.json](benchmarks/vector-length-validation.json).

This increment passes 188 distinct targeted Python checks and all 297 browser
font tests, with no skips. Existing active-lane-mask, VP arithmetic/memory
control and validation regressions pass. All 297 bundled font/manifest pairs
reproduce; the 292 preceding pairs remain byte-identical. The complete LLVM,
VP and shared-backend suites were not rerun.

Thread-local destruction adds 79 tests using fresh native processes, real
thread-exit hooks and actual Clang object guards. They cover both imported
names, pointer models, text/bitcode and normalization, reverse and conditional
cleanup, explicit null/DSO finalization, nested finalization, callbacks registered
during TLS cleanup, constructors and module destructors, return snapshots,
contract/signature failures, combined budgets, late registration and termination.
Six new bitcode bundles reproduce their fonts and manifests. Commands,
environment, native DSO requirements and measurements are in
[thread-destructors-validation.json](benchmarks/thread-destructors-validation.json).

This increment passes 236 distinct targeted Python checks and all 303 browser
font tests, with no skips. All existing destructor and TLS regressions pass.
All 303 bundled font/manifest pairs reproduce; the 297 preceding pairs remain
byte-identical. The complete LLVM and shared-backend suites were not rerun.

Constant queries and side-effect markers add 112 tests for native LLVM scalar/
aggregate queries, relocation handling, quoted overload/type names, strings,
normalization-dependent results, internal arguments, poison and contracts,
pointer authority, bounded marked loops, rejected operand profiles and actual
Clang builtins. Six new bitcode bundles reproduce their text fonts and manifests.
Commands, environment, native-linker details and optimization caveats are in
[constant-queries-validation.json](benchmarks/constant-queries-validation.json).

This increment passes 227 distinct targeted Python checks and all 309 browser
font tests, with no skips. Existing symbol/layout, validation, expect/probability,
SSA-copy and pointer-identity regressions pass. All 309 bundled font/manifest
pairs reproduce; the 303 preceding pairs remain byte-identical. The complete
LLVM and shared-backend suites were not rerun.

Single-value liveness hints add 78 tests covering six integer widths,
text/bitcode and normalization, partially poison aggregates, quoted types,
local/global/function pointers, both pointer models, unused out-of-range
pointers, pointer authority, guarded contracts, actual load faults, marked
infinite loops, rejected profiles and Clang variable-liveness output at
`-O0`/`-O1`. Five bitcode bundles reproduce their fonts and manifests. Commands,
environment and measurements are in
[fake-use-validation.json](benchmarks/fake-use-validation.json).

This increment passes 208 distinct targeted Python checks and all 314 browser
font tests, with no skips. Existing validation, constant-query and side-effect
regressions pass. All 314 bundled font/manifest pairs reproduce; the 309
preceding pairs remain byte-identical. The complete LLVM and shared-backend
suites were not rerun.

Optional runtime-check controls and widenable conditions add 79 tests covering
ten check kinds/control combinations, text/bitcode and normalization, metadata
byte escapes, native default policies, combined flags, equivalent paths,
guarded UBSan traps and recovery, invalid loads, marked loops, rejected profiles
and Clang builtins at `-O0`/`-O1`. Five bitcode bundles reproduce their fonts
and manifests. Native raw-IR references use Clang's -O1 lowering to avoid its
unprocessed widenable-i1 -O0 backend failure. Commands, environment and
measurements are in
[check-controls-validation.json](benchmarks/check-controls-validation.json).

This increment passes 323 distinct targeted Python checks and all 319 browser
font tests, with no skips. Existing validation, liveness-hint and non-Rust
termination/identity/hint/sanitizer regressions pass. Native Rust configurations
are excluded because `rustc` is unavailable. All 319 bundled font/manifest pairs
reproduce; the 314 preceding pairs remain byte-identical. The complete LLVM
and shared-backend suites were not rerun.

Bounded dynamic-stack lifetimes add 81 tests for six integer widths,
text/bitcode and normalization, both pointer models, variable extents,
branch/loop allocations, cross-block markers, initial dead/end-only storage,
restart poison and byte/tag reset, stackrestore protection, resource bounds,
rejected profiles and independent Clang C99 references. Six new bitcode bundles
reproduce their fonts and manifests. An obsolete rejection of defined TLS
constants is now a positive regression, matching the preceding compiler's
existing TLS support. Commands, environment and measurements are in
[dynamic-lifetimes-validation.json](benchmarks/dynamic-lifetimes-validation.json).

This increment passes 179 distinct targeted Python checks and all 325 browser
font tests. One native Rust frontend check skips because `rustc` is unavailable.
Existing dynamic-stack, memory/lifetime and validation regressions pass. The
final focused selection excludes exhaustive and large native overflow cases,
which passed during an initial broader run. All 325 font/manifest bundles
reproduce; the 319 preceding pairs remain byte-identical. The complete LLVM
and shared-backend suites were not rerun.

Integer, pointer and local-variable annotations add 78 tests for six integer
widths, text/bitcode and normalization, poison and unused/frozen values,
callbacks, pointer-buffer copies, auxiliary-authority isolation, preserved
integer pointer authority, retained contracts and declaration refinement,
closed-memory limits, rejected profiles and actual Clang builtins/attributes
at `-O0`/`-O1`. Six new bitcode bundles reproduce their fonts and manifests.
Commands, environment and measurements are in
[annotations-validation.json](benchmarks/annotations-validation.json).

This increment passes 203 distinct targeted Python checks and all 331 browser
font tests, with no skips. Existing validation, liveness-hint, SSA-copy and
pointer-identity regressions pass. All 331 font/manifest bundles reproduce;
the 325 preceding pairs remain byte-identical. The complete LLVM and
shared-backend suites were not rerun.

Scoped alias declarations add 91 tests for five metadata graph forms,
text/bitcode and normalization, both pointer models, loops/branches/callbacks,
cross-iteration aliasing, module-level slots and helper domains, dominating
redeclarations, nondominating joins, malformed metadata, resource/fault behavior
and actual Clang inlining at `-O0`/`-O1`. Five new bitcode bundles reproduce
their fonts and manifests. Commands, environment and measurements are in
[noalias-scopes-validation.json](benchmarks/noalias-scopes-validation.json).

This increment passes 228 distinct targeted Python checks and all 336 browser
font tests, with no skips. Existing symbol/layout, validation and runtime-check
control regressions pass. All 336 font/manifest bundles reproduce; the 331
preceding pairs remain byte-identical. The complete LLVM and shared-backend
suites were not rerun.

Immutable-region markers add 97 tests for six integer widths, text/bitcode and
normalization, both pointer models, snapshots and post-end writes, branch ends,
pointer storage, variable/empty/interior/overlapping/loop regions, poison and
memory diagnostics, block bounds, invalid descriptor profiles and actual Clang
C++ const statics in fresh processes at `-O0`/`-O1`. Five new bitcode bundles
reproduce their fonts and manifests. The existing native guard test now emits
PIC objects so its LLVM reference can link into PIE executables. Commands,
environment and measurements are in
[invariant-regions-validation.json](benchmarks/invariant-regions-validation.json).

This increment passes 217 distinct targeted Python checks and all 341 browser
font tests, with no skips. Existing guard-runtime, validation and pointer-identity
regressions pass. All 341 font/manifest bundles reproduce; the 336 preceding
pairs remain byte-identical. The complete LLVM and shared-backend suites were
not rerun.

Binary32/binary64 bit support adds 96 tests for exact sign operations, all ten
IEEE classes and combined masks, signed zero and subnormal boundaries,
signaling/quiet NaN payloads, text/bitcode, normalization requests, both pointer
models, internal calls, aggregate constants, vector storage/reshaping, phi and
lane poison, freeze, retained contracts, pointer authority and unsupported
profiles. Native LLVM integer wrappers and independent Clang -O0/-O1 references
compare raw payloads. Five new bitcode bundles reproduce their fonts and
manifests. Commands, environment and measurements are in
[floating-bits-validation.json](benchmarks/floating-bits-validation.json).

This increment passes 317 distinct targeted Python checks and all 346 browser
font tests. One existing Rust frontend test skips because `rustc` is unavailable.
Integer hints, validation and annotation regressions pass. All 346 font/manifest
bundles reproduce; the 341 preceding pairs remain byte-identical. The complete
LLVM and shared-backend suites were not rerun.
