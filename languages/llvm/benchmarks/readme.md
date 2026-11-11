# LLVM compiler measurements

Measured locally on 2026-11-04: macOS arm64, Python 3.12.16, LLVM 20.1.8,
HarfBuzz 15.0.0. Fonts use a 32-block execution budget and three call frames.
The two strict-vtable C++ fonts and the unoptimized Clang vector-structure
font use 128 global/frame allocation bytes; the other 175 fonts use 64 bytes.
Variable-count/non-entry allocations have
a 16-byte cap per event. There are at most 16 candidates per indirect
call and 32 module initializer entries. Shaping times are medians of 20 warmed invocations;
build times include parsing, lowering, serialization and manifest generation.
Timings are indicative and depend on the machine and concurrent work.

| Font | Bytes | Glyphs | Gates | Lookups | Build seconds | Shape ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| max | 17,972 | 426 | 98 | 99 | 0.505 | 0.129 |
| loop | 267,636 | 5,300 | 1,744 | 1,568 | 4.281 | 5.378 |
| memory | 62,916 | 1,284 | 384 | 384 | 1.153 | 0.719 |
| clang_max | 38,936 | 834 | 234 | 234 | 0.731 | 0.349 |
| clang_mix | 26,164 | 699 | 189 | 128 | 0.634 | 0.292 |
| clang_indexed | 82,656 | 1,674 | 514 | 483 | 1.914 | 0.914 |
| clang_loop | 107,156 | 2,234 | 722 | 640 | 1.688 | 1.616 |
| rust_max | 18,240 | 432 | 100 | 101 | 0.413 | 0.076 |
| rust_mix | 36,916 | 1,034 | 258 | 196 | 0.643 | 0.364 |
| clang_lookup | 7,960 | 233 | 55 | 40 | 0.351 | 0.031 |
| clang_copied | 61,772 | 1,317 | 395 | 362 | 1.264 | 0.565 |
| clang_checked_add | 17,608 | 531 | 133 | 86 | 0.408 | 0.165 |
| clang_checked_mul | 522,980 | 12,531 | 4,133 | 2,165 | 13.274 | 44.513 |
| rust_lookup | 7,960 | 233 | 55 | 40 | 0.282 | 0.031 |
| rust_checked_add | 17,608 | 531 | 133 | 86 | 0.735 | 0.159 |
| rust_checked_mul | 522,980 | 12,531 | 4,133 | 2,165 | 19.539 | 66.988 |
| clang_sat_add | 19,944 | 531 | 133 | 102 | 0.846 | 0.220 |
| clang_sat_sub | 21,224 | 540 | 136 | 105 | 1.544 | 0.128 |
| clang_global_calls | 26,376 | 711 | 193 | 132 | 1.140 | 0.207 |
| clang_pointer_table | 15,036 | 450 | 106 | 77 | 0.919 | 0.114 |
| clang_pointer_copy | 29,048 | 717 | 195 | 165 | 1.735 | 0.257 |
| rust_sat_add | 19,944 | 531 | 133 | 102 | 0.855 | 0.244 |
| rust_sat_sub | 21,224 | 540 | 136 | 105 | 0.882 | 0.138 |
| rust_global_calls | 26,376 | 711 | 193 | 132 | 0.998 | 0.197 |
| rust_pointer_table | 26,252 | 660 | 176 | 144 | 1.125 | 0.178 |
| rust_pointer_copy | 30,988 | 759 | 209 | 177 | 1.942 | 0.219 |
| clang_dispatch | 105,696 | 2,491 | 765 | 584 | 3.772 | 2.685 |
| clang_dispatch_twice | 200,520 | 4,480 | 1,428 | 1,093 | 7.635 | 8.731 |
| clang_copied_dispatch | 102,500 | 2,422 | 742 | 562 | 4.222 | 2.819 |
| clang_ctor_callback | 12,408 | 348 | 72 | 72 | 0.660 | 0.064 |
| clang_constructors | 12,844 | 356 | 96 | 67 | 0.720 | 0.094 |
| rust_dispatch | 105,932 | 2,494 | 766 | 586 | 3.746 | 2.726 |
| rust_dispatch_twice | 200,736 | 4,483 | 1,429 | 1,095 | 4.073 | 6.419 |
| rust_copied_dispatch | 78,636 | 1,867 | 557 | 436 | 2.079 | 1.213 |
| rust_ctor_callback | 12,460 | 351 | 73 | 72 | 0.474 | 0.063 |
| alias_table | 44,612 | 1,030 | 320 | 260 | 1.114 | 0.558 |
| rust_aliases | 35,548 | 831 | 233 | 204 | 0.867 | 0.326 |
| rust_merged_aliases | 13,912 | 426 | 98 | 68 | 0.453 | 0.067 |
| rust_alias_entry | 12,988 | 359 | 97 | 68 | 0.453 | 0.078 |
| clang_triple | 66,496 | 1,796 | 512 | 386 | 1.509 | 1.357 |
| clang_triple_callback | 150,928 | 3,489 | 1,055 | 865 | 3.103 | 6.299 |
| clang_triple_calls | 83,776 | 2,168 | 636 | 449 | 1.964 | 1.672 |
| clang_byval | 46,808 | 1,354 | 322 | 260 | 1.006 | 0.658 |
| clang_byval_calls | 83,884 | 2,171 | 637 | 450 | 2.385 | 1.747 |
| rust_triple | 66,496 | 1,796 | 512 | 386 | 1.469 | 1.560 |
| rust_triple_calls | 83,776 | 2,168 | 636 | 449 | 1.908 | 1.566 |
| rust_triple_callback | 151,976 | 3,510 | 1,062 | 871 | 2.852 | 4.797 |
| clang_swap64 | 11,052 | 336 | 68 | 68 | 0.332 | 0.070 |
| clang_hinted_bits | 22,620 | 482 | 138 | 138 | 0.475 | 0.119 |
| clang_assumed_bits | 12,124 | 326 | 86 | 71 | 0.349 | 0.060 |
| rust_reverse32 | 6,348 | 173 | 35 | 36 | 0.244 | 0.021 |
| rust_hinted_bits | 10,248 | 272 | 68 | 53 | 0.286 | 0.047 |
| rust_assumed_bits | 12,016 | 323 | 85 | 70 | 0.321 | 0.056 |
| clang_bool_contract | 22,028 | 576 | 148 | 118 | 0.496 | 0.126 |
| clang_aligned_contract | 10,644 | 312 | 60 | 59 | 0.526 | 0.041 |
| clang_offset_contract | 21,276 | 576 | 148 | 117 | 0.520 | 0.114 |
| rust_bool_contract | 22,028 | 576 | 148 | 118 | 0.470 | 0.146 |
| rust_reference_contract | 20,296 | 555 | 141 | 110 | 0.445 | 0.103 |
| range_guard | 5,308 | 101 | 27 | 26 | 0.243 | 0.011 |
| dynamic_stack | 93,628 | 1,854 | 606 | 589 | 1.376 | 1.077 |
| clang_vla | 20,564 | 564 | 144 | 112 | 0.450 | 0.107 |
| clang_vla_scoped | 74,812 | 1,596 | 488 | 454 | 1.242 | 0.725 |
| clang_dynamic_objectsize | 9,792 | 357 | 75 | 41 | 0.317 | 0.064 |
| clang_checked_copy | 42,940 | 1,081 | 295 | 262 | 0.669 | 0.325 |
| clang_checked_move | 85,208 | 2,041 | 615 | 520 | 1.246 | 1.034 |
| clang_checked_set | 46,664 | 1,117 | 307 | 298 | 0.702 | 0.372 |
| clang_bit33 | 147,456 | 3,294 | 990 | 836 | 1.931 | 3.044 |
| clang_optimized_sum | 192,940 | 4,472 | 1,468 | 853 | 3.773 | 11.178 |
| clang_wide_add | 52,788 | 1,674 | 386 | 260 | 0.880 | 1.117 |
| rust_wide_rotate | 167,032 | 3,405 | 1,027 | 964 | 2.444 | 2.638 |
| rust_wide_saturate | 72,968 | 2,067 | 517 | 390 | 1.110 | 1.869 |
| vector_shuffle | 11,784 | 320 | 84 | 64 | 0.665 | 0.047 |
| vector_lane | 12,700 | 288 | 68 | 70 | 0.728 | 0.038 |
| clang_vector_mix | 74,076 | 1,893 | 523 | 404 | 1.121 | 1.069 |
| clang_vector_reduce | 30,768 | 932 | 224 | 132 | 0.684 | 0.282 |
| clang_vector_loop | 48,100 | 1,283 | 341 | 248 | 2.229 | 0.618 |
| rust_vector_map | 85,804 | 2,025 | 567 | 448 | 3.595 | 1.187 |
| rust_vector_sum | 66,836 | 1,874 | 538 | 291 | 2.851 | 1.159 |
| packed_word | 29,792 | 675 | 181 | 179 | 0.912 | 0.184 |
| expanded_word | 33,384 | 781 | 195 | 193 | 1.052 | 0.408 |
| masked_tail | 11,864 | 286 | 78 | 70 | 0.501 | 0.060 |
| vector_compress | 28,024 | 632 | 164 | 162 | 0.994 | 0.253 |
| clang_masked_sum | 99,252 | 2,388 | 688 | 564 | 2.863 | 1.879 |
| rust_packed_word | 116,076 | 2,277 | 715 | 712 | 3.548 | 1.368 |
| rust_expanded_word | 112,928 | 2,254 | 686 | 686 | 3.486 | 2.335 |
| gather_values | 142,524 | 3,037 | 883 | 884 | 3.808 | 3.424 |
| scatter_values | 125,548 | 2,701 | 771 | 772 | 3.362 | 3.060 |
| gathered_call | 117,768 | 2,651 | 797 | 705 | 3.176 | 2.329 |
| compressed_call | 97,532 | 2,194 | 666 | 571 | 2.560 | 1.697 |
| clang_gather_sum | 198,672 | 4,225 | 1,279 | 1,155 | 5.709 | 6.553 |
| rust_gathered_call | 103,392 | 2,348 | 696 | 606 | 3.089 | 1.900 |
| rust_compressed_call | 463,108 | 8,911 | 2,905 | 2,811 | 15.584 | 22.407 |
| clang_byte_order | 135,080 | 3,135 | 937 | 794 | 4.478 | 4.067 |
| clang_byte_find | 119,076 | 2,675 | 805 | 730 | 3.863 | 2.724 |
| clang_byte_length | 24,408 | 642 | 170 | 156 | 1.167 | 0.222 |
| clang_byte_bounded_length | 71,568 | 1,678 | 494 | 447 | 2.293 | 1.617 |
| clang_string_order | 80,940 | 1,964 | 568 | 488 | 2.809 | 1.728 |
| rust_byte_equal | 125,280 | 2,946 | 874 | 732 | 4.128 | 7.159 |
| rust_byte_order | 137,520 | 3,186 | 954 | 811 | 4.005 | 4.066 |
| rust_byte_find | 629,060 | 12,365 | 4,035 | 3,876 | 24.038 | 50.630 |
| cpp_template_max | 48,976 | 1,092 | 320 | 286 | 2.994 | 0.570 |
| cpp_inline_constructor | 13,048 | 362 | 98 | 68 | 1.265 | 0.093 |
| cpp_template_dispatch | 56,344 | 1,305 | 391 | 330 | 2.795 | 0.786 |
| cpp_template_state | 12,844 | 356 | 96 | 67 | 1.260 | 0.095 |
| odr_dispatch | 34,452 | 829 | 253 | 189 | 1.844 | 0.347 |
| odr_alias_entry | 12,988 | 359 | 97 | 68 | 0.865 | 0.092 |
| clang_atomic_sequence | 24,308 | 688 | 164 | 133 | 1.272 | 0.363 |
| clang_atomic_compare | 26,588 | 694 | 166 | 166 | 1.329 | 0.370 |
| clang_atomic_retry | 14,804 | 432 | 100 | 69 | 1.058 | 0.208 |
| rust_atomic_sequence | 24,308 | 688 | 164 | 133 | 1.239 | 0.367 |
| rust_atomic_compare | 26,588 | 694 | 166 | 166 | 1.271 | 0.352 |
| rust_atomic_retry | 14,804 | 432 | 100 | 69 | 1.112 | 0.201 |
| atomic_dispatch | 46,504 | 1,045 | 325 | 266 | 2.143 | 0.672 |
| cpp_guarded_constructor | 13,484 | 377 | 103 | 71 | 1.257 | 0.118 |
| cpp_guarded_dispatch | 56,752 | 1,320 | 396 | 332 | 2.869 | 0.905 |
| cpp_local_once | 23,344 | 720 | 196 | 102 | 1.393 | 0.274 |
| cpp_local_conditional | 398,328 | 7,906 | 2,570 | 2,300 | 16.593 | 23.691 |
| cpp_local_counts | 6,504 | 257 | 41 | 23 | 0.683 | 0.057 |
| cpp_local_nested | 29,896 | 906 | 258 | 134 | 1.939 | 0.360 |
| guard_retry | 52,012 | 1,067 | 353 | 341 | 2.156 | 0.656 |
| clang_fixed_mul | 128,496 | 3,092 | 1,008 | 550 | 7.040 | 4.872 |
| clang_fixed_div | 121,964 | 2,246 | 726 | 647 | 5.665 | 2.456 |
| clang_fixed_sat_mul | 131,620 | 3,143 | 1,025 | 567 | 9.485 | 5.277 |
| clang_fixed_sat_div | 124,808 | 2,294 | 742 | 663 | 6.449 | 2.373 |
| clang_fixed_fraction_mul | 32,960 | 756 | 240 | 142 | 2.413 | 0.651 |
| clang_fixed_unsigned_fraction_mul | 17,784 | 405 | 123 | 75 | 1.276 | 0.310 |
| fixed_vector | 69,040 | 1,610 | 514 | 311 | 4.098 | 1.456 |
| fixed_wide_div | 307,852 | 6,948 | 2,272 | 1,805 | 11.913 | 19.472 |
| clang_ubsan_sum | 20,620 | 546 | 138 | 106 | 1.427 | 0.191 |
| clang_ubsan_shift | 83,708 | 1,707 | 525 | 500 | 3.420 | 1.377 |
| clang_guarded_mix | 31,592 | 807 | 225 | 165 | 1.689 | 0.337 |
| clang_checked_call | 69,440 | 1,690 | 498 | 377 | 3.270 | 1.150 |
| clang_prefetched | 49,668 | 1,200 | 356 | 270 | 2.410 | 0.619 |
| rust_abort_guard | 37,152 | 906 | 258 | 197 | 1.761 | 0.418 |
| rust_checked_call | 72,148 | 1,684 | 496 | 406 | 2.901 | 1.286 |
| cpp_virtual_dispatch | 57,452 | 1,294 | 366 | 334 | 3.349 | 0.705 |
| cpp_virtual_reconstruct | 27,704 | 784 | 196 | 133 | 2.538 | 0.329 |
| clang_library_copy | 155,164 | 3,245 | 995 | 984 | 5.759 | 4.972 |
| clang_library_equal | 174,756 | 3,880 | 1,164 | 1,073 | 6.353 | 8.512 |
| clang_library_length | 34,148 | 928 | 244 | 214 | 2.163 | 0.453 |
| clang_library_fill | 151,116 | 3,192 | 956 | 944 | 6.933 | 6.626 |
| rust_library_copy | 164,556 | 3,431 | 1,057 | 1,043 | 8.348 | 5.328 |
| rust_library_equal | 182,008 | 4,021 | 1,211 | 1,119 | 8.170 | 10.148 |
| rust_library_length | 35,360 | 955 | 253 | 221 | 2.094 | 0.469 |
| rust_library_fill | 147,076 | 3,117 | 931 | 919 | 6.144 | 5.921 |
| vector_active_tail | 187,696 | 4,242 | 1,306 | 1,093 | 8.024 | 5.916 |
| vector_window_checksum | 15,224 | 441 | 103 | 61 | 1.320 | 0.121 |
| clang_shape_mix | 77,964 | 2,180 | 640 | 343 | 4.348 | 2.063 |
| rust_shape_mix | 63,892 | 1,805 | 515 | 280 | 3.274 | 1.461 |
| rust_active_tail | 817,204 | 19,519 | 6,399 | 2,899 | 66.139 | 133.957 |
| rust_window_checksum | 15,344 | 444 | 104 | 62 | 1.475 | 0.158 |
| vp_dot | 195,276 | 4,458 | 1,378 | 999 | 11.487 | 7.202 |
| vp_divsum | 172,904 | 3,780 | 1,152 | 969 | 8.327 | 7.520 |
| vp_choose | 67,588 | 1,568 | 436 | 404 | 3.482 | 1.969 |
| clang_vp_dot | 368,720 | 7,734 | 2,470 | 2,030 | 19.453 | 23.090 |
| clang_vp_divsum | 483,692 | 9,537 | 3,071 | 2,766 | 27.405 | 53.622 |
| clang_vp_choose | 63,544 | 1,499 | 413 | 384 | 3.967 | 1.105 |
| rust_vp_dot | 170,452 | 4,047 | 1,241 | 863 | 10.824 | 16.940 |
| rust_vp_divsum | 574,184 | 11,313 | 3,663 | 3,254 | 41.671 | 73.605 |
| rust_vp_choose | 66,824 | 1,553 | 431 | 401 | 4.642 | 1.270 |
| vp_mem_tail | 80,940 | 1,840 | 548 | 479 | 4.174 | 1.466 |
| vp_mem_scatter | 90,148 | 2,012 | 584 | 552 | 4.788 | 1.864 |
| vp_mem_call | 169,960 | 3,762 | 1,146 | 1,022 | 9.156 | 6.872 |
| clang_vp_mem_tail | 88,532 | 1,987 | 597 | 530 | 3.885 | 1.671 |
| clang_vp_mem_scatter | 248,732 | 4,871 | 1,537 | 1,507 | 21.188 | 18.374 |
| clang_vp_mem_call | 151,692 | 3,387 | 1,021 | 902 | 6.728 | 7.586 |
| rust_vp_mem_tail | 69,280 | 1,615 | 473 | 405 | 4.261 | 1.556 |
| rust_vp_mem_scatter | 189,972 | 3,803 | 1,181 | 1,151 | 11.568 | 5.634 |
| rust_vp_mem_call | 154,036 | 3,435 | 1,037 | 917 | 7.864 | 5.335 |
| vp_strided_sum | 128,900 | 2,814 | 830 | 761 | 6.610 | 6.056 |
| vp_strided_store | 172,584 | 3,902 | 1,214 | 1,057 | 12.538 | 6.010 |
| vp_strided_call | 100,352 | 2,266 | 690 | 589 | 8.185 | 3.527 |
| clang_strided_sum | 107,940 | 2,409 | 695 | 628 | 6.978 | 2.656 |
| clang_strided_store | 286,428 | 5,630 | 1,790 | 1,759 | 21.631 | 19.166 |
| clang_strided_call | 79,780 | 1,834 | 546 | 457 | 5.630 | 1.834 |
| rust_strided_sum | 113,032 | 2,508 | 728 | 661 | 5.656 | 2.938 |
| rust_strided_store | 344,328 | 6,743 | 2,161 | 2,123 | 19.521 | 16.727 |
| rust_strided_call | 80,944 | 1,861 | 555 | 464 | 3.664 | 1.693 |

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
All 178 demo fonts also run in the independent browser HarfBuzz build.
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
excluded. The [regression report](vp-memory-regression.xml) records that stage's
existing vector/VP/validation checks, and
[font reproduction](vp-memory-reproduction.xml) covers all 169 pairs. The
historical 2,414-test full LLVM suite was not rerun for this increment.

