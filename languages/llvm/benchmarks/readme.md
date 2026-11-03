# LLVM compiler measurements

Measured locally on 2026-11-03: macOS arm64, Python 3.12.16, LLVM 20.1.8,
HarfBuzz 15.0.0. Fonts use a 32-block execution budget and three call frames.
The two strict-vtable C++ fonts and the unoptimized Clang vector-structure
font use 128 global/frame allocation bytes; the other 166 fonts use 64 bytes.
Variable-count/non-entry allocations have
a 16-byte cap per event. There are at most 16 candidates per indirect
call and 32 module initializer entries. Shaping times are medians of 20 warmed invocations;
build times include parsing, lowering, serialization and manifest generation.
Timings are indicative and depend on the machine and concurrent work.

| Font | Bytes | Glyphs | Gates | Lookups | Build seconds | Shape ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| max | 18,024 | 426 | 98 | 99 | 0.049 | 0.197 |
| loop | 268,500 | 5,300 | 1,744 | 1,568 | 0.612 | 7.069 |
| memory | 62,948 | 1,284 | 384 | 384 | 0.205 | 1.072 |
| clang_max | 39,036 | 834 | 234 | 234 | 0.097 | 0.520 |
| clang_mix | 26,164 | 699 | 189 | 128 | 0.083 | 0.473 |
| clang_indexed | 82,808 | 1,674 | 514 | 483 | 0.862 | 1.391 |
| clang_loop | 107,396 | 2,234 | 722 | 640 | 0.367 | 2.129 |
| rust_max | 18,292 | 432 | 100 | 101 | 0.035 | 0.122 |
| rust_mix | 36,916 | 1,034 | 258 | 196 | 0.089 | 0.576 |
| clang_lookup | 7,992 | 233 | 55 | 40 | 0.125 | 0.035 |
| clang_copied | 61,920 | 1,317 | 395 | 362 | 0.745 | 0.677 |
| clang_checked_add | 17,608 | 531 | 133 | 86 | 0.191 | 0.268 |
| clang_checked_mul | 523,012 | 12,531 | 4,133 | 2,165 | 1.602 | 62.712 |
| rust_lookup | 7,992 | 233 | 55 | 40 | 0.069 | 0.038 |
| rust_checked_add | 17,608 | 531 | 133 | 86 | 0.040 | 0.185 |
| rust_checked_mul | 523,012 | 12,531 | 4,133 | 2,165 | 1.455 | 63.256 |
| clang_sat_add | 19,976 | 531 | 133 | 102 | 0.037 | 0.221 |
| clang_sat_sub | 21,296 | 540 | 136 | 105 | 0.041 | 0.128 |
| clang_global_calls | 26,376 | 711 | 193 | 132 | 0.062 | 0.292 |
| clang_pointer_table | 15,068 | 450 | 106 | 77 | 0.250 | 0.074 |
| clang_pointer_copy | 29,080 | 717 | 195 | 165 | 0.616 | 0.180 |
| rust_sat_add | 19,976 | 531 | 133 | 102 | 0.047 | 0.169 |
| rust_sat_sub | 21,296 | 540 | 136 | 105 | 0.044 | 0.130 |
| rust_global_calls | 26,376 | 711 | 193 | 132 | 0.071 | 0.231 |
| rust_pointer_table | 26,352 | 660 | 176 | 144 | 0.205 | 0.163 |
| rust_pointer_copy | 31,096 | 759 | 209 | 177 | 0.749 | 0.303 |
| clang_dispatch | 105,932 | 2,491 | 765 | 584 | 0.376 | 2.339 |
| clang_dispatch_twice | 201,544 | 4,480 | 1,428 | 1,093 | 0.617 | 8.412 |
| clang_copied_dispatch | 102,704 | 2,422 | 742 | 562 | 0.821 | 2.135 |
| clang_ctor_callback | 12,408 | 348 | 72 | 72 | 0.032 | 0.060 |
| clang_constructors | 12,844 | 356 | 96 | 67 | 0.045 | 0.061 |
| rust_dispatch | 106,168 | 2,494 | 766 | 586 | 0.322 | 1.865 |
| rust_dispatch_twice | 201,348 | 4,483 | 1,429 | 1,095 | 0.544 | 7.610 |
| rust_copied_dispatch | 78,840 | 1,867 | 557 | 436 | 0.707 | 1.589 |
| rust_ctor_callback | 12,460 | 351 | 73 | 72 | 0.060 | 0.061 |
| alias_table | 44,676 | 1,030 | 320 | 260 | 0.210 | 0.504 |
| rust_aliases | 35,612 | 831 | 233 | 204 | 0.069 | 0.287 |
| rust_merged_aliases | 13,912 | 426 | 98 | 68 | 0.033 | 0.104 |
| rust_alias_entry | 12,988 | 359 | 97 | 68 | 0.028 | 0.062 |
| clang_triple | 66,496 | 1,796 | 512 | 386 | 0.252 | 1.456 |
| clang_triple_callback | 151,248 | 3,489 | 1,055 | 865 | 0.656 | 6.004 |
| clang_triple_calls | 83,808 | 2,168 | 636 | 449 | 0.379 | 1.594 |
| clang_byval | 46,808 | 1,354 | 322 | 260 | 0.193 | 0.625 |
| clang_byval_calls | 83,916 | 2,171 | 637 | 450 | 1.123 | 2.038 |
| rust_triple | 66,496 | 1,796 | 512 | 386 | 0.329 | 1.917 |
| rust_triple_calls | 83,808 | 2,168 | 636 | 449 | 0.385 | 2.198 |
| rust_triple_callback | 152,296 | 3,510 | 1,062 | 871 | 0.671 | 6.680 |
| clang_swap64 | 11,052 | 336 | 68 | 68 | 0.029 | 0.110 |
| clang_hinted_bits | 22,620 | 482 | 138 | 138 | 0.067 | 0.133 |
| clang_assumed_bits | 12,156 | 326 | 86 | 71 | 0.038 | 0.063 |
| rust_reverse32 | 6,348 | 173 | 35 | 36 | 0.015 | 0.024 |
| rust_hinted_bits | 10,248 | 272 | 68 | 53 | 0.026 | 0.047 |
| rust_assumed_bits | 12,048 | 323 | 85 | 70 | 0.029 | 0.095 |
| clang_bool_contract | 22,112 | 576 | 148 | 118 | 0.173 | 0.136 |
| clang_aligned_contract | 10,708 | 312 | 60 | 59 | 0.582 | 0.044 |
| clang_offset_contract | 21,340 | 576 | 148 | 117 | 0.167 | 0.184 |
| rust_bool_contract | 22,112 | 576 | 148 | 118 | 0.130 | 0.163 |
| rust_reference_contract | 20,360 | 555 | 141 | 110 | 0.149 | 0.175 |
| range_guard | 5,320 | 101 | 27 | 26 | 0.016 | 0.023 |
| dynamic_stack | 93,792 | 1,854 | 606 | 589 | 0.366 | 1.715 |
| clang_vla | 20,748 | 564 | 144 | 112 | 0.134 | 0.127 |
| clang_vla_scoped | 75,080 | 1,596 | 488 | 454 | 0.480 | 0.859 |
| clang_dynamic_objectsize | 9,792 | 357 | 75 | 41 | 0.112 | 0.074 |
| clang_checked_copy | 42,972 | 1,081 | 295 | 262 | 0.215 | 0.369 |
| clang_checked_move | 85,276 | 2,041 | 615 | 520 | 0.352 | 1.523 |
| clang_checked_set | 46,664 | 1,117 | 307 | 298 | 0.206 | 0.583 |
| clang_bit33 | 147,804 | 3,294 | 990 | 836 | 0.335 | 4.991 |
| clang_optimized_sum | 193,496 | 4,472 | 1,468 | 853 | 0.623 | 17.442 |
| clang_wide_add | 52,788 | 1,674 | 386 | 260 | 0.134 | 1.851 |
| rust_wide_rotate | 167,408 | 3,405 | 1,027 | 964 | 0.388 | 4.599 |
| rust_wide_saturate | 73,000 | 2,067 | 517 | 390 | 0.197 | 2.747 |
| vector_shuffle | 11,784 | 320 | 84 | 64 | 0.038 | 0.055 |
| vector_lane | 12,732 | 288 | 68 | 70 | 0.027 | 0.043 |
| clang_vector_mix | 74,172 | 1,893 | 523 | 404 | 0.229 | 1.659 |
| clang_vector_reduce | 30,768 | 932 | 224 | 132 | 0.074 | 0.301 |
| clang_vector_loop | 48,100 | 1,283 | 341 | 248 | 1.601 | 0.882 |
| rust_vector_map | 85,872 | 2,025 | 567 | 448 | 1.185 | 1.183 |
| rust_vector_sum | 66,836 | 1,874 | 538 | 291 | 0.546 | 1.562 |
| packed_word | 29,824 | 675 | 181 | 179 | 0.082 | 0.171 |
| expanded_word | 33,520 | 781 | 195 | 193 | 0.088 | 0.307 |
| masked_tail | 11,864 | 286 | 78 | 70 | 0.036 | 0.060 |
| vector_compress | 28,108 | 632 | 164 | 162 | 0.057 | 0.253 |
| clang_masked_sum | 99,496 | 2,388 | 688 | 564 | 0.425 | 2.515 |
| rust_packed_word | 116,500 | 2,277 | 715 | 712 | 0.675 | 1.405 |
| rust_expanded_word | 113,332 | 2,254 | 686 | 686 | 0.619 | 1.729 |
| gather_values | 142,560 | 3,037 | 883 | 884 | 0.509 | 2.970 |
| scatter_values | 125,548 | 2,701 | 771 | 772 | 0.440 | 2.518 |
| gathered_call | 118,052 | 2,651 | 797 | 705 | 0.593 | 2.042 |
| compressed_call | 97,780 | 2,194 | 666 | 571 | 0.185 | 1.851 |
| clang_gather_sum | 199,264 | 4,225 | 1,279 | 1,155 | 0.588 | 4.478 |
| rust_gathered_call | 103,792 | 2,348 | 696 | 606 | 0.200 | 1.494 |
| rust_compressed_call | 464,392 | 8,911 | 2,905 | 2,811 | 1.649 | 14.402 |
| clang_byte_order | 135,396 | 3,135 | 937 | 794 | 0.230 | 2.423 |
| clang_byte_find | 119,456 | 2,675 | 805 | 730 | 0.181 | 1.776 |
| clang_byte_length | 24,440 | 642 | 170 | 156 | 0.162 | 0.157 |
| clang_byte_bounded_length | 71,808 | 1,678 | 494 | 447 | 0.216 | 0.920 |
| clang_string_order | 81,068 | 1,964 | 568 | 488 | 0.356 | 1.000 |
| rust_byte_equal | 125,596 | 2,946 | 874 | 732 | 0.198 | 4.056 |
| rust_byte_order | 137,884 | 3,186 | 954 | 811 | 0.204 | 2.344 |
| rust_byte_find | 630,460 | 12,365 | 4,035 | 3,876 | 1.224 | 21.801 |
| cpp_template_max | 49,184 | 1,092 | 320 | 286 | 0.240 | 0.301 |
| cpp_inline_constructor | 13,048 | 362 | 98 | 68 | 0.131 | 0.049 |
| cpp_template_dispatch | 56,444 | 1,305 | 391 | 330 | 0.250 | 0.439 |
| cpp_template_state | 12,844 | 356 | 96 | 67 | 0.149 | 0.047 |
| odr_dispatch | 34,532 | 829 | 253 | 189 | 0.110 | 0.191 |
| odr_alias_entry | 12,988 | 359 | 97 | 68 | 0.018 | 0.050 |
| clang_atomic_sequence | 24,308 | 688 | 164 | 133 | 0.038 | 0.184 |
| clang_atomic_compare | 26,620 | 694 | 166 | 166 | 0.049 | 0.193 |
| clang_atomic_retry | 14,804 | 432 | 100 | 69 | 0.028 | 0.107 |
| rust_atomic_sequence | 24,308 | 688 | 164 | 133 | 0.038 | 0.182 |
| rust_atomic_compare | 26,620 | 694 | 166 | 166 | 0.038 | 0.198 |
| rust_atomic_retry | 14,804 | 432 | 100 | 69 | 0.025 | 0.110 |
| atomic_dispatch | 46,604 | 1,045 | 325 | 266 | 0.070 | 0.380 |
| cpp_guarded_constructor | 13,484 | 377 | 103 | 71 | 0.150 | 0.058 |
| cpp_guarded_dispatch | 56,852 | 1,320 | 396 | 332 | 0.277 | 0.472 |
| cpp_local_once | 23,344 | 720 | 196 | 102 | 0.076 | 0.155 |
| cpp_local_conditional | 399,536 | 7,906 | 2,570 | 2,300 | 0.582 | 12.167 |
| cpp_local_counts | 6,504 | 257 | 41 | 23 | 0.050 | 0.033 |
| cpp_local_nested | 29,896 | 906 | 258 | 134 | 0.105 | 0.204 |
| guard_retry | 52,216 | 1,067 | 353 | 341 | 0.235 | 0.371 |
| clang_fixed_mul | 128,528 | 3,092 | 1,008 | 550 | 0.199 | 2.761 |
| clang_fixed_div | 122,768 | 2,246 | 726 | 647 | 0.147 | 1.400 |
| clang_fixed_sat_mul | 131,756 | 3,143 | 1,025 | 567 | 0.205 | 3.007 |
| clang_fixed_sat_div | 125,808 | 2,294 | 742 | 663 | 0.152 | 1.387 |
| clang_fixed_fraction_mul | 32,960 | 756 | 240 | 142 | 0.053 | 0.384 |
| clang_fixed_unsigned_fraction_mul | 17,784 | 405 | 123 | 75 | 0.032 | 0.184 |
| fixed_vector | 69,176 | 1,610 | 514 | 311 | 0.103 | 0.915 |
| fixed_wide_div | 308,520 | 6,948 | 2,272 | 1,805 | 0.377 | 9.426 |
| clang_ubsan_sum | 20,620 | 546 | 138 | 106 | 0.032 | 0.111 |
| clang_ubsan_shift | 83,984 | 1,707 | 525 | 500 | 0.108 | 0.788 |
| clang_guarded_mix | 31,728 | 807 | 225 | 165 | 0.052 | 0.201 |
| clang_checked_call | 69,680 | 1,690 | 498 | 377 | 0.096 | 0.716 |
| clang_prefetched | 49,732 | 1,200 | 356 | 270 | 0.213 | 0.366 |
| rust_abort_guard | 37,256 | 906 | 258 | 197 | 0.056 | 0.272 |
| rust_checked_call | 72,416 | 1,684 | 496 | 406 | 0.087 | 0.733 |
| cpp_virtual_dispatch | 57,520 | 1,294 | 366 | 334 | 0.397 | 0.448 |
| cpp_virtual_reconstruct | 27,704 | 784 | 196 | 133 | 0.460 | 0.197 |
| clang_library_copy | 155,300 | 3,245 | 995 | 984 | 0.517 | 2.965 |
| clang_library_equal | 175,204 | 3,880 | 1,164 | 1,073 | 0.478 | 4.395 |
| clang_library_length | 34,180 | 928 | 244 | 214 | 0.161 | 0.281 |
| clang_library_fill | 151,348 | 3,192 | 956 | 944 | 0.333 | 3.118 |
| rust_library_copy | 164,868 | 3,431 | 1,057 | 1,043 | 0.470 | 3.245 |
| rust_library_equal | 182,384 | 4,021 | 1,211 | 1,119 | 0.437 | 4.487 |
| rust_library_length | 35,392 | 955 | 253 | 221 | 0.125 | 0.278 |
| rust_library_fill | 147,208 | 3,117 | 931 | 919 | 0.293 | 3.181 |
| vector_active_tail | 188,012 | 4,242 | 1,306 | 1,093 | 0.232 | 3.447 |
| vector_window_checksum | 15,224 | 441 | 103 | 61 | 0.025 | 0.088 |
| clang_shape_mix | 77,964 | 2,180 | 640 | 343 | 0.188 | 1.325 |
| rust_shape_mix | 63,892 | 1,805 | 515 | 280 | 0.101 | 0.953 |
| rust_active_tail | 885,356 | 19,519 | 6,399 | 2,899 | 2.824 | 45.783 |
| rust_window_checksum | 15,344 | 444 | 104 | 62 | 0.026 | 0.089 |
| vp_dot | 195,968 | 4,458 | 1,378 | 999 | 0.271 | 4.018 |
| vp_divsum | 174,200 | 3,780 | 1,152 | 969 | 0.208 | 3.728 |
| vp_choose | 67,832 | 1,568 | 436 | 404 | 0.083 | 0.810 |
| clang_vp_dot | 371,040 | 7,734 | 2,470 | 2,030 | 0.664 | 11.714 |
| clang_vp_divsum | 487,792 | 9,537 | 3,071 | 2,766 | 0.609 | 16.931 |
| clang_vp_choose | 63,708 | 1,499 | 413 | 384 | 0.079 | 0.656 |
| rust_vp_dot | 172,024 | 4,047 | 1,241 | 863 | 0.339 | 4.225 |
| rust_vp_divsum | 581,524 | 11,313 | 3,663 | 3,254 | 0.690 | 23.475 |
| rust_vp_choose | 66,988 | 1,553 | 431 | 401 | 0.090 | 0.708 |
| vp_mem_tail | 81,272 | 1,840 | 548 | 479 | 0.104 | 0.805 |
| vp_mem_scatter | 90,392 | 2,012 | 584 | 552 | 0.228 | 1.010 |
| vp_mem_call | 170,904 | 3,762 | 1,146 | 1,022 | 0.468 | 3.246 |
| clang_vp_mem_tail | 88,928 | 1,987 | 597 | 530 | 0.116 | 0.928 |
| clang_vp_mem_scatter | 249,396 | 4,871 | 1,537 | 1,507 | 0.886 | 4.329 |
| clang_vp_mem_call | 152,372 | 3,387 | 1,021 | 902 | 0.258 | 2.700 |
| rust_vp_mem_tail | 69,580 | 1,615 | 473 | 405 | 0.088 | 0.764 |
| rust_vp_mem_scatter | 190,632 | 3,803 | 1,181 | 1,151 | 0.553 | 2.724 |
| rust_vp_mem_call | 154,772 | 3,435 | 1,037 | 917 | 0.234 | 2.766 |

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
The fixed-vector examples flatten lane inputs/outputs to the shared register
ABI. A four-lane shuffle/add font uses 84 gates and 11,784 bytes; a runtime lane
selector uses 68 gates and 12,732 bytes, including an out-of-range poison flag.
Clang's four-lane arithmetic/shuffle/selection font uses 523 gates and 74,172
bytes. Its vector reduction and bounded-loop/vector-load variants use 224/341
gates and 30,768/48,100 bytes. Rust's eight-element array programs use internal
pointer calls and an eight-lane load/reduction; their map/sum fonts use 567/538
gates and 85,872/66,836 bytes. All 71 prior font/manifest pairs remain byte-for-byte
unchanged by the vector expansion.
Masked byte packing/expansion fonts use 181/195 gates and 29,824/33,520
bytes. Their runtime prefix counters select compacted source/destination slots.
A four-lane masked load from a two-byte buffer needs only 78 gates and 11,864
bytes; enabling a nonexistent third byte reports invalid memory during shaping.
Pure register compression uses 164 gates and 28,108 bytes. Clang's actual
AVX2-targeted masked-tail IR becomes a 688-gate, 99,496-byte font; its native
reference is compiled from the same C source for the host. Rust's portable
packing/expansion fonts use 715/686 gates and 116,500/113,332 bytes, and match
the intrinsic fonts' runtime results. All 78 prior font/manifest pairs remain
byte-for-byte identical after this increment.
Indexed four-lane integer gather/scatter fonts use 883/771 gates and
142,560/125,548 bytes, including runtime address validation. Gathered callbacks
survive a pointer-vector memory round trip and execute through bounded indirect
dispatch in 797 gates and 118,052 bytes. Pure pointer-vector compression and
callback dispatch use 666 gates and 97,780 bytes. Clang's genuine Skylake-targeted
masked-gather sum uses 1,279 gates and 199,264 bytes. Rust callback selection
and packing use 696/2,905 gates and 103,792/464,392 bytes. All 85 prior
font/manifest pairs remain byte-identical after this increment.
Byte-library fonts add genuine runtime byte comparisons and scans. Clang's
byte ordering/search fonts use 937/805 gates and 135,396/119,456 bytes; plain
and bounded lengths use 170/494 gates and 24,440/71,808 bytes. String ordering
uses 568 gates and 81,068 bytes. Rust slice equality/ordering use 874/954 gates
and 125,596/137,884 bytes, including `llvm.scmp` in the ordering program. Rust's
bounded search loop uses 4,035 gates and 630,460 bytes. All 92 prior font/manifest
pairs remain byte-identical, and each of the eight new checked-in `.bc` inputs
reproduces its bundled text font byte-for-byte.
C++ template maximum/dispatch fonts use 320/391 gates and 49,184/56,444 bytes.
Inline-variable initialization plus runtime addition uses 98 gates and 13,048
bytes. Template calls sharing an inline counter use 96 gates and 12,844 bytes.
ODR alias dispatch/entry fonts use 253/97 gates and 34,532/12,988 bytes. These
programs retain ODR storage/code identity and associated constructors within the
provided module. All 100 preceding font/manifest pairs remain byte-identical;
all four C++ bitcodes reproduce their bundled text fonts.
Clang/Rust atomic sequence, CAS and retry fonts use 164/166/100 gates and
24,308/26,620/14,804 bytes respectively. Their integer dataflow is identical
across the two frontends. Atomic pointer exchange plus indirect dispatch uses
325 gates and 46,604 bytes. These are sequential effects within the closed
single-thread-per-shape model; fences do not model communication with other
threads. All 106 preceding font/manifest pairs remain byte-identical.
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
The [library review report](library-review.xml) records a further 242 passing
byte-library/fortified-memory cases after the final shared builtin-control
validation fix, including declaration `nobuiltin` and explicit `builtin` opt-in.

