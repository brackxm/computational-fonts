# LLVM compiler measurements

Measured locally on 2026-10-31: macOS arm64, Python 3.12.15, LLVM 20.1.8,
HarfBuzz 15.0.0. Each font uses a 32-block execution budget, three call frames
and 64 global/frame allocation bytes. Variable-count/non-entry allocations have
a 16-byte cap per event. There are at most 16 candidates per indirect
call and 32 module initializer entries. Shaping times are medians of 20 warmed invocations;
build times include parsing, lowering, serialization and manifest generation.
Timings are indicative and depend on the machine and concurrent work.

| Font | Bytes | Glyphs | Gates | Lookups | Build seconds | Shape ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| max | 18,024 | 426 | 98 | 99 | 0.022 | 0.106 |
| loop | 268,500 | 5,300 | 1,744 | 1,568 | 0.267 | 4.225 |
| memory | 62,948 | 1,284 | 384 | 384 | 0.109 | 0.560 |
| clang_max | 39,036 | 834 | 234 | 234 | 0.040 | 0.283 |
| clang_mix | 26,164 | 699 | 189 | 128 | 0.037 | 0.236 |
| clang_indexed | 82,808 | 1,674 | 514 | 483 | 0.450 | 0.778 |
| clang_loop | 107,396 | 2,234 | 722 | 640 | 0.179 | 1.377 |
| rust_max | 18,292 | 432 | 100 | 101 | 0.019 | 0.066 |
| rust_mix | 36,916 | 1,034 | 258 | 196 | 0.042 | 0.324 |
| clang_lookup | 7,992 | 233 | 55 | 40 | 0.064 | 0.028 |
| clang_copied | 61,920 | 1,317 | 395 | 362 | 0.338 | 0.498 |
| clang_checked_add | 17,608 | 531 | 133 | 86 | 0.022 | 0.148 |
| clang_checked_mul | 523,012 | 12,531 | 4,133 | 2,165 | 0.797 | 39.200 |
| rust_lookup | 7,992 | 233 | 55 | 40 | 0.038 | 0.027 |
| rust_checked_add | 17,608 | 531 | 133 | 86 | 0.021 | 0.142 |
| rust_checked_mul | 523,012 | 12,531 | 4,133 | 2,165 | 0.782 | 38.752 |
| clang_sat_add | 19,976 | 531 | 133 | 102 | 0.025 | 0.131 |
| clang_sat_sub | 21,296 | 540 | 136 | 105 | 0.023 | 0.098 |
| clang_global_calls | 26,376 | 711 | 193 | 132 | 0.031 | 0.149 |
| clang_pointer_table | 15,068 | 450 | 106 | 77 | 0.133 | 0.057 |
| clang_pointer_copy | 29,080 | 717 | 195 | 165 | 0.309 | 0.138 |
| rust_sat_add | 19,976 | 531 | 133 | 102 | 0.022 | 0.131 |
| rust_sat_sub | 21,296 | 540 | 136 | 105 | 0.029 | 0.096 |
| rust_global_calls | 26,376 | 711 | 193 | 132 | 0.031 | 0.149 |
| rust_pointer_table | 26,352 | 660 | 176 | 144 | 0.107 | 0.123 |
| rust_pointer_copy | 31,096 | 759 | 209 | 177 | 0.378 | 0.149 |
| clang_dispatch | 105,932 | 2,491 | 765 | 584 | 0.183 | 1.433 |
| clang_dispatch_twice | 201,544 | 4,480 | 1,428 | 1,093 | 0.288 | 4.735 |
| clang_copied_dispatch | 102,704 | 2,422 | 742 | 562 | 0.404 | 1.383 |
| clang_ctor_callback | 12,408 | 348 | 72 | 72 | 0.017 | 0.046 |
| clang_constructors | 12,844 | 356 | 96 | 67 | 0.020 | 0.045 |
| rust_dispatch | 106,168 | 2,494 | 766 | 586 | 0.163 | 1.417 |
| rust_dispatch_twice | 201,348 | 4,483 | 1,429 | 1,095 | 0.261 | 4.557 |
| rust_copied_dispatch | 78,840 | 1,867 | 557 | 436 | 0.362 | 0.855 |
| rust_ctor_callback | 12,460 | 351 | 73 | 72 | 0.023 | 0.047 |
| alias_table | 44,676 | 1,030 | 320 | 260 | 0.109 | 0.316 |
| rust_aliases | 35,612 | 831 | 233 | 204 | 0.036 | 0.223 |
| rust_merged_aliases | 13,912 | 426 | 98 | 68 | 0.016 | 0.050 |
| rust_alias_entry | 12,988 | 359 | 97 | 68 | 0.013 | 0.047 |
| clang_triple | 66,496 | 1,796 | 512 | 386 | 0.120 | 1.026 |
| clang_triple_callback | 151,248 | 3,489 | 1,055 | 865 | 0.325 | 3.697 |
| clang_triple_calls | 83,808 | 2,168 | 636 | 449 | 0.200 | 1.210 |
| clang_byval | 46,808 | 1,354 | 322 | 260 | 0.100 | 0.471 |
| clang_byval_calls | 83,916 | 2,171 | 637 | 450 | 0.530 | 1.212 |
| rust_triple | 66,496 | 1,796 | 512 | 386 | 0.128 | 1.051 |
| rust_triple_calls | 83,808 | 2,168 | 636 | 449 | 0.197 | 1.210 |
| rust_triple_callback | 152,296 | 3,510 | 1,062 | 871 | 0.306 | 3.928 |
| clang_swap64 | 11,052 | 336 | 68 | 68 | 0.014 | 0.057 |
| clang_hinted_bits | 22,620 | 482 | 138 | 138 | 0.028 | 0.103 |
| clang_assumed_bits | 12,156 | 326 | 86 | 71 | 0.017 | 0.050 |
| rust_reverse32 | 6,348 | 173 | 35 | 36 | 0.007 | 0.018 |
| rust_hinted_bits | 10,248 | 272 | 68 | 53 | 0.012 | 0.038 |
| rust_assumed_bits | 12,048 | 323 | 85 | 70 | 0.013 | 0.049 |
| clang_bool_contract | 22,112 | 576 | 148 | 118 | 0.074 | 0.103 |
| clang_aligned_contract | 10,708 | 312 | 60 | 59 | 0.198 | 0.036 |
| clang_offset_contract | 21,340 | 576 | 148 | 117 | 0.080 | 0.093 |
| rust_bool_contract | 22,112 | 576 | 148 | 118 | 0.053 | 0.116 |
| rust_reference_contract | 20,360 | 555 | 141 | 110 | 0.062 | 0.088 |
| range_guard | 5,320 | 101 | 27 | 26 | 0.007 | 0.009 |
| dynamic_stack | 93,792 | 1,854 | 606 | 589 | 0.158 | 0.868 |
| clang_vla | 20,748 | 564 | 144 | 112 | 0.058 | 0.097 |
| clang_vla_scoped | 75,080 | 1,596 | 488 | 454 | 0.200 | 0.625 |
| clang_dynamic_objectsize | 9,792 | 357 | 75 | 41 | 0.060 | 0.058 |
| clang_checked_copy | 42,972 | 1,081 | 295 | 262 | 0.097 | 0.292 |
| clang_checked_move | 85,276 | 2,041 | 615 | 520 | 0.180 | 0.938 |
| clang_checked_set | 46,664 | 1,117 | 307 | 298 | 0.109 | 0.333 |
| clang_bit33 | 147,804 | 3,294 | 990 | 836 | 0.137 | 2.736 |
| clang_optimized_sum | 193,496 | 4,472 | 1,468 | 853 | 0.244 | 9.619 |
| clang_wide_add | 52,788 | 1,674 | 386 | 260 | 0.061 | 1.007 |
| rust_wide_rotate | 167,408 | 3,405 | 1,027 | 964 | 0.156 | 2.287 |
| rust_wide_saturate | 73,000 | 2,067 | 517 | 390 | 0.076 | 1.617 |