The VP memory validation at that stage passed 1,018 existing vector/VP/validation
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

The 2026-11-03 review passed all **3,102 LLVM Python tests** in 1902.149s,
including all 40 new regressions and byte-for-byte reproduction of all 169
font/manifest pairs. Browser HarfBuzz passed 169 fonts; shared/Verilog checks
passed 328 cases with 216 existing skips. Font metrics were unchanged.
The timing samples retained at that stage predated the review. They are
superseded by the 2026-11-04 measurements below.


Strided VP memory (2026-11-04) adds nine fonts for signed/interleaved byte
traversal, zero-stride overlapping stores and reverse callback-table traversal.
All 178 pairs were rebuilt with 20 warmed shaping samples on the font packing
backend rebased from `095a59f`; the preceding 169 pairs remain byte-identical.
The table above and `latest.json` contain the current measured timings and
verified manifest metrics. All 178 fonts pass browser HarfBuzz execution.

The new instruction coverage has 99 passing cases: 28 mask/length/bounds
matrices, 56 control/alignment/pointer/frontend cases, and 15 bitcode
reproductions/random high-bit payload cases. Native references use guarded
scalar memory instructions because LLVM 20's ARM backend cannot select the
strided intrinsics. Independent C/Rust libraries check runtime modes and inputs.
The 192 existing VP memory/GEP cases also pass; the backend report adds
font packing regressions to shared/Verilog validation. See
`vp-strided-memory.xml`, `vp-strided-review.xml`,
`vp-strided-reproduction.xml`, `vp-strided-regression.xml`,
`vp-strided-backends.xml` and `validation.json`.
The preceding full 3,102-case LLVM result is retained as historical evidence.