The [callback review report](library-callback-review.xml) records 604 affected
library tests rerun after the final declaration-ABI validation tightening.
All 145 font/manifest pairs were reproduced again on that final compiler.
The full suite below preceded that last validation-only change.

The prior full-suite [validation](validation.json) records 2,414 passing LLVM Python tests,
145 then-current LLVM browser tests and 328 shared/Verilog regression tests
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
run includes byte-for-byte reproduction of all 145 fonts.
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
All 169 demo fonts also run in the independent browser HarfBuzz build.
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
The 176 vector tests compare integer lane operations and reductions with native
LLVM objects linked by Clang. Generated i64-array reference shims avoid host
vector ABI assumptions. Tests include wide/odd lanes, vector conversions,
integer bitcasts, dynamic lane access, shuffle resizing/splats, lane poison and
scalar/vector selection, division faults in unused lanes, byte-aligned vector
memory, padding, globals, ranges, calls/phis and byval/sret storage. Exhaustive
i3 lane-pair cases check no-wrap/exact refinement through actual shaping.
Clang and Rust native shared libraries are compared with `.ll`/`.bc` fonts, with
optional LLVM optimization on and off. All seven new fonts run in browser
HarfBuzz; the lane-selector font also checks its poison diagnostic. Scalable
memory-source rejections run in isolated processes to catch LLVM layout aborts.
The 119 masked-memory/packing tests exhaust four-lane masks and offsets at all five standard
integer widths, compare defined cases with native LLVM, and check short
allocation tails, all-off invalid bases, base alignment, readonly memory,
poison handling and call-site contracts. Packed loads/stores use a runtime
prefix count and retain skipped-lane semantics. Pure vector compression is
compared with an independent compiled C lane-copy loop, because LLVM 20's ARM
code generator aborts when lowering that experimental intrinsic. Clang's
predicated-tail text/bitcode and C/Rust byte-packing programs are checked against
native shared libraries with optimization on/off. Seven more browser fonts
exercise multiple masks and tail-length faults.
The 84 pointer-vector tests add native gather/scatter comparisons at standard
and odd widths, all four-lane masks, overlapping scatter destinations,
per-enabled-address alignment, inactive invalid addresses and padded scalar
stride. Pointer payloads retain opaque provenance across ordinary and masked
memory; numeric views and external pointer ABI fields remain unsupported.
Clang's actual masked-gather program and C/Rust callback selection are checked
as text/bitcode with optimization on/off. Function-pointer compression uses
independent native C/Rust callback loops because LLVM 20 ARM cannot lower the
experimental intrinsic. A vector-GEP global initializer uses equivalent scalar
relocations in its native reference because LLVM 20 ARM cannot emit the vector
constant relocation. Seven further browser fonts check gather/scatter,
indirect dispatch, duplicate destinations, and masked-off invalid indices.
The 95 byte-library cases compare native linked library calls and real
Clang/Rust source programs against text/bitcode fonts, with optimization on/off.
Comparison tests check signs rather than nonportable nonzero magnitudes.
Searches and lengths include unsigned bytes, first matches, pointer use,
terminators, all short bounds and huge-bound early termination. Tests cover
copy overlap, opaque pointer preservation, invalid spans, poison diagnostics,
declaration contracts, custom bodies and builtin controls. Quoted attribute
values cannot spoof builtin keywords or no-builtin keys.
Custom recognized-library definitions bypass the optional LLVM pass pipeline,
which otherwise can replace their actual bodies using assumed libc semantics;
native regressions verify the bodies are preserved and manifests report the
skip. Circuit folding remains enabled. The 73 additional
three-way comparison tests compare scalar/vector `scmp`/`ucmp` directly with
native LLVM at independent argument/result widths through i128, including
exhaustive i3 pairs, wide random lanes and poison/freeze checks. Eight new fonts
run with multiple inputs in browser HarfBuzz.
The 70 ODR/COMDAT cases check functions, globals, aliases, callbacks, associated
constructors, quoted/implicit groups, and explicit unsupported linkage/selection
diagnostics. Native LLVM references use equivalent strong aliases and omit
COMDAT decorations where Mach-O cannot emit them. Real Clang C++17 host/ELF
text and bitcode at `-O0`/`-O1` are compared with native libraries, with optional
font optimization on/off. A two-translation-unit program is linked with LLVM
before font compilation and compared with a native two-file library, checking
shared state and initialization exactly once. Six new browser fonts compute
with multiple inputs, including repeated fresh-state invocations.
The 284 atomic cases compare all fifteen integer RMW operations at i8 through
i128 against native LLVM, including wrapping/clamping variants, signed extrema,
reduced exhaustive inputs and random values. CAS tests compare old values,
success flags and final memory; weak CAS uses the permitted no-spurious-failure
refinement, checked against native strong CAS. Tests include pointer provenance,
function-pointer dispatch, scopes/orderings, fences, alignment/bounds, readonly
targets, poison, stack tokens and predication. Clang C11 and Rust atomic programs
run through text/bitcode with optimization on/off against native libraries.
Seven new browser fonts compute sequences, CAS, retry loops and atomic callback
selection. This suite validates single-thread semantics; it does not test or
claim concurrent synchronization.
The 84 guard-runtime cases and four additional ODR cases cover default Clang
C++ one-time initialization at `-O0`/`-O1`, host/ELF text and bitcode, with
optimization on/off. Native local-static references run in a fresh executable
process for each input. This matches fresh-per-shape state and checks conditional
first access, repeated calls, counters and nested distinct guards. Abort/retry
and runtime-selected guard storage match both independent native C++ and the
actual LLVM program linked with the ABI runtime. Invalid transitions, recursive
initialization, noncanonical states, poison, pointer provenance, bounds/alignment,
readonly/expired objects, builtin controls, custom definitions and call contracts
are tested separately. Six new frontend bitcodes reproduce their text fonts;
seven new fonts run in browser HarfBuzz. All 113 preceding font/manifest pairs
remain byte-identical. Private lock bytes are not native-equivalence outputs;
these tests validate only the supported single-thread guard64 protocol.