`max` is the hand-written SSA/select example. `clang_max` retains Clang's
unoptimized stack memory; `rust_max` uses an optimized integer intrinsic.
These are different circuits implementing the same signed comparison.
The optimized Clang/Rust checked-arithmetic examples compile to identical
font bytes. Checked multiplication needs a wider product to detect overflow,
which explains its larger circuit and higher shaping cost. The copied-array
example includes lifetime markers, a copy from a constant global and dynamic
runtime indexing and mutation.
The dispatch fonts select among four callbacks at shaping time, including one
that mutates a global. The repeated-dispatch examples verify that the second
call sees the first call's effects. Copied-dispatch examples preserve function
identities through memcpy. The Rust callback examples use a native initializer
section; the separate unoptimized Clang constructor example retains two
priority-ordered startup functions. Clang folds the optimized callback example's
constructors into static data before this frontend sees them.
`alias_table` shares code/data identities through aliases, runs an aliased
constructor and restricts the table's callback set with `!callees`.
`rust_aliases` retains two equivalent callbacks at `-O1`; at `-O2`, Rust merges
one into an alias, so `rust_merged_aliases` needs only one dispatch target and
a smaller circuit. `rust_alias_entry` selects that exported alias as the entry.
The aggregate ABI examples add hidden result buffers and caller-owned byval
copies. The Clang and Rust triple constructors produce identical 512-gate fonts;
their manifests expose three `i64` fields and twenty-four `i8` bytes respectively,
following each frontend's LLVM storage type. Callback variants select the
constructor at shaping time. `clang_byval` takes three integer fields as input,
while `clang_byval_calls` makes an implicit private copy during its internal call.
The bit-operation fonts include a 64-bit byte swap, a 32-bit bit reversal,
runtime selection between the two operations, and a nonzero assumption before
combining their results. Permutations only rearrange wires; GSUB still copies
results into output glyphs. The Clang variants retain frontend stack operations
and probability hints; Rust's optimized variants expose smaller circuits.
All six are below 23 KB with these fixed execution limits.
The load-contract fonts exercise boolean range/noundef loads, Rust pointer
alignment/non-null guarantees, and Clang alignment assumption bundles with
constant offsets. The range-guard font returns valid runtime i8 values from
[-2,2) and diagnoses other inputs as poison during shaping. These six fonts
range from 5,320 to 22,112 bytes.
The dynamic-stack font accepts runtime byte counts up to 16, with bounds
computed during shaping. Clang's optimized VLA example needs 144 gates and
20,748 bytes; the unoptimized scoped version preserves explicit stack-save/
restore calls and needs 488 gates and 75,080 bytes. Existing font bytes and
metrics are unchanged; paired manifests now also record the dynamic-allocation
byte cap.
The raw Clang dynamic-object-size example computes a VLA's remaining suffix
length in 75 gates and 9,792 bytes. Fortified copy/move/fill fonts perform
runtime length checks before the same GSUB memory operations, and return the
library-call destination pointer. Their sizes are 42,972, 85,276 and 46,664 bytes.
All 66 previous font/manifest pairs remain byte-for-byte identical after the
integer-width expansion.
The wide-integer fonts add `_BitInt(33)` shifts/arithmetic and an optimized C
summation whose closed form uses i33 multiplication and shifts. The latter
computes a runtime count of 2^32-1 within the fixed block budget. A 128-bit
addition carries across the low/high 64-bit register boundary; Rust u128 rotate
and saturation fonts use the same register adapter and shared browser runtime.
No font enumerates full-program inputs/outputs. Wide multiplication and division
are covered separately by native differential tests; their denser circuits can
approach resource limits, especially overflow products.
The loop circuit supports different runtime iteration counts up to its block
budget. Its size includes all bounded stages, even for short invocations.

