# Font size audit

Audit date: **2026-11-04**, fifth review. Checked all **43 projects and 277 tracked font files** individually, including seven supporting fonts. **Gardner and its research variant are excluded and untouched.**

This round saves another **47,900 bytes across 5 fonts**, reducing standalone storage from **104,757,884 to 104,709,984 bytes**. No font grew. The five current reviews save **801,148 bytes** relative to rebased commit `82d3ae9`. Embedded ODT/ZIP copies are excluded. All seven supporting fonts remain unchanged.

## Changes and validation

Static and dynamic Enigma, dynamic Vigenere and Dynamic Snake now compare optional native layout packing after the existing pure-Python pass. Their full source rebuilds retain every computational rule, lookup index, glyph ID, metric, outline and input limit. Native storage may promote a lookup to an extension wrapper; unwrapping only those address wrappers leaves the complete logical GSUB data identical. Missing native support, solver failures and timeouts retain the existing encoding, with the same twofold sanitizer-work ceiling.

First Words also compares standard Brotli font mode with a 24-bit window and a 1 MiB input block limit. Its smaller WOFF2 stream decodes to exactly the same bytes and retains the identical table directory. The TTF remains unchanged. Its metadata and download ZIP, plus the four changed ODT specimens, are synchronized.

- All five affected source builds verified. First Words TTF and compressed WOFF2 reproduce byte-for-byte; decoder and Snake candidate GSUB bytes match their source builds exactly.
- All 49 decoder regressions (1,272 subtests), four Snake regressions (688 subtests), Snake browser controls, 11 First Words font regressions and extended webfont reproduction passed. Input limits, rotor turnover, runtime keys, disabled ligatures, all 49 board sizes, colour art and fallback text remain covered.
- All 33 focused storage checks passed. Chrome 156.0.8078.80 matched 38 old/new renders pixel-for-pixel, including their advances.
- All 277 final hashes/glyph counts, 273 SFNT checksums, 233 font-hash manifests, 20 ODT specimens and two ZIPs passed integrity checks. Changed embedded fonts and every First Words bundle member match the current outputs.
- Larger estimated sharing windows were reviewed for each font and attempted on eligible layouts, with every emitted Offset16 checked. The only smaller candidate was superseded by the selected Dynamic Snake encoding. Twelve further standard Brotli settings were trialled per webfont; other font bytes remain unchanged.

## Inventory and history

Cumulative standalone storage is **104,709,984 bytes**, down **88,193,128 bytes** from the expanded **192,903,112-byte** baseline. The first 12 rounds used the former 108-font inventory; round 13 added 169 LLVM fonts at their 16,305,960-byte baseline.

| Round | Change | Saved (bytes) |
| ---: | --- | ---: |
| 1 | Initial language block sharing | 38,479,448 |
| 2 | Project-by-project glyph and format packing | 6,111,936 |
| 3 | Distinct-block windows, layout selection, shared write coverage and positioned poem components | 26,087,092 |
| 4 | Exact unhinted contour runs and COLRv1 layer reuse | 3,020,652 |
| 5 | Sparse wildcard classes, compact class definitions and shared singleton truth rules | 12,512,096 |
| 6 | Bounded pure-Python sharing between extension-subtable trees | 713,368 |
| 7 | WOFF2 Brotli stream selection without changing decoded data | 13,652 |
| 8 | Refine repeated contour runs inside existing outline helpers | 242,848 |
| 9 | Reuse duplicate outline bodies and component pairs exposed by contour factoring | 5,924 |
| 10 | Project-by-project review; profitable contour runs used twice | 77,220 |
| 11 | Costed eight-use component sharing after the contour passes | 83,520 |
| 12 | Top-level component-run sharing in Poem Oracle TTF | 44,224 |
| 13 | Project-by-project bounded extension sharing, including newly added LLVM fonts | 90,548 |
| 14 | Compare bounded extension windows and standard Brotli webfont settings | 32,364 |
| 15 | Preserve original layout headers while sharing extension payloads | 413,520 |
| 16 | Optional isolated native layout repacking for LLVM and WebAssembly | 216,816 |
| 17 | Native decoder/Snake layout packing and First Words webfont block selection | 47,900 |

## Projects, reviewed one by one