The earlier full shared/Verilog/WebAssembly, browser and
fontbuild results are retained separately. The shared executable backend is
unchanged.

The default-guard constructor and callback fonts use 103 and 396 gates. Local
static initialization-once and nested-static fonts use 196 and 258 gates; the
initialization-count font folds to 41 gates. Runtime-conditional first access
uses 2,570 gates (399,536 bytes), reflecting predicated state updates. The
handwritten selected-guard abort/retry font uses 353 gates and 52,216 bytes.
All execute actual GSUB lookups with varying runtime inputs.

The 200 fixed-point cases validate all eight signed/unsigned multiply/divide,
ordinary/saturating families through native LLVM and Clang fixed-point C. Tests
include exhaustive i3 pairs, i1/i7 endpoint scales, i8–i64 random arithmetic,
native-safe random operands, odd i33/i65 and bounded i128 specialization,
vectors, per-lane poison/freeze, predication, invalid scales and explicit gate
limits. Inexact native outputs must be one of the LLVM-permitted adjacent
rounding results; exact outputs must agree. LLVM 20 ARM cannot generate i128
fixed-point division, so those bounded cases use independent native integer
references with a representable numerator. Wide random comparisons use the
circuit evaluator, with selected real HarfBuzz invocations to bound test cost.
Clang `_Accum` and `_Fract` sources at -O0/-O1 run as text and bitcode, with
optional optimization on/off. Eight new fonts run in browser HarfBuzz and all
eight bitcodes reproduce their text fonts. All 120 preceding pairs are unchanged.