The [JSON report](latest.json) contains inputs, checked results, detailed
packing metrics and complete-invocation timing (encoding + shaping + decoding).
The [glyph trace](max-trace.json) contains the complete uninitialized input tape,
the actual HarfBuzz-substituted tape, decoded result and font digest.

Rebuild from the repository root, using the environment described in the
[compiler README](../readme.md):

```sh
python languages/llvm/build_examples.py --iterations 20
```

The XML report records the LLVM Python test suite. Font/manifest reproduction
is tested byte-for-byte, separately from these variable timing measurements.

The [validation report](validation.json) records 947 passing LLVM Python tests,
71 LLVM browser tests and 328 current shared/Verilog regression tests
(216 skipped). These include native Clang/Rust callback programs through both
text and bitcode, copied/mutable function tables, guarded side effects, indirect
recursion, constructor priorities checked against a native linked library,
startup sections and explicit invalid-target/resource diagnostics. All prior
arithmetic, saturation, memory and pointer checks remain in the full run.
Alias checks add native shared identity, interior offsets, cyclic relocations,
constructor aliases and Rust `-O1`/`-O2` `.ll`/`.bc` differential tests.
Aggregate ABI checks cover native Clang/Rust struct and callback returns,
flattened byval inputs, hidden-copy lifetime/provenance/poison, guarded invalid
buffers, signature compatibility and bounded memory. Repeated builds/failures
exercise deterministic named types and ordered LLVM context cleanup. The full
run includes byte-for-byte reproduction of all seventy-one fonts.
Validation also covers array lengths beyond 32 bits, aggregate limits before
expansion, keyword-like byte strings and quoted LLVM identifiers, iterative
lifetime-root discovery, failed verification cleanup, and identical builds
under different Python hash seeds.
Numbered-symbol regressions cover globals, direct/indirect calls, aliases,
constructors, quoted numeric names and interleaved definitions. Store-span
regressions cover over-aligned integers/pointers, aggregate ABI alignment and
field stride, poisoned padding, and full-size global copies. Custom layouts are
normalized by LLVM before host-native execution, after checking that no
layout-dependent memory instructions or calls remain. Existing demo font bytes
and metrics are unchanged by these correctness fixes.
Startup regressions compare quoted-name initializer sections against a native
linked loader. Boundary checks cover UTF-8 source sizes, bounded file reads and
scalar/flattened-byval input capacity; unsupported Mach-O startup type flags
produce explicit diagnostics.
Bit-operation coverage adds exhaustive i8 reversal and i16 byte swapping,
all ten same-sign comparisons against native LLVM, guarded assumptions across
calls and branches, and branch-prediction intrinsics with constant probability
validation. Clang (optimized and with LLVM passes disabled) and Rust examples
are tested as both text IR and bitcode against native shared libraries.
The six added fonts execute in browser HarfBuzz; both runtime selection paths
and the assumption examples' invalid-input diagnostics are checked.
Load-contract coverage adds 88 tests for range unions on loads and direct/
indirect call results, pointer load metadata, supported assume bundles,
compile-time rejection, and Clang/Rust native differential execution through
text and bitcode. Cross-function metadata numbering is checked against native
LLVM for both range and callee constraints, with optimization on and off.
All seventy-one demo fonts also run in the independent browser HarfBuzz build.
Dynamic-stack coverage adds 51 tests for variable-count and non-entry
allocations, logical extents, aggregate/pointer copies, nested and selected
restore tokens, bounded loops, resource limits and explicit unsupported cases.
Clang C99 VLA text and bitcode at -O0/-O1 are compared with native libraries.
Browser checks exercise multiple array sizes, zero-size access failures and
allocation-cap diagnostics without recompiling the font.
Object-size and fortified-memory coverage adds 147 tests for static and
runtime sizes, selected-object min/max bounds, null/unknown/negative offsets,
precision budgets, dead-object queries, native checked copies/moves/fills,
overflow/overlap/poison diagnostics, and supported declarations. Clang -O0/-O1
text and bitcode are compared with native libraries. The custom-body reference
uses native code-generation opt=0 to retain the explicit call instead of LLVM's
optimized library-name rewriting. Four new browser fonts include dynamic size
queries and checked-call overflow diagnostics.
Integer-width coverage adds 162 tests for odd-width arithmetic/shifts,
all comparisons, widening/narrowing conversions, funnel shifts modulo the actual
width, bit counts/reversal, byte swaps and overflow/saturation through i128.
Wide arithmetic, including multiply/divide, is compared with Clang-linked native
LLVM wrappers; C/Rust u128 and Clang i33 programs are tested as text and bitcode
against native libraries. Exhaustive i3 checks and no-wrap/exact flags cover
poison and division faults. Aggregate memory, byval/sret register splitting and
range promises are included. LLVM optimization passes also run successfully on
wide addition, rotation and optimized summation from bitcode. Five new browser
fonts verify multiple inputs and carries across 64-bit register boundaries.
Review regressions add 64 cases for i65/i128 GEP indices and assumption-bundle
sizes, through text and bitcode. GEPs check signed/unsigned index truncation
before scaling, including zero-sized elements and products that would wrap to
zero at 128 bits. Defined inputs match native execution; poison cases check
HarfBuzz diagnostics. Dereferenceability bundle sizes above 64 bits of value
are rejected before optional LLVM optimization, while representable sizes in
wider operand types retain native results and runtime bounds checks.
The earlier full shared/Verilog/WebAssembly, browser and
fontbuild results are retained separately. The shared executable backend is
unchanged.