| Project | Files | Review before | Review after | Saved this pass | Result |
| --- | ---: | ---: | ---: | ---: | --- |
| [decoders/arabizi](decoders/arabizi/) | 1 | 362,772 | 362,772 | 0 | Reviewed; unchanged |
| [decoders/enigma-dynamic](decoders/enigma-dynamic/) | 1 | 804,608 | 802,320 | 2,288 | Passed; rebuilt and checked |
| [decoders/enigma-static](decoders/enigma-static/) | 1 | 1,332,148 | 1,330,988 | 1,160 | Passed; rebuilt and checked |
| [decoders/lorenz-static](decoders/lorenz-static/) | 1 | 789,732 | 789,732 | 0 | Reviewed; unchanged |
| [decoders/morse](decoders/morse/) | 1 | 466,396 | 466,396 | 0 | Reviewed; unchanged |
| [decoders/playfair-static](decoders/playfair-static/) | 1 | 531,604 | 531,604 | 0 | Reviewed; unchanged |
| [decoders/vigenere-dynamic](decoders/vigenere-dynamic/) | 1 | 642,216 | 613,832 | 28,384 | Passed; rebuilt and checked |
| [decoders/vigenere-static](decoders/vigenere-static/) | 1 | 536,396 | 536,396 | 0 | Reviewed; unchanged |
| [formatters/json](formatters/json/) | 1 | 1,202,772 | 1,202,772 | 0 | Reviewed; unchanged |
| [formatters/markdown](formatters/markdown/) | 1 | 663,408 | 663,408 | 0 | Reviewed; unchanged |
| [games/achi](games/achi/) | 1 | 361,576 | 361,576 | 0 | Reviewed; unchanged |
| [games/backgammon](games/backgammon/) | 1 | 777,252 | 777,252 | 0 | Reviewed; unchanged |
| [games/chomp](games/chomp/) | 1 | 95,496 | 95,496 | 0 | Reviewed; unchanged |
| [games/connect-four](games/connect-four/) | 2 | 5,945,164 | 5,945,164 | 0 | Reviewed; unchanged |
| [games/cram](games/cram/) | 1 | 84,260 | 84,260 | 0 | Reviewed; unchanged |
| [games/dodgem](games/dodgem/) | 1 | 293,572 | 293,572 | 0 | Reviewed; unchanged |
| [games/domineering](games/domineering/) | 1 | 167,876 | 167,876 | 0 | Reviewed; unchanged |
| [games/dots-and-boxes](games/dots-and-boxes/) | 1 | 378,348 | 378,348 | 0 | Reviewed; unchanged |
| [games/hexapawn](games/hexapawn/) | 1 | 124,208 | 124,208 | 0 | Reviewed; unchanged |
| [games/kayles](games/kayles/) | 1 | 464,356 | 464,356 | 0 | Reviewed; unchanged |
| [games/mu-torere](games/mu-torere/) | 1 | 460,588 | 460,588 | 0 | Reviewed; unchanged |
| [games/nim](games/nim/) | 1 | 200,708 | 200,708 | 0 | Reviewed; unchanged |
| [games/notakto](games/notakto/) | 1 | 196,676 | 196,676 | 0 | Reviewed; unchanged |
| [games/sim](games/sim/) | 1 | 4,673,932 | 4,673,932 | 0 | Reviewed; unchanged |
| [games/snake-dynamic](games/snake-dynamic/) | 1 | 216,432 | 201,256 | 15,176 | Passed; rebuilt and checked |
| [games/snake-fixed](games/snake-fixed/) | 1 | 176,064 | 176,064 | 0 | Reviewed; unchanged |
| [games/text-adventure](games/text-adventure/) | 1 | 443,732 | 443,732 | 0 | Reviewed; unchanged |
| [games/tic-tac-toe](games/tic-tac-toe/) | 1 | 139,992 | 139,992 | 0 | Reviewed; unchanged |
| [games/wythoff](games/wythoff/) | 1 | 273,132 | 273,132 | 0 | Reviewed; unchanged |
| [graphics/first-words](graphics/first-words/) | 2 | 2,054,048 | 2,053,156 | 892 | Passed; rebuilt and checked |
| [graphics/heraldry](graphics/heraldry/) | 2 | 784,036 | 784,036 | 0 | Reviewed; unchanged |
| [graphics/pbm](graphics/pbm/) | 1 | 2,604,848 | 2,604,848 | 0 | Reviewed; unchanged |
| [graphics/pgm](graphics/pgm/) | 1 | 2,664,752 | 2,664,752 | 0 | Reviewed; unchanged |
| [graphics/ppm](graphics/ppm/) | 1 | 2,643,020 | 2,643,020 | 0 | Reviewed; unchanged |
| [graphics/smiles](graphics/smiles/) | 1 | 6,065,592 | 6,065,592 | 0 | Reviewed; unchanged |
| [graphics/turtle](graphics/turtle/) | 1 | 2,198,656 | 2,198,656 | 0 | Reviewed; unchanged |
| [languages/llvm](languages/llvm/) | 169 | 16,191,316 | 16,191,316 | 0 | Reviewed; unchanged |
| [languages/mini-basic](languages/mini-basic/) | 1 | 3,569,260 | 3,569,260 | 0 | Reviewed; unchanged |
| [languages/ski](languages/ski/) | 2 | 870,596 | 870,596 | 0 | Reviewed; unchanged |
| [languages/verilog](languages/verilog/) | 13 | 203,216 | 203,216 | 0 | Reviewed; unchanged |
| [languages/wasm](languages/wasm/) | 43 | 28,599,876 | 28,599,876 | 0 | Reviewed; unchanged |
| [literature/poem-oracle](literature/poem-oracle/) | 2 | 9,119,344 | 9,119,344 | 0 | Reviewed; unchanged |
| [validators/multi-format](validators/multi-format/) | 1 | 1,949,264 | 1,949,264 | 0 | Reviewed; unchanged |