Clang signed fixed multiply/divide use 1,008/726 gates and 128,528/122,768
bytes; their saturating forms use 1,025/742 gates. Signed/unsigned fractional
multiply use 240/123 gates. The vector font uses 514 gates and 69,176 bytes;
the bounded i128 division uses 2,272 gates and 308,520 bytes. These are operation
circuits whose values arrive during shaping, without input/output enumeration.

The 153 runtime-check/hint/object cases compare defined values and intentional
trap/abort termination with native LLVM and Clang/Rust executables. Checks cover
callee/caller termination, indirect calls, constructors, sret buffers, return
contracts, post-trap memory/loop suppression and fresh subsequent shapes.
UBSan codes stay in manifests while the common runtime reports `ubsantrap`.
All prefetch hint combinations preserve behavior; null, poison and out-of-bounds
hint pointers do not themselves fault. SSA copies use equivalent native values;
pointer identities retain data aliases, callbacks and poison. Defined inrange
GEP uses match native execution. Strict-vtable C++ host/ELF text and bitcode
match native libraries through placement construction, virtual dispatch and
reconstruction. Clang trap-mode C -O0/-O1 and Rust FFI abort inputs run with font
optimization on/off. Four regression cases cover differing function/module
attribute-group slots on tagged indirect calls, and quoted range-like names
stay literal. Nine frontend bitcodes reproduce their text fonts. All 128 prior
font/manifest pairs remain byte-identical.