To reproduce the backend/packing report, install both sets of dependencies
into the same Python environment. The font packing requirements add FontTools'
WOFF dependencies, including Brotli, which the WOFF2 tests require:

```sh
python -m pip install -r languages/llvm/requirements.txt -r fontbuild/requirements.txt
python -m pytest languages/shared/tests languages/verilog/tests fontbuild/tests -q -x
```

Computed goto (2026-11-04) adds seven fonts from GNU C label tables, a bounded
threaded interpreter and LLVM indirect SSA joins, loops and integer-restored
label addresses. [Measurements](indirect-branches.json) record twenty warmed
native HarfBuzz samples on Linux x86-64, Python 3.13.17, LLVM 20.1.8 and
HarfBuzz 13.2.1. The original measurement table above retains its own environment.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| clang_computed_table | 90,736 | 638 | 0.516 |
| clang_computed_copy | 90,764 | 638 | 0.499 |
| clang_computed_transfer | 15,196 | 100 | 0.034 |
| clang_threaded_code | 1,130,680 | 9,022 | 67.054 |
| llvm_indirect_phi | 42,916 | 278 | 0.120 |
| llvm_indirect_loop | 281,120 | 1,842 | 3.322 |
| llvm_indirect_label_bits | 30,164 | 207 | 0.068 |