## Individual fonts

| Font | Review before | Review after | Saved this pass |
| --- | ---: | ---: | ---: |
| `decoders/arabizi/arabizi-font.ttf` | 362,772 | 362,772 | 0 |
| `decoders/arabizi/fonts/NotoNaskhArabic.ttf` | 307,592 | 307,592 | 0 |
| `decoders/enigma-dynamic/enigma-dynamic-font.ttf` | 804,608 | 802,320 | 2,288 |
| `decoders/enigma-static/enigma-static-font.ttf` | 1,332,148 | 1,330,988 | 1,160 |
| `decoders/lorenz-static/lorenz-static-font.ttf` | 789,732 | 789,732 | 0 |
| `decoders/morse/morse-font.ttf` | 466,396 | 466,396 | 0 |
| `decoders/playfair-static/playfair-static-font.ttf` | 531,604 | 531,604 | 0 |
| `decoders/shared/fonts/roboto-2/Roboto-Bold.ttf` | 514,260 | 514,260 | 0 |
| `decoders/shared/fonts/roboto-2/Roboto-BoldItalic.ttf` | 532,860 | 532,860 | 0 |
| `decoders/shared/fonts/roboto-2/Roboto-Italic.ttf` | 533,388 | 533,388 | 0 |
| `decoders/shared/fonts/roboto-2/Roboto-Regular.ttf` | 515,100 | 515,100 | 0 |
| `decoders/vigenere-dynamic/vigenere-dynamic-font.ttf` | 642,216 | 613,832 | 28,384 |
| `decoders/vigenere-static/vigenere-static-font.ttf` | 536,396 | 536,396 | 0 |
| `formatters/json/json-font.ttf` | 1,202,772 | 1,202,772 | 0 |
| `formatters/markdown/markdown-font.ttf` | 663,408 | 663,408 | 0 |
| `games/achi/achi-font.ttf` | 361,576 | 361,576 | 0 |
| `games/backgammon/backgammon-font.ttf` | 777,252 | 777,252 | 0 |
| `games/chomp/chomp-font.ttf` | 95,496 | 95,496 | 0 |
| `games/connect-four/connect-four-font.ttf` | 4,642,136 | 4,642,136 | 0 |
| `games/connect-four/connect-four-font.woff2` | 1,303,028 | 1,303,028 | 0 |
| `games/cram/cram-font.ttf` | 84,260 | 84,260 | 0 |
| `games/dodgem/dodgem-font.ttf` | 293,572 | 293,572 | 0 |
| `games/domineering/domineering-font.ttf` | 167,876 | 167,876 | 0 |
| `games/dots-and-boxes/dots-and-boxes-font.ttf` | 378,348 | 378,348 | 0 |
| `games/hexapawn/hexapawn-font.ttf` | 124,208 | 124,208 | 0 |
| `games/kayles/kayles-font.ttf` | 464,356 | 464,356 | 0 |
| `games/mu-torere/mu-torere-font.ttf` | 460,588 | 460,588 | 0 |
| `games/nim/nim-font.ttf` | 200,708 | 200,708 | 0 |
| `games/notakto/notakto-font.ttf` | 196,676 | 196,676 | 0 |
| `games/shared/fonts/game-sans/GameSans-Bold.ttf` | 15,872 | 15,872 | 0 |
| `games/shared/fonts/game-sans/GameSans-Regular.ttf` | 15,572 | 15,572 | 0 |
| `games/sim/sim-font.ttf` | 4,673,932 | 4,673,932 | 0 |
| `games/snake-dynamic/snake-dynamic-font.ttf` | 216,432 | 201,256 | 15,176 |
| `games/snake-fixed/snake-fixed-font.ttf` | 176,064 | 176,064 | 0 |
| `games/text-adventure/text-adventure-font.ttf` | 443,732 | 443,732 | 0 |
| `games/tic-tac-toe/tic-tac-toe-font.ttf` | 139,992 | 139,992 | 0 |
| `games/wythoff/wythoff-font.ttf` | 273,132 | 273,132 | 0 |
| `graphics/first-words/first-words-font.ttf` | 1,587,588 | 1,587,588 | 0 |
| `graphics/first-words/first-words-font.woff2` | 466,460 | 465,568 | 892 |
| `graphics/heraldry/heraldry-font.ttf` | 601,576 | 601,576 | 0 |
| `graphics/heraldry/heraldry-font.woff2` | 182,460 | 182,460 | 0 |
| `graphics/pbm/pbm-font.ttf` | 2,604,848 | 2,604,848 | 0 |
| `graphics/pgm/pgm-font.ttf` | 2,664,752 | 2,664,752 | 0 |
| `graphics/ppm/ppm-font.ttf` | 2,643,020 | 2,643,020 | 0 |
| `graphics/smiles/smiles-font.ttf` | 6,065,592 | 6,065,592 | 0 |
| `graphics/turtle/turtle-font.ttf` | 2,198,656 | 2,198,656 | 0 |
| `languages/llvm/fonts/alias_table.ttf` | 44,612 | 44,612 | 0 |
| `languages/llvm/fonts/atomic_dispatch.ttf` | 46,504 | 46,504 | 0 |
| `languages/llvm/fonts/clang_aligned_contract.ttf` | 10,644 | 10,644 | 0 |
| `languages/llvm/fonts/clang_assumed_bits.ttf` | 12,124 | 12,124 | 0 |
| `languages/llvm/fonts/clang_atomic_compare.ttf` | 26,588 | 26,588 | 0 |
| `languages/llvm/fonts/clang_atomic_retry.ttf` | 14,804 | 14,804 | 0 |
| `languages/llvm/fonts/clang_atomic_sequence.ttf` | 24,308 | 24,308 | 0 |
| `languages/llvm/fonts/clang_bit33.ttf` | 147,456 | 147,456 | 0 |
| `languages/llvm/fonts/clang_bool_contract.ttf` | 22,028 | 22,028 | 0 |
| `languages/llvm/fonts/clang_byte_bounded_length.ttf` | 71,568 | 71,568 | 0 |
| `languages/llvm/fonts/clang_byte_find.ttf` | 119,076 | 119,076 | 0 |
| `languages/llvm/fonts/clang_byte_length.ttf` | 24,408 | 24,408 | 0 |
| `languages/llvm/fonts/clang_byte_order.ttf` | 135,080 | 135,080 | 0 |
| `languages/llvm/fonts/clang_byval.ttf` | 46,808 | 46,808 | 0 |
| `languages/llvm/fonts/clang_byval_calls.ttf` | 83,884 | 83,884 | 0 |
| `languages/llvm/fonts/clang_checked_add.ttf` | 17,608 | 17,608 | 0 |
| `languages/llvm/fonts/clang_checked_call.ttf` | 69,440 | 69,440 | 0 |
| `languages/llvm/fonts/clang_checked_copy.ttf` | 42,940 | 42,940 | 0 |
| `languages/llvm/fonts/clang_checked_move.ttf` | 85,208 | 85,208 | 0 |
| `languages/llvm/fonts/clang_checked_mul.ttf` | 522,980 | 522,980 | 0 |
| `languages/llvm/fonts/clang_checked_set.ttf` | 46,664 | 46,664 | 0 |
| `languages/llvm/fonts/clang_constructors.ttf` | 12,844 | 12,844 | 0 |
| `languages/llvm/fonts/clang_copied.ttf` | 61,772 | 61,772 | 0 |
| `languages/llvm/fonts/clang_copied_dispatch.ttf` | 102,500 | 102,500 | 0 |
| `languages/llvm/fonts/clang_ctor_callback.ttf` | 12,408 | 12,408 | 0 |
| `languages/llvm/fonts/clang_dispatch.ttf` | 105,696 | 105,696 | 0 |
| `languages/llvm/fonts/clang_dispatch_twice.ttf` | 200,520 | 200,520 | 0 |
| `languages/llvm/fonts/clang_dynamic_objectsize.ttf` | 9,792 | 9,792 | 0 |
| `languages/llvm/fonts/clang_fixed_div.ttf` | 121,964 | 121,964 | 0 |
| `languages/llvm/fonts/clang_fixed_fraction_mul.ttf` | 32,960 | 32,960 | 0 |
| `languages/llvm/fonts/clang_fixed_mul.ttf` | 128,496 | 128,496 | 0 |
| `languages/llvm/fonts/clang_fixed_sat_div.ttf` | 124,808 | 124,808 | 0 |
| `languages/llvm/fonts/clang_fixed_sat_mul.ttf` | 131,620 | 131,620 | 0 |
| `languages/llvm/fonts/clang_fixed_unsigned_fraction_mul.ttf` | 17,784 | 17,784 | 0 |
| `languages/llvm/fonts/clang_gather_sum.ttf` | 198,672 | 198,672 | 0 |
| `languages/llvm/fonts/clang_global_calls.ttf` | 26,376 | 26,376 | 0 |
| `languages/llvm/fonts/clang_guarded_mix.ttf` | 31,592 | 31,592 | 0 |
| `languages/llvm/fonts/clang_hinted_bits.ttf` | 22,620 | 22,620 | 0 |
| `languages/llvm/fonts/clang_indexed.ttf` | 82,656 | 82,656 | 0 |
| `languages/llvm/fonts/clang_library_copy.ttf` | 155,164 | 155,164 | 0 |
| `languages/llvm/fonts/clang_library_equal.ttf` | 174,756 | 174,756 | 0 |
| `languages/llvm/fonts/clang_library_fill.ttf` | 151,116 | 151,116 | 0 |
| `languages/llvm/fonts/clang_library_length.ttf` | 34,148 | 34,148 | 0 |
| `languages/llvm/fonts/clang_lookup.ttf` | 7,960 | 7,960 | 0 |
| `languages/llvm/fonts/clang_loop.ttf` | 107,156 | 107,156 | 0 |
| `languages/llvm/fonts/clang_masked_sum.ttf` | 99,252 | 99,252 | 0 |
| `languages/llvm/fonts/clang_max.ttf` | 38,936 | 38,936 | 0 |
| `languages/llvm/fonts/clang_mix.ttf` | 26,164 | 26,164 | 0 |
| `languages/llvm/fonts/clang_offset_contract.ttf` | 21,276 | 21,276 | 0 |
| `languages/llvm/fonts/clang_optimized_sum.ttf` | 192,940 | 192,940 | 0 |
| `languages/llvm/fonts/clang_pointer_copy.ttf` | 29,048 | 29,048 | 0 |
| `languages/llvm/fonts/clang_pointer_table.ttf` | 15,036 | 15,036 | 0 |
| `languages/llvm/fonts/clang_prefetched.ttf` | 49,668 | 49,668 | 0 |
| `languages/llvm/fonts/clang_sat_add.ttf` | 19,944 | 19,944 | 0 |
| `languages/llvm/fonts/clang_sat_sub.ttf` | 21,224 | 21,224 | 0 |
| `languages/llvm/fonts/clang_shape_mix.ttf` | 77,964 | 77,964 | 0 |
| `languages/llvm/fonts/clang_string_order.ttf` | 80,940 | 80,940 | 0 |
| `languages/llvm/fonts/clang_swap64.ttf` | 11,052 | 11,052 | 0 |
| `languages/llvm/fonts/clang_triple.ttf` | 66,496 | 66,496 | 0 |
| `languages/llvm/fonts/clang_triple_callback.ttf` | 150,928 | 150,928 | 0 |
| `languages/llvm/fonts/clang_triple_calls.ttf` | 83,776 | 83,776 | 0 |
| `languages/llvm/fonts/clang_ubsan_shift.ttf` | 83,708 | 83,708 | 0 |
| `languages/llvm/fonts/clang_ubsan_sum.ttf` | 20,620 | 20,620 | 0 |
| `languages/llvm/fonts/clang_vector_loop.ttf` | 48,100 | 48,100 | 0 |
| `languages/llvm/fonts/clang_vector_mix.ttf` | 74,076 | 74,076 | 0 |
| `languages/llvm/fonts/clang_vector_reduce.ttf` | 30,768 | 30,768 | 0 |
| `languages/llvm/fonts/clang_vla.ttf` | 20,564 | 20,564 | 0 |
| `languages/llvm/fonts/clang_vla_scoped.ttf` | 74,812 | 74,812 | 0 |
| `languages/llvm/fonts/clang_vp_choose.ttf` | 63,544 | 63,544 | 0 |
| `languages/llvm/fonts/clang_vp_divsum.ttf` | 483,692 | 483,692 | 0 |
| `languages/llvm/fonts/clang_vp_dot.ttf` | 368,720 | 368,720 | 0 |
| `languages/llvm/fonts/clang_vp_mem_call.ttf` | 151,692 | 151,692 | 0 |
| `languages/llvm/fonts/clang_vp_mem_scatter.ttf` | 248,732 | 248,732 | 0 |
| `languages/llvm/fonts/clang_vp_mem_tail.ttf` | 88,532 | 88,532 | 0 |
| `languages/llvm/fonts/clang_wide_add.ttf` | 52,788 | 52,788 | 0 |
| `languages/llvm/fonts/compressed_call.ttf` | 97,532 | 97,532 | 0 |
| `languages/llvm/fonts/cpp_guarded_constructor.ttf` | 13,484 | 13,484 | 0 |
| `languages/llvm/fonts/cpp_guarded_dispatch.ttf` | 56,752 | 56,752 | 0 |
| `languages/llvm/fonts/cpp_inline_constructor.ttf` | 13,048 | 13,048 | 0 |
| `languages/llvm/fonts/cpp_local_conditional.ttf` | 398,328 | 398,328 | 0 |
| `languages/llvm/fonts/cpp_local_counts.ttf` | 6,504 | 6,504 | 0 |
| `languages/llvm/fonts/cpp_local_nested.ttf` | 29,896 | 29,896 | 0 |
| `languages/llvm/fonts/cpp_local_once.ttf` | 23,344 | 23,344 | 0 |
| `languages/llvm/fonts/cpp_template_dispatch.ttf` | 56,344 | 56,344 | 0 |
| `languages/llvm/fonts/cpp_template_max.ttf` | 48,976 | 48,976 | 0 |
| `languages/llvm/fonts/cpp_template_state.ttf` | 12,844 | 12,844 | 0 |
| `languages/llvm/fonts/cpp_virtual_dispatch.ttf` | 57,452 | 57,452 | 0 |
| `languages/llvm/fonts/cpp_virtual_reconstruct.ttf` | 27,704 | 27,704 | 0 |
| `languages/llvm/fonts/dynamic_stack.ttf` | 93,628 | 93,628 | 0 |
| `languages/llvm/fonts/expanded_word.ttf` | 33,384 | 33,384 | 0 |
| `languages/llvm/fonts/fixed_vector.ttf` | 69,040 | 69,040 | 0 |
| `languages/llvm/fonts/fixed_wide_div.ttf` | 307,852 | 307,852 | 0 |
| `languages/llvm/fonts/gather_values.ttf` | 142,524 | 142,524 | 0 |
| `languages/llvm/fonts/gathered_call.ttf` | 117,768 | 117,768 | 0 |
| `languages/llvm/fonts/guard_retry.ttf` | 52,012 | 52,012 | 0 |
| `languages/llvm/fonts/loop.ttf` | 267,636 | 267,636 | 0 |
| `languages/llvm/fonts/masked_tail.ttf` | 11,864 | 11,864 | 0 |
| `languages/llvm/fonts/max.ttf` | 17,972 | 17,972 | 0 |
| `languages/llvm/fonts/memory.ttf` | 62,916 | 62,916 | 0 |
| `languages/llvm/fonts/odr_alias_entry.ttf` | 12,988 | 12,988 | 0 |
| `languages/llvm/fonts/odr_dispatch.ttf` | 34,452 | 34,452 | 0 |
| `languages/llvm/fonts/packed_word.ttf` | 29,792 | 29,792 | 0 |
| `languages/llvm/fonts/range_guard.ttf` | 5,308 | 5,308 | 0 |
| `languages/llvm/fonts/rust_abort_guard.ttf` | 37,152 | 37,152 | 0 |
| `languages/llvm/fonts/rust_active_tail.ttf` | 817,204 | 817,204 | 0 |
| `languages/llvm/fonts/rust_alias_entry.ttf` | 12,988 | 12,988 | 0 |
| `languages/llvm/fonts/rust_aliases.ttf` | 35,548 | 35,548 | 0 |
| `languages/llvm/fonts/rust_assumed_bits.ttf` | 12,016 | 12,016 | 0 |
| `languages/llvm/fonts/rust_atomic_compare.ttf` | 26,588 | 26,588 | 0 |
| `languages/llvm/fonts/rust_atomic_retry.ttf` | 14,804 | 14,804 | 0 |
| `languages/llvm/fonts/rust_atomic_sequence.ttf` | 24,308 | 24,308 | 0 |
| `languages/llvm/fonts/rust_bool_contract.ttf` | 22,028 | 22,028 | 0 |
| `languages/llvm/fonts/rust_byte_equal.ttf` | 125,280 | 125,280 | 0 |
| `languages/llvm/fonts/rust_byte_find.ttf` | 629,060 | 629,060 | 0 |
| `languages/llvm/fonts/rust_byte_order.ttf` | 137,520 | 137,520 | 0 |
| `languages/llvm/fonts/rust_checked_add.ttf` | 17,608 | 17,608 | 0 |
| `languages/llvm/fonts/rust_checked_call.ttf` | 72,148 | 72,148 | 0 |
| `languages/llvm/fonts/rust_checked_mul.ttf` | 522,980 | 522,980 | 0 |
| `languages/llvm/fonts/rust_compressed_call.ttf` | 463,108 | 463,108 | 0 |
| `languages/llvm/fonts/rust_copied_dispatch.ttf` | 78,636 | 78,636 | 0 |
| `languages/llvm/fonts/rust_ctor_callback.ttf` | 12,460 | 12,460 | 0 |
| `languages/llvm/fonts/rust_dispatch.ttf` | 105,932 | 105,932 | 0 |
| `languages/llvm/fonts/rust_dispatch_twice.ttf` | 200,736 | 200,736 | 0 |
| `languages/llvm/fonts/rust_expanded_word.ttf` | 112,928 | 112,928 | 0 |
| `languages/llvm/fonts/rust_gathered_call.ttf` | 103,392 | 103,392 | 0 |
| `languages/llvm/fonts/rust_global_calls.ttf` | 26,376 | 26,376 | 0 |
| `languages/llvm/fonts/rust_hinted_bits.ttf` | 10,248 | 10,248 | 0 |
| `languages/llvm/fonts/rust_library_copy.ttf` | 164,556 | 164,556 | 0 |
| `languages/llvm/fonts/rust_library_equal.ttf` | 182,008 | 182,008 | 0 |
| `languages/llvm/fonts/rust_library_fill.ttf` | 147,076 | 147,076 | 0 |
| `languages/llvm/fonts/rust_library_length.ttf` | 35,360 | 35,360 | 0 |
| `languages/llvm/fonts/rust_lookup.ttf` | 7,960 | 7,960 | 0 |
| `languages/llvm/fonts/rust_max.ttf` | 18,240 | 18,240 | 0 |
| `languages/llvm/fonts/rust_merged_aliases.ttf` | 13,912 | 13,912 | 0 |
| `languages/llvm/fonts/rust_mix.ttf` | 36,916 | 36,916 | 0 |
| `languages/llvm/fonts/rust_packed_word.ttf` | 116,076 | 116,076 | 0 |
| `languages/llvm/fonts/rust_pointer_copy.ttf` | 30,988 | 30,988 | 0 |
| `languages/llvm/fonts/rust_pointer_table.ttf` | 26,252 | 26,252 | 0 |
| `languages/llvm/fonts/rust_reference_contract.ttf` | 20,296 | 20,296 | 0 |
| `languages/llvm/fonts/rust_reverse32.ttf` | 6,348 | 6,348 | 0 |
| `languages/llvm/fonts/rust_sat_add.ttf` | 19,944 | 19,944 | 0 |
| `languages/llvm/fonts/rust_sat_sub.ttf` | 21,224 | 21,224 | 0 |
| `languages/llvm/fonts/rust_shape_mix.ttf` | 63,892 | 63,892 | 0 |
| `languages/llvm/fonts/rust_triple.ttf` | 66,496 | 66,496 | 0 |
| `languages/llvm/fonts/rust_triple_callback.ttf` | 151,976 | 151,976 | 0 |
| `languages/llvm/fonts/rust_triple_calls.ttf` | 83,776 | 83,776 | 0 |
| `languages/llvm/fonts/rust_vector_map.ttf` | 85,804 | 85,804 | 0 |
| `languages/llvm/fonts/rust_vector_sum.ttf` | 66,836 | 66,836 | 0 |
| `languages/llvm/fonts/rust_vp_choose.ttf` | 66,824 | 66,824 | 0 |
| `languages/llvm/fonts/rust_vp_divsum.ttf` | 574,184 | 574,184 | 0 |
| `languages/llvm/fonts/rust_vp_dot.ttf` | 170,452 | 170,452 | 0 |
| `languages/llvm/fonts/rust_vp_mem_call.ttf` | 154,036 | 154,036 | 0 |
| `languages/llvm/fonts/rust_vp_mem_scatter.ttf` | 189,972 | 189,972 | 0 |
| `languages/llvm/fonts/rust_vp_mem_tail.ttf` | 69,280 | 69,280 | 0 |
| `languages/llvm/fonts/rust_wide_rotate.ttf` | 167,032 | 167,032 | 0 |
| `languages/llvm/fonts/rust_wide_saturate.ttf` | 72,968 | 72,968 | 0 |
| `languages/llvm/fonts/rust_window_checksum.ttf` | 15,344 | 15,344 | 0 |
| `languages/llvm/fonts/scatter_values.ttf` | 125,548 | 125,548 | 0 |
| `languages/llvm/fonts/vector_active_tail.ttf` | 187,696 | 187,696 | 0 |
| `languages/llvm/fonts/vector_compress.ttf` | 28,024 | 28,024 | 0 |
| `languages/llvm/fonts/vector_lane.ttf` | 12,700 | 12,700 | 0 |
| `languages/llvm/fonts/vector_shuffle.ttf` | 11,784 | 11,784 | 0 |
| `languages/llvm/fonts/vector_window_checksum.ttf` | 15,224 | 15,224 | 0 |
| `languages/llvm/fonts/vp_choose.ttf` | 67,588 | 67,588 | 0 |
| `languages/llvm/fonts/vp_divsum.ttf` | 172,904 | 172,904 | 0 |
| `languages/llvm/fonts/vp_dot.ttf` | 195,276 | 195,276 | 0 |
| `languages/llvm/fonts/vp_mem_call.ttf` | 169,960 | 169,960 | 0 |
| `languages/llvm/fonts/vp_mem_scatter.ttf` | 90,148 | 90,148 | 0 |
| `languages/llvm/fonts/vp_mem_tail.ttf` | 80,940 | 80,940 | 0 |
| `languages/mini-basic/mini-basic-font.ttf` | 3,569,260 | 3,569,260 | 0 |
| `languages/ski/ski-font.ttf` | 603,584 | 603,584 | 0 |
| `languages/ski/ski.ttf` | 267,012 | 267,012 | 0 |
| `languages/verilog/playground/assets/adder.ttf` | 5,092 | 5,092 | 0 |
| `languages/verilog/playground/assets/alu.ttf` | 25,640 | 25,640 | 0 |
| `languages/verilog/playground/assets/array_lookup.ttf` | 16,204 | 16,204 | 0 |
| `languages/verilog/playground/assets/bit_routes.ttf` | 7,068 | 7,068 | 0 |
| `languages/verilog/playground/assets/division.ttf` | 40,280 | 40,280 | 0 |
| `languages/verilog/playground/assets/dynamic_routes.ttf` | 18,928 | 18,928 | 0 |
| `languages/verilog/playground/assets/generated_xor.ttf` | 4,040 | 4,040 | 0 |
| `languages/verilog/playground/assets/hierarchical_adder.ttf` | 6,020 | 6,020 | 0 |
| `languages/verilog/playground/assets/multiplier.ttf` | 6,648 | 6,648 | 0 |
| `languages/verilog/playground/assets/parameter_adder.ttf` | 7,424 | 7,424 | 0 |
| `languages/verilog/playground/assets/population_count.ttf` | 6,492 | 6,492 | 0 |
| `languages/verilog/playground/assets/procedural_alu.ttf` | 15,292 | 15,292 | 0 |
| `languages/verilog/playground/assets/signed_math.ttf` | 44,088 | 44,088 | 0 |
| `languages/wasm/playground/assets/add.ttf` | 14,548 | 14,548 | 0 |
| `languages/wasm/playground/assets/branch.ttf` | 32,824 | 32,824 | 0 |
| `languages/wasm/playground/assets/bulk_memory.ttf` | 160,384 | 160,384 | 0 |
| `languages/wasm/playground/assets/c-array.ttf` | 129,312 | 129,312 | 0 |
| `languages/wasm/playground/assets/c-callbacks.ttf` | 861,968 | 861,968 | 0 |
| `languages/wasm/playground/assets/c-mix32.ttf` | 49,528 | 49,528 | 0 |
| `languages/wasm/playground/assets/c-mix64.ttf` | 128,108 | 128,108 | 0 |
| `languages/wasm/playground/assets/c-packet.ttf` | 414,772 | 414,772 | 0 |
| `languages/wasm/playground/assets/c-sparse-array.ttf` | 185,672 | 185,672 | 0 |
| `languages/wasm/playground/assets/c-tail-callbacks.ttf` | 862,020 | 862,020 | 0 |
| `languages/wasm/playground/assets/compose.ttf` | 26,464 | 26,464 | 0 |
| `languages/wasm/playground/assets/compose64.ttf` | 51,264 | 51,264 | 0 |
| `languages/wasm/playground/assets/constant_layout.ttf` | 142,256 | 142,256 | 0 |
| `languages/wasm/playground/assets/count.ttf` | 95,036 | 95,036 | 0 |
| `languages/wasm/playground/assets/divide32.ttf` | 198,864 | 198,864 | 0 |
| `languages/wasm/playground/assets/divide64_constant.ttf` | 112,276 | 112,276 | 0 |
| `languages/wasm/playground/assets/divide64_dynamic.ttf` | 800,532 | 800,532 | 0 |
| `languages/wasm/playground/assets/divide64_dynamic_signed.ttf` | 951,320 | 951,320 | 0 |
| `languages/wasm/playground/assets/divide64_signed.ttf` | 164,512 | 164,512 | 0 |
| `languages/wasm/playground/assets/division_loop64.ttf` | 1,039,904 | 1,039,904 | 0 |
| `languages/wasm/playground/assets/divmul64.ttf` | 1,816,168 | 1,816,168 | 0 |
| `languages/wasm/playground/assets/divmulcount64.ttf` | 2,169,544 | 2,169,544 | 0 |
| `languages/wasm/playground/assets/expensive64.ttf` | 1,572,480 | 1,572,480 | 0 |
| `languages/wasm/playground/assets/four_divs64.ttf` | 3,366,584 | 3,366,584 | 0 |
| `languages/wasm/playground/assets/indexed_memory.ttf` | 126,956 | 126,956 | 0 |
| `languages/wasm/playground/assets/indexed_words.ttf` | 1,064,692 | 1,064,692 | 0 |
| `languages/wasm/playground/assets/indirect64.ttf` | 1,264,916 | 1,264,916 | 0 |
| `languages/wasm/playground/assets/memory_grow.ttf` | 50,100 | 50,100 | 0 |
| `languages/wasm/playground/assets/memory_roundtrip.ttf` | 225,732 | 225,732 | 0 |
| `languages/wasm/playground/assets/multiple_tables.ttf` | 848,360 | 848,360 | 0 |
| `languages/wasm/playground/assets/multiply64.ttf` | 521,116 | 521,116 | 0 |
| `languages/wasm/playground/assets/mutable_dispatch.ttf` | 912,684 | 912,684 | 0 |
| `languages/wasm/playground/assets/nullable_callbacks.ttf` | 823,664 | 823,664 | 0 |
| `languages/wasm/playground/assets/passive_data.ttf` | 90,896 | 90,896 | 0 |
| `languages/wasm/playground/assets/recursive_sum.ttf` | 170,476 | 170,476 | 0 |
| `languages/wasm/playground/assets/reference_flow.ttf` | 915,296 | 915,296 | 0 |
| `languages/wasm/playground/assets/start_memory.ttf` | 66,424 | 66,424 | 0 |
| `languages/wasm/playground/assets/sum_loop.ttf` | 173,652 | 173,652 | 0 |
| `languages/wasm/playground/assets/tail_calls.ttf` | 1,046,544 | 1,046,544 | 0 |
| `languages/wasm/playground/assets/tail_reference64.ttf` | 1,045,296 | 1,045,296 | 0 |
| `languages/wasm/playground/assets/three_divs64.ttf` | 2,225,840 | 2,225,840 | 0 |
| `languages/wasm/playground/assets/typed_callbacks.ttf` | 842,400 | 842,400 | 0 |
| `languages/wasm/playground/assets/typed_dispatch.ttf` | 838,492 | 838,492 | 0 |
| `literature/poem-oracle/poem-oracle.ttf` | 7,594,764 | 7,594,764 | 0 |
| `literature/poem-oracle/poem-oracle.woff2` | 1,524,580 | 1,524,580 | 0 |
| `validators/multi-format/validator-font.ttf` | 1,949,264 | 1,949,264 | 0 |

Original baselines, per-project checks, trial results and SHA-256 hashes are retained in [font-size-audit.json](font-size-audit.json).