The UBSan sum/shift fonts use 138/525 gates; the guarded C indirect call uses
498 gates and 69,680 bytes. Rust abort/call fonts use 258/496 gates. Prefetch
lowers without work in a 356-gate indexed-memory font. C++ virtual dispatch and
reconstruction use 366/196 gates and 57,520/27,704 bytes; their three vtables
and stack object fit the documented 128-byte bank. The other 143 demos keep
their 64-byte banks. Termination and all arithmetic execute through GSUB.

The 125 library-callback cases compare finite dispatch over supplied definitions
and all 17 supported runtime-library declarations with native execution.
Checks include byte operations and portable comparison normalization, fortified
bounds, C++ guard callbacks, indirect abort termination, pointer identity
through globals/memory/atomics/phis, builtin controls and !callees restrictions,
selected contracts and readonly effects, invalid targets/signatures/address
spaces, resource limits and custom bodies. Inert personality annotations match
native normal control flow; actual EH instructions still reject. Clang -O0/-O1
and Rust -O1 text/bitcode run with font optimization on/off. Unoptimized Clang
tests use 128 memory bytes; the eight new -O1 demo fonts retain 64 bytes. All
eight frontend bitcodes reproduce text fonts; all 137 preceding pairs are
unchanged.

Clang callback copy/equality/length/fill fonts use 995/1,164/244/956 gates and
155,300/175,204/34,180/151,348 bytes. Rust equivalents use
1,057/1,211/253/931 gates and 164,868/182,384/35,392/147,208 bytes. Targets are
selected at runtime; library operations and supplied callbacks all compute
through GSUB, without host calls or whole-program input/output enumeration.