Clang `-O1` simplifies the transferred-label example to ordinary control flow;
the frontend matrix also checks its computed goto at `-O0`. All seven entries
have paired bitcode and manifest reproduction checks. Commands, environment
and validation reports are recorded in
[indirect-branches-validation.json](indirect-branches-validation.json).

Vector search (2026-11-04) adds five fonts for first-nonzero search, masked
membership, last-active extraction and callback/pointer selection.
[Measurements](vector-search.json) record twenty warmed native HarfBuzz samples
on Linux x86-64, Python 3.13.17, LLVM 20.1.8 and HarfBuzz 13.2.1.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| vector_search_first | 10,284 | 72 | 0.017 |
| vector_search_match | 82,212 | 555 | 0.486 |
| vector_search_last | 31,596 | 163 | 0.120 |
| vector_search_callback | 77,944 | 552 | 0.392 |
| vector_search_pointer_bits | 24,356 | 139 | 0.055 |

First-search and canonical membership references execute the actual LLVM
intrinsics. Last-active references use native `ctlz` and element extraction
because the LLVM 20 host backend stalls on that intrinsic. Broad membership
cases use a scalar C oracle because LLVM 20 rejects some small vector shapes.
Independent C loops at `-O0`/`-O1` also check the four main example functions.
Commands, environment and validation are recorded in
[vector-search-validation.json](vector-search-validation.json).

