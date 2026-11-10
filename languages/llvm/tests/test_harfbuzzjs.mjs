// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Independent HarfBuzzJS execution through the unmodified shared register ABI.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import * as hb from '../../shared/vendor/harfbuzzjs/index.mjs';
import {RegisterFont} from '../../shared/playground/runtime.mjs';

const assets = new URL('../fonts/', import.meta.url);
const octets = values => values.flatMap(n => Array.from({length:8}, (_,i) => String((n >> BigInt(i*8)) & 255n)));
const cases = {
  annotation_integer: [[['42'],'45'],[['0'],'3'],[['4294967295'],'2']],
  annotation_callback: [[['42','1'],'49'],[['42','0'],'127'],[['4294967295','1'],'6']],
  annotation_pointer_bytes: [[['42'],'42'],[['0'],'0'],[['4294967295'],'4294967295']],
  clang_annotated_value: [[['42'],'45'],[['0'],'3'],[['4294967295'],'2']],
  clang_annotated_variable: [[['42'],'47'],[['0'],'5'],[['4294967295'],'4']],
  clang_annotated_field: [[['42'],'49'],[['0'],'7'],[['4294967295'],'6']],
  dynamic_lifetime_last: [[['3','42'],'46'],[['0','0'],'1'],[['4294967295','4294967295'],'3']],
  branch_lifetime: [[['42','1'],'42'],[['19','0'],'7'],[['4294967295','1'],'4294967295']],
  loop_lifetime_sum: [[['10','3'],'46'],[['10','0'],'10'],[['4294967295','1'],'4294967295']],
  dynamic_lifetime_access: [[['4','42','0'],'42'],[['1','19','0'],'19']],
  clang_lifetime_last_reference: [[['3','42'],'46'],[['0','0'],'1']],
  clang_lifetime_loop_reference: [[['10','3'],'46'],[['10','0'],'10']],
  check_control_flags: [[['42'],'45'],[['0'],'7'],[['4294967295'],'4294967288']],
  allowed_ubsan_shift: [[['1','3'],'8'],[['42','0'],'42'],[['3','31'],'2147483648']],
  widenable_sum: [[['42','19'],'61'],[['4294967295','1'],'0'],[['0','0'],'0']],
  clang_allowed_check: [[['5'],'8'],[['0'],'3'],[['7'],'10']],
  clang_allowed_query: [[['5'],'6'],[['0'],'1'],[['4294967295'],'0']],
  fake_use_aggregate: [[['42'],'51'],[['0'],'9'],[['4294967295'],'8']],
  fake_use_pointer: [[['42','4294967295'],'42'],[['19','2'],'19'],[['0','0'],'0']],
  fake_use_guard: [[['42','0'],'42'],[['19','0'],'19']],
  clang_live_scalar: [[['42'],'120'],[['0'],'86'],[['4294967295'],'87']],
  clang_live_pointer: [[['42','1'],'49'],[['42','0'],'43'],[['4294967295','1'],'6']],
  constant_flags: [[['42'],'31'],[['0'],'53'],[['4294967295'],'4294967242']],
  sideeffect_count: [[['7'],'7'],[['0'],'7'],[['4294967295'],'7']],
  sideeffect_spin: [[['0'],'7']],
  clang_constant_dispatch: [[['5'],'8'],[['0'],'3'],[['4294967295'],'2']],
  clang_constant_literal: [[['5'],'47'],[['0'],'42'],[['4294967295'],'41']],
  clang_constant_pointer: [[['5'],'10'],[['0'],'5'],[['4294967295'],'4']],
  tls_exit_order: [[['3','1'],'10'],[['3','0'],'10'],[['4294967295','1'],'6']],
  tls_finalize_scope: [[['3'],'0'],[['4294967295'],'0'],[['0'],'0']],
  tls_nested_registration: [[['3'],'3'],[['4294967295'],'4294967295']],
  cpp_tls_order: [[['3','1'],'10'],[['3','0'],'10'],[['4294967295','1'],'6']],
  cpp_tls_shared: [[['5'],'1215'],[['0'],'710'],[['4294967295'],'609'],[['5'],'1215']],
  cpp_tls_trap: [[['5'],'6'],[['0'],'1'],[['4294967295'],'0']],
  vector_length32: [[['17'],'4'],[['3'],'3'],[['0'],'0'],[['4294967295'],'4']],
  vector_length128: [[['0','1'],'16'],[['15','0'],'15'],[['4294967296','0'],'16'],[['0','0'],'0']],
  vector_length_sum: [[['1','2','3','4','5','6','7','8','5'],'15'],[['1','2','3','4','5','6','7','8','0'],'0'],[['1','2','3','4','5','6','7','8','8'],'36'],[['1','2','3','4','5','6','7','8','4294967295'],'36']],
  clang_length_reference32: [[['17'],'4'],[['3'],'3'],[['0'],'0']],
  clang_length_reference128: [[['0','1'],'16'],[['15','0'],'15'],[['4294967296','0'],'16']],
  partial_sum: [[['100','200','1','2','4','8'],['105','210']],[['4294967295','0','1','2','0','3'],['0','5']]],
  partial_wrap: [[['7','1','2','1','1','1','1','1','1','1','1','1'],['2','4','5']]],
  partial_wide: [[['18446744073709551615','0','0','1','1','0','0','1','0','0','1','0'],['0','1','1','0']]],
  partial_poison_lane: [[['42'],'52'],[['4294967295'],'9']],
  partial_pointer: [[['42','19','0'],'42'],[['42','19','1'],'19']],
  clang_partial_reference: [[['100','200','1','2','4','8'],'187'],[['4294967295','0','1','2','0','3'],'5']],
  vp_search_first: [[['7','5','9','0','6','4'],'1'],[['7','5','9','0','4','4'],'2'],[['7','5','9','0','4','2'],'2'],[['7','5','9','0','15','0'],'0']],
  vp_search_wide: [[['0','0','0','1','7','0','6','3'],['1','0']],[['0','0','0','1','7','0','4','3'],['2','0']],[['0','0','0','1','7','0','4','2'],['2','0']]],
  vp_search_poison_tail: [[['7','15','1'],'0'],[['7','5','4'],'0'],[['0','5','4'],'4'],[['7','0','0'],'0']],
  clang_vp_search_reference: [[['7','5','9','0','6','4'],'1'],[['7','5','9','0','4','4'],'2'],[['0','0','0','0','15','3'],'3']],
  tls_chain: [[['5'],'1215'],[['0'],'710'],[['4294967295'],'609'],[['5'],'1215']],
  tls_offset: [[['1','5'],'1924'],[['0','5'],'1116']],
  clang_tls_accumulate: [[['5'],'1215'],[['0'],'710'],[['4294967295'],'609']],
  clang_tls_pointer: [[['1','5'],'11124'],[['0','5'],'11916'],[['1','5'],'11124']],
  clang_tls_callback: [[['5','1'],'3835'],[['5','0'],'1512'],[['0','1'],'300']],
  atomic_copy_pointer: [[['42'],'42'],[['4294967295'],'4294967295']],
  atomic_copy_wide: [[['42','19'],['42','19']],[['0','18446744073709551615'],['0','18446744073709551615']]],
  clang_atomic_copy_word: [[['506097522914230528','0'],'1229782938011435264'],[['506097522914230528','1'],'506097522914230528']],
  clang_atomic_move_word: [[['506097522914230528','0'],'216736831629295872'],[['506097522914230528','1'],'1374179596836406532']],
  clang_atomic_set_word: [[['506097522914230528','255','0'],'506097527158734847'],[['506097522914230528','255','1'],'18446744073709551615']],
  histogram_counts: [[['7','11','13','17','1','1','3','1','5','1','0','1','1'],['7','21','13','22']]],
  histogram_wrap: [[['7','1','2','3','0','0','0','3','3','1','1','1','1'],['0','1','2','6']]],
  histogram_pointer_bytes: [[['42','19','1','0'],'19'],[['42','19','0','1'],'19'],[['42','19','0','0'],'42']],
  clang_histogram_word: [[['286067463','16974081','5','13'],'369956103']],
  matrix_column_load: [[[...Array.from({length:12},(_,i)=>String(i+1)),'3'],['1','2','4','5','7','8']]],
  matrix_column_store: [[['1','2','3','4','5','6','3'],['1','2','99','3','4','99','5','6','99','99','99','99']]],
  matrix_i24_load: [[Array.from({length:16},(_,i)=>String(i)),['131328','328707','657672','855051']]],
  matrix_memory_pointer_bytes: [[['42'],'42'],[['4294967295'],'4294967295']],
  clang_matrix_padded_load: [[['1','2','3','4','5','6','1'],'230'],[['1','2','3','4','5','6','0'],'91']],
  clang_matrix_padded_store: [[['1','2','3','4','5','6'],'1011']],
  clang_matrix_memory_pipeline: [[['1','2','3','4','5','6'],'1286']],
  matrix_transpose: [[['1','2','3','4','5','6'],['1','3','5','2','4','6']]],
  matrix_multiply: [[['1','2','3','4','5','6','7','8','9','10','11','12'],['76','100','103','136']]],
  matrix_poison_row: [[['1'],'2'],[['3'],'4']],
  matrix_pointer_bytes: [[['42'],'42'],[['4294967295'],'4294967295']],
  clang_matrix_product: [[['1','2','3','4','5','6','7','8'],'602'],[['0','0','0','0','0','0','0','0'],'0']],
  clang_matrix_transpose: [[['1','2','3','4','5','6'],'86'],[['0','0','0','0','0','0'],'0']],
  clang_matrix_chain: [[['1','2','3','4','5','6'],'10001'],[['0','0','0','0','0','0'],'0']],
  vector_search_first: [[['0','0','5','0'],'2'],[['0','0','0','0'],'4'],[['1','0','0','0'],'0']],
  vector_search_match: [[['3','5','7','9','5','9','15'],'10'],[['3','5','7','9','5','9','7'],'2'],[['3','5','7','9','5','9','0'],'0']],
  vector_search_last: [[['3','5','7','9','5','42'],'7'],[['3','5','7','9','0','42'],'42'],[['3','5','7','9','15','42'],'9']],
  vector_search_callback: [[['10','5'],'70'],[['10','0'],'10'],[['10','2'],'5'],[['10','15'],'10']],
  vector_search_pointer_bits: [[['42','19','2'],'19'],[['42','19','0'],'42'],[['42','19','3'],'19']],
  clang_computed_table: [[['10','0'],'13'],[['10','1'],'15'],[['10','2'],'70'],[['10','3'],'6']],
  clang_computed_copy: [[['10','0'],'13'],[['10','1'],'15'],[['10','2'],'70'],[['10','3'],'6']],
  clang_computed_transfer: [[['10','1'],'19'],[['10','0'],'6']],
  clang_threaded_code: [[['10','36','2'],'56'],[['10','3','3'],'10'],[['10','0','3'],'22']],
  llvm_indirect_phi: [[['11','20','1'],'18'],[['11','20','0'],'17']],
  llvm_indirect_loop: [[['5'],'10'],[['0'],'0'],[['3'],'3']],
  llvm_indirect_label_bits: [[['10','1'],'17'],[['10','0'],'15']],
  vp_pointer_roundtrip: [[['10','20','3','2'],'30'],[['10','20','2','1'],'0'],[['4294967295','1','3','2'],'0']],
  vp_pointer_offset: [[['42','0','1','2'],'42'],[['42','4294967296','2','2'],'19']],
  vp_pointer_ordered: [[['3','5','3','2'],'1'],[['5','3','3','2'],'2'],[['3','5','3','0'],'0']],
  vp_pointer_poison_tail: [[['42','1','2'],'42'],[['42','3','1'],'42'],[['42','0','2'],'0']],
  vp_pointer_equality: [[['3','3','3','2'],'3'],[['3','5','3','2'],'0'],[['3','3','3','1'],'1']],
  vp_pointer_callback: [[['10','1','3','2'],'5'],[['10','0','3','2'],'13'],[['10','1','1','2'],'0']],
  cpp_nothrow_scalar: [[['3'],'6'],[['4294967295'],'4294967294']],
  cpp_nothrow_array: [[['3'],'43'],[['0'],'10']],
  cpp_nothrow_aligned: [[['3'],'6'],[['4294967295'],'4294967294']],
  cpp_nothrow_request: [[['0'],'1'],[['128'],'1'],[['129'],'7'],[['18446744073709551615'],'7']],
  cpp_placement_local: [[['3'],'6'],[['4294967295'],'4294967294']],
  cpp_placement_reuse: [[['3'],'34'],[['0'],'1'],[['4294967295'],'4294967286']],
  llvm_placement_callback: [[['42','1'],'42'],[['4294967295','0'],'4294967295']],
  llvm_nothrow_alignment: [[['42','64'],'42'],[['42','8589934592'],'7']],
  cpp_new_scalar: [[['3'],'6'],[['0'],'0'],[['4294967295'],'4294967294']],
  cpp_new_array: [[['3'],'43'],[['0'],'10'],[['4294967295'],'4294967295']],
  cpp_new_values: [[['10','2'],'17'],[['10','3'],'4294967285']],
  cpp_new_aligned: [[['3'],'6'],[['4294967295'],'4294967294']],
  cpp_new_aligned_array: [[['3'],'43'],[['0'],'10']],
  cpp_new_virtual_delete: [[['3','1'],'43'],[['3','0'],'3'],[['4294967295','1'],'4294967295']],
  llvm_new_zero: [[[],'1']],
  llvm_new_alignment: [[['42','64'],'42'],[['4294967295','4294967296'],'4294967295']],
  llvm_new_access: [[['42','0','0'],'42'],[['305419896','3','0'],'18']],
  clang_heap_escape: [[['10'],'27'],[['0'],'7'],[['4294967295'],'5']],
  clang_heap_calloc: [[['3','42'],'42'],[['0','42'],'0'],[['1','4294967295'],'4294967295']],
  clang_heap_resize: [[['10','1'],'27'],[['42','0'],'42'],[['4294967295','1'],'5']],
  clang_heap_shrink: [[['42'],'42'],[['4294967295'],'4294967295']],
  clang_heap_indirect: [[['42','0'],'42'],[['4294967295','1'],'4294967295']],
  clang_heap_pointer_copy: [[['42'],'42'],[['4294967295'],'4294967295']],
  llvm_heap_access: [[['42','0','0'],'42'],[['305419896','3','0'],'18']],
  llvm_heap_overflow: [[['9223372036854775808'],'1'],[['0'],'1'],[['1'],'0']],
  llvm_heap_zero_size: [[[],'1']],
  clang_tagged_data: [[['100','1'],'107'],[['0','2'],'2779096485'],[['0','3'],'4294967295']],
  clang_tagged_callback: [[['10','0'],'13'],[['10','1'],'5'],[['0','1'],'4294967291']],
  clang_byte_roundtrip: [[['42'],'42'],[['4294967295'],'4294967295']],
  clang_pointer_distance: [[['19'],'3'],[['15'],'15'],[['0'],'0']],
  clang_alignment_offset: [[['19'],'3'],[['15'],'15']],
  clang_numeric_bits: [[['18446744073709551615'],'18446744073709551615'],[['4294967296'],'4294967296']],
  clang_pointer_patch: [[['255'],'255'],[['65555'],'19']],
  llvm_virtual_offset: [[['42','3'],'42'],[['42','0'],'0']],
  llvm_pointer_mask: [[['42'],'42'],[['4294967295'],'4294967295']],
  llvm_vector_roundtrip: [[['1','2'],['1','2']],[['4294967295','0'],['4294967295','0']]],
  cpp_local_cleanup: [[['3','7'],'73'],[['0','2'],'20'],[['4294967295','1'],'9']],
  cpp_conditional_cleanup: [[['0','3','7'],'3'],[['1','3','7'],'73'],[['1','0','2'],'20']],
  cpp_scoped_cleanup: [[['1','3','7'],'3'],[['0','3','7'],'7'],[['1','4294967295','2'],'4294967295']],
  cpp_nested_cleanup: [[['3','7'],'373'],[['0','2'],'20'],[['4294967295','1'],'4294967205']],
  cpp_automatic_cleanup: [[['3'],'4'],[['0'],'7'],[['7'],'0']],
  llvm_dtor_order: [[['7'],'8'],[['0'],'1'],[['4294967295'],'0']],
  llvm_exit_order: [[['3','7'],'73'],[['0','2'],'20'],[['4294967295','1'],'9']],
  llvm_register_cleanup: [[['1','7'],'7'],[['0','7'],'0'],[['1','4294967295'],'4294967295']],
  clang_string_concat: [[['25185','25699'],'1684234849'],[['0','0'],'0'],[['25185','0'],'25185']],
  clang_string_nconcat: [[['25185','25699','1'],'6513249'],[['25185','25699','0'],'25185'],[['25185','25699','8'],'1684234849']],
  clang_checked_string_copy: [[['6513249','4'],'6513249'],[['0','1'],'0']],
  clang_checked_string_copy_end: [[['6513249','4'],'3'],[['0','1'],'0']],
  clang_checked_string_pad: [[['6513249','6','6'],'18446462598739354209'],[['0','0','0'],'18446744073709551615']],
  clang_checked_string_pad_end: [[['6513249','2','2'],'2'],[['6513249','8','8'],'3']],
  clang_checked_string_concat: [[['25185','25699','5'],'1684234849'],[['25185','0','3'],'25185']],
  clang_checked_string_nconcat: [[['25185','25699','1','4'],'6513249'],[['25185','25699','0','3'],'25185']],
  clang_string_first: [[['16908546','2'],'0'],[['16908546','0'],'4'],[['16908546','255'],'256']],
  clang_string_last: [[['16908546','2'],'2'],[['16908546','0'],'4'],[['16908546','258'],'2']],
  clang_string_copy: [[['16908546'],'18446742974214832386'],[['0'],'18446744073709551360'],[['18446744073709551615'],'18446744073709551615']],
  clang_string_copy_end: [[['16908546'],'4'],[['0'],'0'],[['18446744073709551615'],'8']],
  clang_string_pad: [[['16908546','7'],'18374686479688532226'],[['16908546','0'],'18446744073709551615'],[['0','8'],'0']],
  clang_string_pad_end: [[['16908546','3'],'3'],[['16908546','8'],'4'],[['0','8'],'0']],
  vp_strided_sum: [[['578437695752307201','1','5','3'],'12'],[['578437695752307201','0','15','4'],'16'],[['18446744073709551615','1','15','0'],'0']],
  clang_strided_sum: [[['578437695752307201','1','5','3'],'12'],[['578437695752307201','0','15','4'],'16'],[['18446744073709551615','1','15','0'],'0']],
  rust_strided_sum: [[['578437695752307201','1','5','3'],'12'],[['578437695752307201','0','15','4'],'16'],[['18446744073709551615','1','15','0'],'0']],
  vp_strided_store: [[['67305985','2','15','4'],'1024'],[['67305985','1','15','4'],'16909060'],[['4294967295','0','15','0'],'0']],
  clang_strided_store: [[['67305985','2','15','4'],'1024'],[['67305985','1','15','4'],'16909060'],[['4294967295','0','15','0'],'0']],
  rust_strided_store: [[['67305985','2','15','4'],'1024'],[['67305985','1','15','4'],'16909060'],[['4294967295','0','15','0'],'0']],
  vp_strided_call: [[['10','1','1'],'13'],[['10','0','1'],'50'],[['4294967295','1','3'],'2']],
  clang_strided_call: [[['10','1','1'],'13'],[['10','0','1'],'50'],[['4294967295','1','3'],'2']],
  rust_strided_call: [[['10','1','1'],'13'],[['10','0','1'],'50'],[['4294967295','1','3'],'2']],
  vp_mem_tail: [[['67305985','5','3'],'4'],[['4294967295','15','4'],'1020'],[['1','15','0'],'0']],
  clang_vp_mem_tail: [[['67305985','5','3'],'4'],[['4294967295','15','4'],'1020'],[['1','15','0'],'0']],
  rust_vp_mem_tail: [[['67305985','5','3'],'4'],[['4294967295','15','4'],'1020'],[['1','15','0'],'0']],
  vp_mem_scatter: [[['67305985','16843009','15','4'],'1024'],[['67305985','50462976','5','3'],'196609'],[['4294967295','0','15','0'],'0']],
  clang_vp_mem_scatter: [[['67305985','16843009','15','4'],'1024'],[['67305985','50462976','5','3'],'196609'],[['4294967295','0','15','0'],'0']],
  rust_vp_mem_scatter: [[['67305985','16843009','15','4'],'1024'],[['67305985','50462976','5','3'],'196609'],[['4294967295','0','15','0'],'0']],
  vp_mem_call: [[['10','66051','15','4','1'],'13'],[['10','66051','1','4','0'],'8'],[['10','66051','15','0','1'],'0']],
  clang_vp_mem_call: [[['10','66051','15','4','1'],'13'],[['10','66051','1','4','0'],'8'],[['10','66051','15','0','1'],'0']],
  rust_vp_mem_call: [[['10','66051','15','4','1'],'13'],[['10','66051','1','4','0'],'8'],[['10','66051','15','0','1'],'0']],
  vp_dot: [[['67305985','134678021','5','4','7'],'33'],[['4294967295','4294967295','15','4','0'],'260100'],[['1','2','0','4','99'],'99']],
  clang_vp_dot: [[['67305985','134678021','5','4','7'],'33'],[['4294967295','4294967295','15','4','0'],'260100'],[['1','2','0','4','99'],'99']],
  rust_vp_dot: [[['67305985','134678021','5','4','7'],'33'],[['4294967295','4294967295','15','4','0'],'260100'],[['1','2','0','4','99'],'99']],
  vp_divsum: [[['673059850','196610','5','4','7'],'22'],[['4294967295','0','0','4','99'],'99'],[['4294967295','0','15','0','7'],'7']],
  clang_vp_divsum: [[['673059850','196610','5','4','7'],'22'],[['4294967295','0','0','4','99'],'99'],[['4294967295','0','15','0','7'],'7']],
  rust_vp_divsum: [[['673059850','196610','5','4','7'],'22'],[['4294967295','0','0','4','99'],'99'],[['4294967295','0','15','0','7'],'7']],
  vp_choose: [[['67305985','134678021','5','3'],'134415873'],[['1','2','15','4'],'1'],[['1','2','15','0'],'2']],
  clang_vp_choose: [[['67305985','134678021','5','3'],'134415873'],[['1','2','15','4'],'1'],[['1','2','15','0'],'2']],
  rust_vp_choose: [[['67305985','134678021','5','3'],'134415873'],[['1','2','15','4'],'1'],[['1','2','15','0'],'2']],
  vector_active_tail: [[['2','3','5','7','3'],'13'],[['2','3','5','7','4'],'23'],[['2','3','5','7','0'],'0']],
  rust_active_tail: [[['2','3','5','7','3'],'13'],[['2','3','5','7','4'],'23'],[['2','3','5','7','0'],'0']],
  vector_window_checksum: [[['67305985','134678021'],'85'],[['0','0'],'0'],[['4294967295','4294967295'],'240']],
  rust_window_checksum: [[['67305985','134678021'],'85'],[['0','0'],'0'],[['4294967295','4294967295'],'240']],
  clang_shape_mix: [[['1','2','3','4'],'64'],[['4294967295','4294967295','4294967295','4294967295'],'4294967267']],
  rust_shape_mix: [[['1','2','3','4'],'64'],[['4294967295','4294967295','4294967295','4294967295'],'4294967267']],
  clang_library_copy: [[['3','72623859790382856','4'],'84281096'],[['0','72623859790382856','8'],'72623859790382856']],
  rust_library_copy: [[['3','72623859790382856','4'],'84281096'],[['0','72623859790382856','8'],'72623859790382856']],
  clang_library_equal: [[['1','255','127','0'],'1'],[['1','255','127','1'],'0'],[['0','4294967295','4294967295','8'],'1']],
  rust_library_equal: [[['1','255','127','0'],'1'],[['1','255','127','1'],'0'],[['0','4294967295','4294967295','8'],'1']],
  clang_library_length: [[['0','66051'],'3'],[['1','66051'],'99'],[['1','0'],'0']],
  rust_library_length: [[['0','66051'],'3'],[['1','66051'],'99'],[['1','0'],'0']],
  clang_library_fill: [[['1','0','42','3'],'8355711'],[['0','0','42','2'],'10794'],[['1','0','4294967295','1'],'170']],
  rust_library_fill: [[['1','0','42','3'],'8355711'],[['0','0','42','2'],'10794'],[['1','0','4294967295','1'],'170']],
  clang_ubsan_sum: [[['7','35'],'42'],[['4294967295','1'],'0']],
  clang_ubsan_shift: [[['3','4'],'48'],[['0','31'],'0']],
  clang_guarded_mix: [[['7','10'],'28'],[['0','0'],'7']],
  clang_checked_call: [[['1','7','10'],'37'],[['0','11','10'],'30']],
  clang_prefetched: [[['2','100'],'107'],[['3','4294967289'],'4']],
  rust_abort_guard: [[['7','10'],'31'],[['4294967295','4294967295'],'4294967292']],
  rust_checked_call: [[['1','7','10'],'40'],[['0','11','10'],'1']],
  cpp_virtual_dispatch: [[['1','7','10'],'17'],[['0','7','10'],'13']],
  cpp_virtual_reconstruct: [[['7','3','10'],'26'],[['4294967295','2147483648','1'],'2147483649']],
  clang_fixed_mul: [[['128','192'],'192'],[['65408','192'],'65344']],
  clang_fixed_div: [[['192','256'],'96'],[['65344','256'],'65440']],
  clang_fixed_sat_mul: [[['30000','512'],'32767'],[['35536','512'],'32768']],
  clang_fixed_sat_div: [[['30000','1'],'32767'],[['35536','1'],'32768']],
  clang_fixed_fraction_mul: [[['127','127'],'126'],[['255','64'],'255']],
  clang_fixed_unsigned_fraction_mul: [[['255','255'],'254'],[['128','128'],'64']],
  fixed_vector: [[['64','127','32','32'],['127','127']],[['16','224','32','16'],['32','224']]],
  fixed_wide_div: [[['13'],['2147483648','0']],[['-13'],['18446744071562067968','18446744073709551615']]],
  cpp_guarded_constructor: [[['5'],'22'],[['4294967295'],'16']],
  cpp_guarded_dispatch: [[['1','10'],'19'],[['0','10'],'13']],
  cpp_local_once: [[['7','99'],'120259084316'],[['0','99'],'30064771079']],
  cpp_local_conditional: [[['0','7','99'],'304'],[['1','7','99'],'28']],
  cpp_local_counts: [[['7','99'],'1'],[['0','4294967295'],'1']],
  cpp_local_nested: [[['7','99'],'167503724583'],[['0','99'],'77309411346']],
  guard_retry: [[['1','1'],'16842759'],[['0','0'],'16842757']],
  max: [[['-5','-2'],'4294967294'], [['2147483648','2147483647'],'2147483647']],
  clang_max: [[['-9','7'],'7']],
  clang_mix: [[['10','20'],'93']],
  clang_indexed: [[['2','100'],'111'], [['3','100'],'103']],
  clang_loop: [[['5'],'10']],
  loop: [[['0'],'0'], [['6'],'15']],
  memory: [[['3','4276993775'],'4276993775']],
  rust_max: [[['-7','4'],'4']],
  rust_mix: [[['2','3'],'643']],
  clang_lookup: [[['2'],'7'],[['4294967295'],'11']],
  clang_copied: [[['2','100'],'110']],
  clang_checked_add: [[['4294967295','1'],'4294967296'],[['12','30'],'42']],
  clang_checked_mul: [[['2147483647','2'],'8589934590']],
  rust_lookup: [[['2'],'7'],[['4294967295'],'11']],
  rust_checked_add: [[['4294967295','1'],'4294967296'],[['12','30'],'42']],
  rust_checked_mul: [[['2147483647','2'],'8589934590']],
  clang_sat_add: [[['4294967295','1'],'4294967295']],
  clang_sat_sub: [[['-2147483648','1'],'2147483648']],
  clang_global_calls: [[['1','100'],'108'],[['1','100'],'108']],
  clang_pointer_table: [[['1','100'],'111'],[['0','0'],'11']],
  clang_pointer_copy: [[['1','100'],'101'],[['0','100'],'100']],
  rust_sat_add: [[['4294967295','1'],'4294967295']],
  rust_sat_sub: [[['-2147483648','1'],'2147483648']],
  rust_global_calls: [[['1','100'],'108'],[['1','100'],'108']],
  rust_pointer_table: [[['1','100'],'111'],[['0','0'],'11']],
  rust_pointer_copy: [[['1','100'],'101'],[['0','100'],'100']],
  clang_dispatch: [[['2','10','3'],'31'],[['1','10','3'],'29']],
  clang_dispatch_twice: [[['3','10','3'],'14'],[['3','10','3'],'14']],
  clang_copied_dispatch: [[['1','10','3'],'29']],
  clang_ctor_callback: [[['10','3'],'31']],
  clang_constructors: [[['5'],'27'],[['0'],'22']],
  rust_dispatch: [[['2','10','3'],'31'],[['1','10','3'],'29']],
  rust_dispatch_twice: [[['3','10','3'],'14'],[['3','10','3'],'14']],
  rust_copied_dispatch: [[['1','10','3'],'29']],
  rust_ctor_callback: [[['10','3'],'31']],
  alias_table: [[['1','50'],'37'],[['0','50'],'63']],
  rust_aliases: [[['1','4294967295'],'6'],[['0','35'],'42']],
  rust_merged_aliases: [[['0','35'],'42'],[['1','4294967295'],'6']],
  rust_alias_entry: [[['35'],'42'],[['4294967295'],'6']],
  clang_triple: [[['10','3'],['13','9','7']],[['0','1'],['1','1','18446744073709551615']]],
  clang_triple_callback: [[['1','10','3'],['13','9','18446744073709551609']],[['0','10','3'],['13','9','7']]],
  clang_triple_calls: [[['10','3'],'26']],
  clang_byval: [[['13','9','7'],'26'],[['0','0','0'],'7']],
  clang_byval_calls: [[['10','3'],'26']],
  rust_triple: [[['10','3'],octets([13n,9n,7n])],[['0','1'],octets([1n,1n,(1n<<64n)-1n])]],
  rust_triple_calls: [[['10','3'],'26']],
  rust_triple_callback: [[['1','10','3'],octets([13n,9n,(1n<<64n)-7n])],[['0','10','3'],octets([13n,9n,7n])]],
  clang_swap64: [[['81985529216486895'],'17279655951921914625'],[['1'],'72057594037927936']],
  clang_hinted_bits: [[['19088743'],'1732584193'],[['19088742'],'1721943168']],
  clang_assumed_bits: [[['19088743'],'2179458945'],[['1'],'2164260864']],
  rust_reverse32: [[['19088743'],'3869426816'],[['1'],'2147483648']],
  rust_hinted_bits: [[['19088743'],'1732584193'],[['19088742'],'1721943168']],
  rust_assumed_bits: [[['19088743'],'2179458945'],[['1'],'2164260864']],
  clang_bool_contract: [[['1','100'],'111'],[['0','100'],'107']],
  clang_aligned_contract: [[['2','100'],'111'],[['3','100'],'117']],
  clang_offset_contract: [[['3','100'],'111'],[['0','100'],'103']],
  rust_bool_contract: [[['0','100'],'107'],[['1','100'],'111']],
  rust_reference_contract: [[['1','100'],'129'],[['0','100'],'113']],
  range_guard: [[['0'],'0'],[['255'],'255'],[['254'],'254'],[['1'],'1']],
  dynamic_stack: [[['1','7'],'7'],[['8','100'],'100'],[['16','255'],'255']],
  clang_vla: [[['3','100'],'107'],[['0','100'],'101']],
  clang_vla_scoped: [[['3','100'],'110'],[['0','100'],'107']],
  clang_dynamic_objectsize: [[['3','2'],'5'],[['0','3'],'1']],
  clang_checked_copy: [[['8','100'],'103'],[['0','100'],'100']],
  clang_checked_move: [[['7','100'],'1893'],[['0','100'],'2150']],
  clang_checked_set: [[['8','42'],'10794'],[['1','255'],'255'],[['0','255'],'0']],
  clang_bit33: [[['8589934591','1','32'],'1'],[['4294967296','0','0'],'0']],
  clang_optimized_sum: [[['4294967295'],'2147483649'],[['5'],'10'],[['0'],'0']],
  clang_wide_add: [[['18446744073709551615','0','1','0'],['0','1']],
    [['18446744073709551615','18446744073709551615','1','0'],['0','0']]],
  rust_wide_rotate: [[['1','0','65'],['0','2']],[['0','1','64'],['1','0']]],
  rust_wide_saturate: [[['18446744073709551615','18446744073709551615','1','0'],['18446744073709551615','18446744073709551615']],
    [['18446744073709551615','0','1','0'],['0','1']]],
  vector_shuffle: [[['1','2','3','4'],['5','5','5','5']],[['255','0','128','1'],['2','130','3','3']]],
  vector_lane: [[['10','20','30','40','0'],'10'],[['10','20','30','40','3'],'40']],
  clang_vector_mix: [[['1','2','3','4','2'],'15'],[['1','2','3','4','0'],'0']],
  clang_vector_reduce: [[['1','2','3','4'],'10'],[['4294967295','1','0','0'],'0']],
  clang_vector_loop: [[['1','2','3','4'],'10'],[['0','0','0','0'],'0']],
  rust_vector_map: [[['1','2','3','4','6'],'1152'],[['1','2','3','4','7'],'1536']],
  rust_vector_sum: [[['1','2','3','4'],'60'],[['4294967295','1','0','0'],'0']],
  packed_word: [[['287454020','5'],'8772'],[['287454020','15'],'287454020'],[['287454020','240'],'0']],
  expanded_word: [[['287454020','5','170'],'2855512644'],[['287454020','0','170'],'2863311530']],
  masked_tail: [[['4660','2'],'4660'],[['4660','1'],'52'],[['4660','0'],'0']],
  vector_compress: [[['10','20','30','40','1','0','1','0','100','101','102','103'],['10','30','102','103']],
    [['10','20','30','40','0','1','0','1','100','101','102','103'],['20','40','102','103']]],
  clang_masked_sum: [[['7','11','13','17','3'],'31'],[['7','11','13','17','4'],'48'],[['7','11','13','17','0'],'0']],
  rust_packed_word: [[['287454020','5'],'8772'],[['287454020','15'],'287454020']],
  rust_expanded_word: [[['287454020','5','170'],'2855512644'],[['287454020','0','170'],'2863311530']],
  gather_values: [[['7','11','13','17','66051','5'],['17','0','11','0']],
    [['7','11','13','17','255','0'],['0','0','0','0']]],
  scatter_values: [[['7','11','13','17','16843009','15'],['0','17','0','0']],
    [['7','11','13','17','255','0'],['0','0','0','0']]],
  gathered_call: [[['10','66051','15','1'],'13'],[['10','66051','0','1'],'0']],
  compressed_call: [[['10','5','1'],'13'],[['10','5','2'],'0']],
  clang_gather_sum: [[['7','11','13','17','66051','4'],'48'],[['7','11','13','17','66051','2'],'30']],
  rust_gathered_call: [[['10','66051','15','1'],'13'],[['10','66051','0','1'],'0']],
  rust_compressed_call: [[['10','5','1'],'13'],[['10','5','2'],'0']],
  clang_byte_order: [[['255','128','8'],'1'],[['128','255','8'],'4294967295'],[['255','128','0'],'0']],
  clang_byte_find: [[['72623859790382856','5','8'],'5'],[['72623859790382856','9','8'],'256'],[['255','511','1'],'255']],
  clang_byte_length: [[['72623842610513672'],'4'],[['18446744073709551615'],'8'],[['0'],'0']],
  clang_byte_bounded_length: [[['18446744073709551615','3'],'3'],[['0','9'],'0']],
  clang_string_order: [[['257','258'],'4294967295'],[['258','257'],'1'],[['65536','0'],'0']],
  rust_byte_equal: [[['18446744073709551615','18446744073709551615','8'],'1'],[['255','128','8'],'0'],[['255','128','0'],'1']],
  rust_byte_order: [[['255','128','8'],'1'],[['128','255','8'],'4294967295'],[['255','128','0'],'0']],
  rust_byte_find: [[['72623859790382856','5','8'],'5'],[['72623859790382856','9','8'],'256']],
  cpp_template_max: [[['7','11'],'18'],[['4294967295','0'],'16']],
  cpp_inline_constructor: [[['5'],'22'],[['4294967295'],'16'],[['5'],'22']],
  cpp_template_dispatch: [[['1','10'],'19'],[['0','10'],'13']],
  cpp_template_state: [[['10'],'26'],[['10'],'26'],[['4294967295'],'4']],
  odr_dispatch: [[['10','1'],'34'],[['10','0'],'34'],[['4294967295','1'],'12']],
  odr_alias_entry: [[['5'],'12'],[['4294967295'],'6']],
  clang_atomic_sequence: [[['7','5','3'],'64424509447'],[['4294967295','1','0'],'4294967295']],
  clang_atomic_compare: [[['7','7','99'],'427349245959'],[['7','8','99'],'30064771079']],
  clang_atomic_retry: [[['4294967295','2'],'1'],[['7','5'],'12']],
  rust_atomic_sequence: [[['7','5','3'],'64424509447'],[['4294967295','1','0'],'4294967295']],
  rust_atomic_compare: [[['7','7','99'],'427349245959'],[['7','8','99'],'30064771079']],
  rust_atomic_retry: [[['4294967295','2'],'1'],[['7','5'],'12']],
  atomic_dispatch: [[['1','10'],'63'],[['0','10'],'0'],[['1','4294967295'],'4294967289']],
};
for (const [name, inputs] of Object.entries(cases)) {
  test(name + ': LLVM font computes with browser HarfBuzz', async () => {
    const bytes = await readFile(new URL(name+'.ttf',assets));
    const manifest = JSON.parse(await readFile(new URL(name+'.json',assets)));
    const font = await RegisterFont.create(hb,bytes,manifest);
    for (const [args,expected] of inputs) {
      const results = font.invoke(args).results;
      if (Array.isArray(expected)) assert.deepEqual(results.map(value => value.unsigned),expected);
      else assert.equal(results[0].unsigned,expected);
    }
    assert.throws(() => font.invoke(inputs[0][0],false), {name:'IncompleteShaping'});
    if (name==='cpp_automatic_cleanup') {
      assert.throws(() => font.invoke(['4294967295']), {name:'WasmTrap',message:'explicit_trap'});
      assert.equal(font.invoke(['3']).results[0].unsigned,'4');
    }
    if (name.startsWith('clang_checked_string_')) {
      const overflowing = [...inputs[0][0]];
      overflowing[overflowing.length-1] = String(BigInt(overflowing.at(-1))-1n);
      assert.throws(() => font.invoke(overflowing), {name:'WasmTrap',message:'buffer_overflow'});
    }
    if (name==='vp_pointer_offset') {
      for (const offset of ['4','4294967296']) {
        assert.throws(() => font.invoke(['42',offset,'3','2']), {name:'WasmTrap',message:'invalid_memory'});
      }
      assert.equal(font.invoke(['42','0','1','2']).results[0].unsigned,'42');
    }
    if (name==='vp_pointer_poison_tail') {
      assert.throws(() => font.invoke(['42','3','2']), {name:'WasmTrap',message:'invalid_memory'});
      assert.equal(font.invoke(['42','1','2']).results[0].unsigned,'42');
    }
    if (name==='vp_pointer_roundtrip') {
      assert.throws(() => font.invoke(['10','20','3','3']), {name:'WasmTrap',message:'undefined_behavior'});
      assert.equal(font.invoke(['10','20','3','2']).results[0].unsigned,'30');
    }
    if (name==='llvm_nothrow_alignment') {
      assert.throws(() => font.invoke(['42','3']), {name:'WasmTrap',message:'undefined_behavior'});
      assert.equal(font.invoke(['42','64']).results[0].unsigned,'42');
    }
    if (name==='cpp_nothrow_request') {
      assert.equal(font.invoke(['129']).results[0].unsigned,'7');
      assert.equal(font.invoke(['4']).results[0].unsigned,'1');
    }
    if (name==='llvm_new_access') {
      for (const inputs of [['42','4','0'],['42','0','1']]) {
        assert.throws(() => font.invoke(inputs), {name:'WasmTrap',message:'invalid_memory'});
      }
      assert.equal(font.invoke(['42','0','0']).results[0].unsigned,'42');
    }
    if (name==='llvm_new_alignment') {
      assert.throws(() => font.invoke(['42','3']), {name:'WasmTrap',message:'undefined_behavior'});
      assert.throws(() => font.invoke(['42','8589934592']), {name:'ExecutionBoundExceeded',message:'heap_alignment'});
      assert.equal(font.invoke(['42','64']).results[0].unsigned,'42');
    }
    if (name==='llvm_heap_access') {
      for (const inputs of [['42','4','0'],['42','0','1']]) {
        assert.throws(() => font.invoke(inputs), {name:'WasmTrap',message:'invalid_memory'});
      }
      assert.equal(font.invoke(['42','0','0']).results[0].unsigned,'42');
    }
    if (name==='llvm_heap_overflow') {
      assert.throws(() => font.invoke(['2']), {name:'ExecutionBoundExceeded',message:'heap_alloc_bytes'});
      assert.equal(font.invoke(['1']).results[0].unsigned,'0');
    }
    if (name==='llvm_virtual_offset') {
      for (const offset of ['8','4294967296']) {
        assert.throws(() => font.invoke(['42',offset]), {name:'WasmTrap',message:'invalid_memory'});
      }
      assert.equal(font.invoke(['42','3']).results[0].unsigned,'42');
    }
    if (name==='loop') {
      assert.throws(() => font.invoke(['15']), {name:'ExecutionBoundExceeded',message:'block_steps'});
    }
    if (name==='llvm_indirect_loop') {
      assert.throws(() => font.invoke(['20']), {name:'ExecutionBoundExceeded',message:'block_steps'});
      assert.equal(font.invoke(['5']).results[0].unsigned,'10');
    }
    if (name==='matrix_poison_row') {
      for (const lane of ['0','2']) {
        assert.throws(() => font.invoke([lane]), {name:'WasmTrap',message:'poison_result'});
      }
      assert.equal(font.invoke(['3']).results[0].unsigned,'4');
    }
    if (name==='histogram_pointer_bytes') {
      assert.throws(() => font.invoke(['42','19','1','1']), {name:'WasmTrap',message:'invalid_memory'});
      assert.equal(font.invoke(['42','19','0','0']).results[0].unsigned,'42');
    }
    if (name==='tls_offset') {
      for (const index of ['2','4294967295']) {
        assert.throws(() => font.invoke([index,'5']), {name:'WasmTrap',message:'invalid_memory'});
      }
      assert.equal(font.invoke(['1','5']).results[0].unsigned,'1924');
    }
    if (name==='vp_search_first') {
      assert.throws(() => font.invoke(['7','5','9','0','15','5']), {name:'WasmTrap',message:'undefined_behavior'});
      assert.equal(font.invoke(['7','5','9','0','6','4']).results[0].unsigned,'1');
    }
    if (name==='partial_pointer') {
      assert.throws(() => font.invoke(['42','19','2']), {name:'WasmTrap',message:'invalid_memory'});
      assert.equal(font.invoke(['42','19','0']).results[0].unsigned,'42');
    }
    if (name==='cpp_tls_trap') {
      assert.throws(() => font.invoke(['13']), {name:'WasmTrap',message:'explicit_trap'});
      assert.equal(font.invoke(['5']).results[0].unsigned,'6');
    }
    if (name==='sideeffect_spin') {
      assert.throws(() => font.invoke(['1']), {name:'ExecutionBoundExceeded',message:'block_steps'});
      assert.equal(font.invoke(['0']).results[0].unsigned,'7');
    }
    if (name==='fake_use_guard') {
      assert.throws(() => font.invoke(['42','1']), {name:'WasmTrap',message:'undefined_behavior'});
      assert.equal(font.invoke(['19','0']).results[0].unsigned,'19');
    }
    if (name==='allowed_ubsan_shift') {
      for (const shift of ['32','255','4294967295']) {
        assert.throws(() => font.invoke(['1',shift]), {name:'WasmTrap',message:'ubsantrap'});
      }
      assert.equal(font.invoke(['1','3']).results[0].unsigned,'8');
    }
    if (name==='clang_allowed_check') {
      for (const x of ['8','255','4294967295']) {
        assert.throws(() => font.invoke([x]), {name:'WasmTrap',message:'explicit_trap'});
      }
      assert.equal(font.invoke(['5']).results[0].unsigned,'8');
    }
    if (name==='dynamic_lifetime_access') {
      for (const args of [['0','42','0'],['1','42','1']]) {
        assert.throws(() => font.invoke(args), {name:'WasmTrap',message:'invalid_memory'});
      }
      assert.throws(() => font.invoke(['5','42','0']), {name:'ExecutionBoundExceeded',message:'dynamic_alloca_bytes'});
      assert.equal(font.invoke(['1','19','0']).results[0].unsigned,'19');
    }
    if (name==='vp_search_poison_tail') {
      for (const args of [['7','2','2'],['7','15','4']]) {
        assert.throws(() => font.invoke(args), {name:'WasmTrap',message:'poison_result'});
      }
      assert.equal(font.invoke(['7','15','1']).results[0].unsigned,'0');
    }
    if (name==='histogram_counts') {
      assert.throws(() => font.invoke(['7','11','13','17','4','1','3','1','5','1','0','0','0']), {name:'WasmTrap',message:'invalid_memory'});
      assert.deepEqual(font.invoke(['7','11','13','17','4','1','3','1','5','0','0','0','0']).results.map(r=>r.unsigned),['7','11','13','17']);
    }
    if (name==='matrix_column_load' || name==='matrix_column_store') {
      const values=Array.from({length:name==='matrix_column_load'?12:6},(_,i)=>String(i+1));
      for (const stride of ['0','1']) {
        assert.throws(() => font.invoke([...values,stride]), {name:'WasmTrap',message:'undefined_behavior'});
      }
      assert.throws(() => font.invoke([...values,'6']), {name:'WasmTrap',message:'invalid_memory'});
      assert.equal(font.invoke([...values,'3']).results[0].unsigned,'1');
    }
    if (name.endsWith('_assumed_bits')) {
      assert.throws(() => font.invoke(['0']), {name:'WasmTrap',message:'undefined_behavior'});
    }
    if (name==='range_guard') {
      assert.throws(() => font.invoke(['42']), {name:'WasmTrap',message:'poison_result'});
    }
    if (name==='clang_ubsan_sum') {
      assert.throws(() => font.invoke(['2147483647','1']), {name:'WasmTrap',message:'ubsantrap'});
    }
    if (name==='clang_ubsan_shift') {
      assert.throws(() => font.invoke(['1','32']), {name:'WasmTrap',message:'ubsantrap'});
    }
    if (name==='clang_guarded_mix' || name==='clang_checked_call') {
      assert.throws(() => font.invoke(name==='clang_checked_call'?['1','11','10']:['11','10']), {name:'WasmTrap',message:'explicit_trap'});
    }
    if (name==='rust_abort_guard' || name==='rust_checked_call') {
      assert.throws(() => font.invoke(name==='rust_checked_call'?['1','11','10']:['11','10']), {name:'WasmTrap',message:'abort'});
    }
    if (name==='clang_fixed_mul') {
      assert.throws(() => font.invoke(['30000','512']), {name:'WasmTrap',message:'undefined_behavior'});
    }
    if (name==='clang_fixed_div' || name==='clang_fixed_sat_div') {
      assert.throws(() => font.invoke(['192','0']), {name:'WasmTrap',message:'undefined_behavior'});
    }
    if (name==='vector_lane') {
      assert.throws(() => font.invoke(['10','20','30','40','4']), {name:'WasmTrap',message:'poison_result'});
    }
    if (name==='masked_tail') {
      assert.throws(() => font.invoke(['4660','3']), {name:'WasmTrap',message:'invalid_memory'});
    }
    if (['gather_values','scatter_values'].includes(name)) {
      assert.throws(() => font.invoke(['7','11','13','17','255','1']), {name:'WasmTrap',message:'invalid_memory'});
    }
    if (name==='dynamic_stack') {
      assert.throws(() => font.invoke(['17','7']), {name:'ExecutionBoundExceeded',message:'dynamic_alloca_bytes'});
      assert.throws(() => font.invoke(['0','7']), {name:'WasmTrap',message:'invalid_memory'});
    }
    if (['clang_checked_copy','clang_checked_move','clang_checked_set'].includes(name)) {
      assert.throws(() => font.invoke([name==='clang_checked_move'?'8':'9','42']),
        {name:'WasmTrap',message:'buffer_overflow'});
    }
  });
}