The fixed-vector structure increment adds six fonts for mask-driven tails,
reversed/spliced/deinterleaved byte checksums, and Clang/Rust array arithmetic.
All 151 fonts were rebuilt with 20 warmed shaping samples. All 145 preceding
font/manifest pairs remain byte-identical. The unoptimized Clang source names
five target-independent intrinsics explicitly and uses a 128-byte bank; the
new Rust and hand-written examples use 64 bytes. Rust's portable iterator tail
uses 6,399 gates and shapes in about 42 ms here; the hand-written four-lane
masked version uses 1,306 gates and about 3 ms. These are measurements of the
checked-in lowering strategies with their bounded frames, not an equivalence
in performance or a whole-program input/output table.

The [structure review](vector-structure-review.xml) records 197 passing cases,
including native LLVM and independent native Clang/Rust references, unusual
integer widths, pointer provenance through memory and indirect calls, poison,
static-index validation and execution/resource limits. The
[font reproduction run](vector-reproduction.xml) rebuilds all 151 pairs on the
current compiler. The earlier 2,414-test full-suite report above predates this
increment; current vector regressions are recorded separately in
[vector-regression.xml](vector-regression.xml).

The current regression run passed 522 existing LLVM vector/validation tests.
Browser HarfBuzz passed all 151 fonts; shared/Verilog tests passed 328 cases
with 216 existing skips. The complete LLVM suite was not rerun for this
isolated increment. Both current XML reports and the earlier full-suite
report remain available.