The vector-search review prevents poisoned label pointers from enabling
indirect-branch destinations. This adds 45 gates to `llvm_indirect_loop`, which
now uses 1,887 gates and 287,444 bytes. Its twenty warmed native HarfBuzz samples
have a median of 3.418 ms on the same Linux host. These
[review measurements](indirect-branch-review-font.json) supersede that font's
earlier row above. Validation is recorded in
[vector-search-review-validation.json](vector-search-review-validation.json).

Integer matrices (2026-11-10) add seven fonts for rectangular transpose and
multiplication, per-row poison, virtual pointer-byte permutations and real
Clang matrix expressions. [Measurements](matrices.json) record twenty warmed
native HarfBuzz samples on Linux x86-64, Python 3.13.17, LLVM 20.1.8 and
HarfBuzz 13.2.1. The older tables retain their own measurement environments.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| matrix_transpose | 8,516 | 50 | 0.030 |
| matrix_multiply | 112,468 | 838 | 1.236 |
| matrix_poison_row | 5,248 | 24 | 0.006 |
| matrix_pointer_bytes | 6,352 | 35 | 0.008 |
| clang_matrix_product | 98,388 | 724 | 0.925 |
| clang_matrix_transpose | 31,524 | 230 | 0.131 |
| clang_matrix_chain | 44,344 | 294 | 0.219 |

Native IR references pass the actual matrix intrinsics through Clang 22's
matrix-lowering pipeline, then use the LLVM 20 native ABI shim. Separate Clang
`-fenable-matrix` C libraries check the retained frontend IR at `-O0`/`-O1`.
Commands, limitations and validation are recorded in
[matrices-validation.json](matrices-validation.json).

The matrix contract review (2026-11-10) preserves poison introduced by ranges
on immediate dimensions. It adds 58 contract/control regressions and keeps all
261 font/manifest pairs byte-identical, so the measurements above still apply.
Validation is in [matrices-review-validation.json](matrices-review-validation.json).

Matrix column-major memory (2026-11-10) adds seven fonts for padded loads and
stores, packed i24 rows, virtual pointer-byte transport, and Clang's matrix
memory builtins. [Measurements](matrix-memory.json) use twenty warmed samples
per font on Linux x86-64, Python 3.13.17, LLVM 20.1.8 and HarfBuzz 13.2.1.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| matrix_column_load | 101,700 | 635 | 0.550 |
| matrix_column_store | 110,116 | 715 | 0.888 |
| matrix_i24_load | 16,620 | 100 | 0.068 |
| matrix_memory_pointer_bytes | 6,404 | 36 | 0.012 |
| clang_matrix_padded_load | 82,420 | 547 | 0.426 |
| clang_matrix_padded_store | 35,696 | 267 | 0.146 |
| clang_matrix_memory_pipeline | 41,808 | 323 | 0.300 |

Native references lower the actual load/store intrinsics through Clang's
matrix pass before execution. Separate C libraries exercise the column-major
builtins and load/transpose/store composition at `-O0` and `-O1`. Validation,
including stride-width arithmetic, alignment, poison and pointer authority,
is recorded in [matrix-memory-validation.json](matrix-memory-validation.json).

Masked histograms (2026-11-10) add four fonts for duplicate-bucket updates,
three-bit wrapping, virtual pointer-byte arithmetic and an independent Clang
scalar C implementation. [Measurements](histograms.json) use twenty warmed
native HarfBuzz samples per font on Linux x86-64, Python 3.13.17, LLVM 20.1.8
and HarfBuzz 13.2.1.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| histogram_counts | 98,928 | 618 | 0.577 |
| histogram_wrap | 63,616 | 398 | 0.250 |
| histogram_pointer_bytes | 20,764 | 121 | 0.042 |
| clang_histogram_word | 190,212 | 1,142 | 1.960 |

Native LLVM executes the actual histogram intrinsic for all tested integer
widths and lane counts; an independent scalar C loop provides a second oracle.
Review found and fixed inconsistent fallback layouts during optimization, and
bypasses LLVM 20 optimization for histogram modules to preserve writes through
pointer vectors. Commands and validation are recorded in
[histograms-validation.json](histograms-validation.json).

Element-wise atomic memory (2026-11-10) adds five fonts for pointer payloads,
whole 16-byte elements, and actual Clang atomic copy/move/set calls.
[Measurements](atomic-memory.json) record twenty warmed native HarfBuzz samples
per font on Linux x86-64, Python 3.13.17, LLVM 20.1.8 and HarfBuzz 13.2.1.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| atomic_copy_pointer | 6,668 | 39 | 0.013 |
| atomic_copy_wide | 20,656 | 134 | 0.060 |
| clang_atomic_copy_word | 24,192 | 151 | 0.057 |
| clang_atomic_move_word | 155,260 | 1,102 | 1.204 |
| clang_atomic_set_word | 25,960 | 149 | 0.097 |

Native references execute actual LLVM intrinsic lowering, supplying its runtime
helper entry points through native libc for the closed single-thread model.
They validate final memory states rather than concurrency. Clang -O1/-O2
fixtures provide mandatory alignment annotations. Opaque mode bypasses optional
LLVM normalization to preserve typed pointer payloads; virtual mode permits it.
Commands, limitations and validation are in
[atomic-memory-validation.json](atomic-memory-validation.json).

Thread-local storage (2026-11-10) adds five fonts for shared TLS updates, checked
TLS array offsets, and Clang counters, pointer slots and callbacks.
[Measurements](thread-local.json) record twenty warmed native HarfBuzz samples
per font on Linux x86-64, Python 3.13.17, LLVM 20.1.8 and HarfBuzz 13.2.1.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| tls_chain | 39,020 | 322 | 0.148 |
| tls_offset | 28,408 | 217 | 0.077 |
| clang_tls_accumulate | 39,072 | 323 | 0.148 |
| clang_tls_pointer | 59,924 | 446 | 0.260 |
| clang_tls_callback | 412,456 | 3,072 | 11.025 |

Native references execute on a new OS thread for every call. Their shared
libraries use general-dynamic storage when the source specifies other TLS
models; font compilation retains the source model in metadata. The constructor
reference explicitly runs module initialization once on each fresh worker.
Shaping itself creates no threads and resets TLS on every invocation.
Commands and validation are in [thread-local-validation.json](thread-local-validation.json).

Predicated vector search (2026-11-10) adds four fonts for runtime masks and
lengths, 65-bit inputs/results, disabled poison tails and an independent Clang
scalar reference. [Measurements](vp-search.json) record twenty warmed native
HarfBuzz samples per font on Linux x86-64, Python 3.13.17, LLVM 20.1.8 and
HarfBuzz 13.2.1.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| vp_search_first | 70,152 | 447 | 0.283 |
| vp_search_wide | 73,768 | 484 | 0.353 |
| vp_search_poison_tail | 35,664 | 224 | 0.090 |
| clang_vp_search_reference | 143,656 | 911 | 0.881 |

LLVM 20's native x86 selector cannot legalize this intrinsic's predicate masks.
Native references instead compare integer vectors, pack active nonzero bits,
apply scalar `cttz` and clamp to EVL. Independent Clang C checks at -O0/-O1 also
run natively and as fonts. Undefined cases are tested only through the circuit
and fonts. Commands and validation are in [vp-search-validation.json](vp-search-validation.json).

Integer partial vector reduction (2026-11-10) adds six fonts for interleaved
accumulation groups, three-bit wrapping, 65-bit results, isolated poison,
virtual pointer transport and an independent Clang scalar reference.
[Measurements](partial-reduction.json) record twenty warmed native HarfBuzz
samples per font on Linux x86-64, Python 3.13.17, LLVM 20.1.8 and HarfBuzz 13.2.1.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| partial_sum | 43,280 | 318 | 0.240 |
| partial_wrap | 9,324 | 56 | 0.017 |
| partial_wide | 86,376 | 648 | 0.915 |
| partial_poison_lane | 19,440 | 158 | 0.039 |
| partial_pointer | 30,092 | 181 | 0.073 |
| clang_partial_reference | 44,412 | 319 | 0.245 |

The native reference executes the actual LLVM 20 partial-reduction intrinsic
at all tested widths and shapes. A scalar C accumulation/checksum provides a
second oracle at -O0/-O1 and is also compiled into fonts. Poison, unsupported
shapes, memory faults and resource limits run only through verification and
the circuit/font checks. Commands and scope are recorded in
[partial-reduction-validation.json](partial-reduction-validation.json).

Fixed-vector chunk lengths (2026-11-10) add five fonts for 32-bit and 128-bit
counts, a VP load/reduction loop, and independent Clang scalar selectors.
[Measurements](vector-length.json) record twenty warmed native HarfBuzz samples
per font on Linux x86-64, Python 3.13.17, LLVM 20.1.8 and HarfBuzz 13.2.1.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| vector_length32 | 15,576 | 96 | 0.021 |
| vector_length128 | 32,144 | 190 | 0.106 |
| vector_length_sum | 788,492 | 5,288 | 26.883 |
| clang_length_reference32 | 20,744 | 130 | 0.036 |
| clang_length_reference128 | 31,124 | 192 | 0.087 |

The font chooses `min(count,VF)` for fixed factors 1–16. Native query tests run
the actual intrinsic and check LLVM's allowed result bounds without requiring
a target to choose the same chunk. Independent C selectors check the precise
font policy. Full VP loops are compared against both native LLVM and a scalar
C sum. The loop's count is clamped to eight elements, allowing two chunks and
a four-block execution budget. Commands, limitations and scope are recorded in
[vector-length-validation.json](vector-length-validation.json).