Vector predication adds nine fonts for packed-byte dot products, masked unsigned
division sums and pivot-based merging, alongside equivalent Clang/Rust scalar
programs. All nine use 64-byte banks. All 160 pairs were rebuilt with 20 warmed
shaping samples, and all 151 preceding pairs remain byte-identical.
The direct VP dot/division/merge fonts use 1,378/1,152/436 gates and
195,968/174,200/67,832 bytes. They shape in approximately 3.6/3.3/0.7 ms here.
The corresponding Clang and Rust timings are listed above; each lowers its
actual frontend IR rather than a precomputed answer table.

The [VP review](vp-review.xml) records 290 passing semantics/native cases, and
[nine bitcode checks](vp-bitcode.xml) reproduce the new fonts. Native LLVM
executes the arithmetic, bit operations, conversions, comparisons and reductions.
The host ARM selector cannot lower VP select/merge, so their tests use ordinary
LLVM select expansions. Separate C/Rust native loops verify whole-program VP
compositions, including disabled zero divisors. The
[VP regression report](vp-regression.xml) covers existing vector/validation
checks, and [font reproduction](vp-reproduction.xml) covers all 160 pairs.
The earlier 2,414-test full LLVM report was not rerun for this increment.

The current VP run passed all 719 existing vector/validation regressions.
All 160 fonts pass browser HarfBuzz, and shared/Verilog regressions pass
328 cases with 216 existing skips. The 299 new VP cases and all font
reproductions ran on the final compiler; the historical full LLVM suite
was not rerun.