Thread-local destruction (2026-11-10) adds six fonts for ordered TLS exit,
separate DSO finalization, callbacks registered during cleanup, and actual
Clang C++ guards, shared objects and destructor traps.
[Measurements](thread-destructors.json) record twenty warmed native HarfBuzz
samples per font on Linux x86-64, Python 3.13.17, LLVM 20.1.8 and HarfBuzz 13.2.1.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| tls_exit_order | 82,784 | 623 | 0.530 |
| tls_finalize_scope | 5,420 | 39 | 0.009 |
| tls_nested_registration | 6,788 | 39 | 0.009 |
| cpp_tls_order | 90,876 | 676 | 0.583 |
| cpp_tls_shared | 39,348 | 326 | 0.152 |
| cpp_tls_trap | 18,020 | 138 | 0.037 |

Native references use fresh processes, actual thread-exit runtime hooks and
real DSO symbols; main-thread TLS cleanup precedes ordinary exit callbacks and
module teardown. Native exit checkers trap on order or exactly-once violations.
Entry output is captured before cleanup in both references and fonts. Proven
checks and unobserved stores can fold away, explaining the small scope and
nested-registration fonts. Capacity/step limits and late TLS registration are
checked only through the font model. Commands and scope are recorded in
[thread-destructors-validation.json](thread-destructors-validation.json).

Manifest constant queries and side-effect markers (2026-11-10) add six fonts
for IR classification, bounded marked loops and Clang `__builtin_constant_p`.
[Measurements](constant-queries.json) record twenty warmed native HarfBuzz
samples per font on Linux x86-64, Python 3.13.17, LLVM 20.1.8 and HarfBuzz 13.2.1.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| constant_flags | 6,760 | 38 | 0.009 |
| sideeffect_count | 182,808 | 1,333 | 1.573 |
| sideeffect_spin | 4,524 | 36 | 0.006 |
| clang_constant_dispatch | 13,048 | 98 | 0.022 |
| clang_constant_literal | 12,844 | 96 | 0.023 |
| clang_constant_pointer | 13,048 | 98 | 0.023 |

Native references run actual LLVM queries and finite side-effect loops. Literal
`undef`/`poison` constants are manifest; surviving SSA values and relocations
are not. Query classification occurs after optional LLVM normalization and
before circuit folding, so runtime values cannot choose the result. The Clang
fixture retains frontend intrinsics with -O1 -Xclang -disable-llvm-passes;
independent native C uses ordinary -O0/-O1 compilation. Infinite native paths
are not run. Commands, scope and optimization caveats are recorded in
[constant-queries-validation.json](constant-queries-validation.json).

Single-value liveness hints (2026-11-10) add five fonts for partially poison
aggregates, unused pointers, guarded contracts and actual Clang
`-fextend-variable-liveness` output. [Measurements](fake-use.json) record twenty
warmed native HarfBuzz samples per font on Linux x86-64, Python 3.13.17,
LLVM 20.1.8 and HarfBuzz 13.2.1.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| fake_use_aggregate | 12,888 | 96 | 0.022 |
| fake_use_pointer | 7,228 | 35 | 0.011 |
| fake_use_guard | 16,640 | 100 | 0.030 |
| clang_live_scalar | 13,480 | 101 | 0.023 |
| clang_live_pointer | 35,936 | 261 | 0.102 |

Native references execute the actual LLVM 20 intrinsic for defined cases,
including unused poison and pointers that are never dereferenced. Clang C
references independently check scalar and local-pointer results at -O0/-O1.
Malformed signatures, unsupported types, contract violations, invalid loads and
infinite paths run only through compiler/font checks. The hint emits no data
operation; argument expressions and explicit contracts retain their checks.
Commands and scope are recorded in [fake-use-validation.json](fake-use-validation.json).

Optional check controls and widenable conditions (2026-11-10) add five fonts
for policy flags, guarded UBSan shifts, equivalent arithmetic paths and actual
Clang `__builtin_allow_runtime_check` output. [Measurements](check-controls.json)
record twenty warmed native HarfBuzz samples per font on Linux x86-64,
Python 3.13.17, LLVM 20.1.8 and HarfBuzz 13.2.1.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| check_control_flags | 6,636 | 37 | 0.008 |
| allowed_ubsan_shift | 43,416 | 259 | 0.133 |
| widenable_sum | 14,640 | 98 | 0.036 |
| clang_allowed_check | 28,964 | 197 | 0.063 |
| clang_allowed_query | 12,916 | 98 | 0.022 |

The font enables optional runtime/UBSan checks and uses the default true
widenable condition. Native raw-IR references run Clang's -O1 pipeline so its
check/widenable lowering runs before x86 code generation: Clang 22's -O0
backend cannot legalize an unlowered widenable i1. Independent C references
also run at -O0/-O1. Native guarded-trap subprocesses and fonts agree and
recover on fresh invocation. Commands and scope are recorded in
[check-controls-validation.json](check-controls-validation.json).

Bounded dynamic-stack lifetimes (2026-11-10) add six fonts for variable extents,
conditional allocations, loop-local objects, use-after-end diagnostics and
independent Clang VLA/loop references. [Measurements](dynamic-lifetimes.json)
record twenty warmed native HarfBuzz samples per font on Linux x86-64,
Python 3.13.17, LLVM 20.1.8 and HarfBuzz 13.2.1.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| dynamic_lifetime_last | 74,576 | 485 | 0.289 |
| branch_lifetime | 22,628 | 144 | 0.047 |
| loop_lifetime_sum | 153,956 | 1,063 | 1.311 |
| dynamic_lifetime_access | 38,476 | 237 | 0.098 |
| clang_lifetime_last_reference | 14,468 | 101 | 0.027 |
| clang_lifetime_loop_reference | 50,488 | 385 | 0.236 |

Native raw-IR references execute actual LLVM 20 lifetime markers for defined
cases. Independent C99 VLA/loop references run at -O0/-O1; Clang 22 markers are
disabled because their signatures differ from LLVM 20. The raw loop font uses
a six-block budget for entry, four iterations and exit; its Clang -O1 reference
uses seven blocks. Unoptimized C verification uses sixteen blocks. Dead-storage
loads, poison/undef refinements, released-storage markers, invalid profiles and
resource diagnostics run only through compiler/font checks. Commands and scope
are recorded in [dynamic-lifetimes-validation.json](dynamic-lifetimes-validation.json).

Integer, pointer and local-variable annotations (2026-11-10) add six fonts for
identity values, callbacks, pointer-buffer copies and actual Clang builtin/
attribute output. [Measurements](annotations.json) record twenty warmed native
HarfBuzz samples per font on Linux x86-64, Python 3.13.17, LLVM 20.1.8 and
HarfBuzz 13.2.1.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| annotation_integer | 12,888 | 96 | 0.021 |
| annotation_callback | 34,536 | 233 | 0.082 |
| annotation_pointer_bytes | 6,560 | 38 | 0.009 |
| clang_annotated_value | 13,048 | 98 | 0.023 |
| clang_annotated_variable | 13,048 | 98 | 0.023 |
| clang_annotated_field | 13,048 | 98 | 0.022 |

Native references execute actual LLVM 20 annotation intrinsics at scalar
widths i1–i128, along with pointer/callback/bulk-copy cases. Independent Clang C
checks builtins and local/field attributes at -O0/-O1. Font checks additionally
cover poison, retained contracts, declaration-attribute refinement, provenance
isolation and closed-memory limits. Optional LLVM normalization is bypassed
when opaque annotated pointer payloads could become integer views; virtual
mode continues to normalize. Commands and scope are recorded in
[annotations-validation.json](annotations-validation.json).

Scoped alias declarations (2026-11-10) add five fonts for per-iteration
aliasing, exclusive branches, callbacks and actual Clang inlined `restrict`
helpers. [Measurements](noalias-scopes.json) record twenty warmed native
HarfBuzz samples per font on Linux x86-64, Python 3.13.17, LLVM 20.1.8 and
HarfBuzz 13.2.1.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| scope_shift | 19,472 | 160 | 0.040 |
| scope_branch | 24,036 | 165 | 0.054 |
| scope_callback | 34,536 | 233 | 0.081 |
| clang_scoped_inline | 19,576 | 161 | 0.041 |
| clang_scoped_pair | 27,952 | 224 | 0.079 |

Native references execute actual LLVM 20 scope declarations and valid scoped
memory metadata. The shifted-array case specifically permits aliasing across
iterations while keeping each iteration's accesses disjoint. Clang references
run at -O0/-O1; its -O0 inliner emits the checked-in declarations. Metadata is
validated before normalization and emits no glyph operation. Dominating
redeclarations, malformed metadata, invalid memory and infinite paths run only
through compiler/font checks. Commands and scope are recorded in
[noalias-scopes-validation.json](noalias-scopes-validation.json).

Immutable-memory regions (2026-11-10) add five fonts for local snapshots,
branch-specific ends, typed pointer storage and actual Clang C++ const statics.
[Measurements](invariant-regions.json) record twenty warmed native HarfBuzz
samples per font on Linux x86-64, Python 3.13.17, LLVM 20.1.8 and HarfBuzz 13.2.1.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| invariant_local | 10,996 | 67 | 0.020 |
| invariant_branch | 29,672 | 199 | 0.083 |
| invariant_pointer_copy | 6,404 | 36 | 0.008 |
| cpp_invariant_static | 33,808 | 266 | 0.128 |
| cpp_invariant_record | 26,600 | 204 | 0.104 |

Native raw-IR references execute actual LLVM 20 invariant intrinsics at scalar
widths i1–i128, along with variable/empty/overlapping regions and typed pointers.
Independent Clang C++ checks -O0/-O1 const-static initialization in fresh
processes so native state matches each new font shape. Descriptors stay opaque
and markers emit no memory operation; writes after an end remain valid. Invalid
descriptor uses, poison support diagnostics, invalid memory and infinite paths
run only through compiler/font checks. Commands and scope are recorded in
[invariant-regions-validation.json](invariant-regions-validation.json).

Binary32/binary64 bit operations (2026-11-10) add five fonts for exact sign
changes, all ten IEEE classes, vector storage and actual Clang integer wrappers.
[Measurements](floating-bits.json) record twenty warmed native HarfBuzz samples
per font on Linux x86-64, Python 3.13.17, LLVM 20.1.8 and HarfBuzz 13.2.1.

| New font | Bytes | Gates | Shape ms |
| --- | ---: | ---: | ---: |
| floating_bits32 | 22,516 | 179 | 0.079 |
| floating_bits64 | 38,304 | 313 | 0.202 |
| floating_storage | 11,732 | 71 | 0.022 |
| clang_floating_sign | 7,124 | 35 | 0.011 |
| clang_floating_class | 20,836 | 145 | 0.049 |

Native LLVM references use integer ABI wrappers so signaling/quiet NaNs and
payloads can be compared bit for bit. Independent Clang -O0/-O1 references
exercise the same C builtins. Tests cover signed zeros, infinities, normal and
subnormal boundaries, combined class masks, internal calls, vector storage and
reshaping, poison/freeze, retained contracts and pointer authority. Optional
normalization is bypassed for floating bit values because LLVM may introduce
floating comparisons outside this profile. Invalid floating entry types,
unsupported arithmetic/formats/flags and opaque pointer reinterpretations run
only through compiler/font checks. Commands and scope are recorded in
[floating-bits-validation.json](floating-bits-validation.json).