VP memory adds nine fonts: masked byte tail sums, overlapping scatter, and
copied function-pointer tables with VP load/store/gather before indirect calls,
plus independent Clang/Rust scalar versions. All nine use 64-byte banks.
All 169 pairs were rebuilt with 20 warmed shaping samples; all 160 preceding
pairs remain byte-identical. The direct VP tail/scatter/callback fonts use
548/584/1,146 gates and 81,272/90,392/170,904 bytes, shaping in approximately
0.8/1.0/3.2 ms here. Frontend versions retain their own compiled control/data
flow and are measured separately above.

The [memory review](vp-memory-review.xml) records 143 semantics/native cases,
with all four memory intrinsics compiled directly to native LLVM execution.
[Nine bitcode checks](vp-memory-bitcode.xml) reproduce the new text fonts.
Coverage includes every four-lane mask and length, invalid inactive addresses,
wide/odd integer and pointer payloads, overlapping writes, alignment defaults
and promises, poison controls/data, readonly memory and unsupported ABI/layout
rejection. Separate native C/Rust shared libraries check the same VP programs
and their independently compiled frontend IR. Undefined native accesses are
excluded. The [regression report](vp-memory-regression.xml) records current
existing vector/VP/validation checks, and
[font reproduction](vp-memory-reproduction.xml) covers all 169 pairs. The
historical 2,414-test full LLVM suite was not rerun for this increment.

Current VP memory validation passes 1,018 existing vector/VP/validation
regressions, all 169 browser fonts, and 328 shared/Verilog cases with
216 existing skips. All 152 new memory cases and all font reproductions
ran on the final compiler. The historical full LLVM suite was not rerun.


The compiler review corrects packed-vector GEP strides: vector lanes use store
size, while outer array/object indices retain allocation size. It also avoids
a demonstrated LLVM 20 InstCombine miscompile for over-aligned vector-element
GEPs by skipping optional LLVM passes and recording `overaligned-vector-gep`.
[Forty new native regressions](review-fixes.xml) cover packed widths through
i120, loads/stores, nested layouts, constant relocations, over-aligned pointers,
text/bitcode and early non-byte-addressable-lane rejection. No bundled font or
manifest needs to change. The review's [full LLVM run](review-junit.xml) is
recorded separately from the earlier incremental validation reports above.

The final review passes all **3,102 LLVM Python tests** in 1902.149s,
including all 40 new regressions and byte-for-byte reproduction of all 169
font/manifest pairs. Browser HarfBuzz passes 169 fonts; shared/Verilog checks
pass 328 cases with 216 existing skips. Existing font metrics are unchanged.
Timing samples in `latest.json` predate this review and were not remeasured.
