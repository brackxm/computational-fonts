#!/usr/bin/env python3
# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Rebuild demonstration fonts and benchmark actual HarfBuzz shaping."""
import argparse
import json
from pathlib import Path
import platform
import statistics
import time

from llvmlite import binding as llvm
from llvmfont import build, Limits
from fontcircuit.runtime import NativeFont
from fontcircuit import harfbuzz


HERE = Path(__file__).resolve().parent
DEMOS = [
    ('matrix_column_load','matrix-memory.ll','matrix_column_load',tuple(range(1,13))+(3,),(1,2,4,5,7,8)),
    ('matrix_column_store','matrix-memory.ll','matrix_column_store',(1,2,3,4,5,6,3),(1,2,99,3,4,99,5,6,99,99,99,99)),
    ('matrix_i24_load','matrix-memory.ll','matrix_i24_load',tuple(range(16)),(0x020100,0x050403,0x0a0908,0x0d0c0b)),
    ('matrix_memory_pointer_bytes','matrix-memory-addresses.ll','matrix_memory_pointer_bytes',(42,),42),
    ('clang_matrix_padded_load','clang-matrix-memory.ll','matrix_padded_load',(1,2,3,4,5,6,1),230),
    ('clang_matrix_padded_store','clang-matrix-memory.ll','matrix_padded_store',(1,2,3,4,5,6),1011),
    ('clang_matrix_memory_pipeline','clang-matrix-memory.ll','matrix_memory_pipeline',(1,2,3,4,5,6),1286),
    ('matrix_transpose','matrices.ll','transpose_rectangular',(1,2,3,4,5,6),(1,3,5,2,4,6)),
    ('matrix_multiply','matrices.ll','multiply_rectangular',(1,2,3,4,5,6,7,8,9,10,11,12),(76,100,103,136)),
    ('matrix_poison_row','matrices.ll','matrix_poison_row',(1,),2),
    ('matrix_pointer_bytes','matrix-byte-copy.ll','matrix_pointer_bytes',(42,),42),
    ('clang_matrix_product','clang-matrices.ll','matrix_product',(1,2,3,4,5,6,7,8),602),
    ('clang_matrix_transpose','clang-matrices.ll','matrix_transpose',(1,2,3,4,5,6),86),
    ('clang_matrix_chain','clang-matrices.ll','matrix_chain',(1,2,3,4,5,6),10001),
    ('vector_search_first','vector-search.ll','search_first',(0,0,5,0),2),
    ('vector_search_match','vector-search.ll','search_match',(3,5,7,9,5,9,15),10),
    ('vector_search_last','vector-search.ll','search_last',(3,5,7,9,5,42),7),
    ('vector_search_callback','vector-search.ll','search_callback',(10,5),70),
    ('vector_search_pointer_bits','vector-search-addresses.ll','search_pointer_bits',(42,19,2),19),
    ('clang_computed_table','clang-computed-goto.ll','computed_table',(10,1),15),
    ('clang_computed_copy','clang-computed-goto.ll','computed_copy',(10,2),70),
    ('clang_computed_transfer','clang-computed-goto.ll','computed_transfer',(10,1),19),
    ('clang_threaded_code','clang-computed-goto.ll','threaded_code',(10,36,2),56),
    ('llvm_indirect_phi','indirect-branch.ll','indirect_phi',(11,20,1),18),
    ('llvm_indirect_loop','indirect-branch.ll','indirect_loop',(5,),10),
    ('llvm_indirect_label_bits','indirect-label-bits.ll','indirect_label_bits',(10,1),17),
    ('vp_pointer_roundtrip','vp-pointer-casts.ll','pointer_roundtrip',(10,20,3,2),30),
    ('vp_pointer_offset','vp-pointer-casts.ll','pointer_offset',(42,0,1,2),42),
    ('vp_pointer_ordered','vp-pointer-casts.ll','pointer_ordered',(3,5,3,2),1),
    ('vp_pointer_poison_tail','vp-pointer-casts.ll','pointer_poison_tail',(42,1,2),42),
    ('vp_pointer_equality','vp-pointer-equality.ll','pointer_equality',(3,3,3,2),3),
    ('vp_pointer_callback','vp-pointer-equality.ll','pointer_callback',(10,1,3,2),5),
    ('cpp_nothrow_scalar','clang-nothrow-placement.ll','nothrow_scalar',(3,),6),
    ('cpp_nothrow_array','clang-nothrow-placement.ll','nothrow_array',(3,),43),
    ('cpp_nothrow_aligned','clang-nothrow-placement.ll','nothrow_aligned',(3,),6),
    ('cpp_nothrow_request','clang-nothrow-placement.ll','nothrow_request',(129,),7),
    ('cpp_placement_local','clang-nothrow-placement.ll','placement_local',(3,),6),
    ('cpp_placement_reuse','clang-nothrow-placement.ll','placement_reuse',(3,),34),
    ('llvm_placement_callback','nothrow-placement.ll','placement_callback',(42,1),42),
    ('llvm_nothrow_alignment','nothrow-placement.ll','nothrow_alignment',(42,64),42),
    ('cpp_new_scalar','clang-new-delete.ll','new_scalar',(3,),6),
    ('cpp_new_array','clang-new-delete.ll','new_array',(3,),43),
    ('cpp_new_values','clang-new-delete.ll','new_values',(10,2),17),
    ('cpp_new_aligned','clang-new-delete.ll','new_aligned',(3,),6),
    ('cpp_new_aligned_array','clang-new-delete.ll','new_aligned_array',(3,),43),
    ('cpp_new_virtual_delete','clang-new-delete.ll','new_virtual_delete',(3,1),43),
    ('llvm_new_zero','new-delete.ll','new_zero',(),1),
    ('llvm_new_alignment','new-delete.ll','new_alignment',(42,64),42),
    ('llvm_new_access','new-delete.ll','new_access',(42,0,0),42),
    ('clang_heap_escape','clang-heap.ll','heap_escape',(10,),27),
    ('clang_heap_calloc','clang-heap.ll','heap_calloc',(3,42),42),
    ('clang_heap_resize','clang-heap.ll','heap_resize',(10,1),27),
    ('clang_heap_shrink','clang-heap.ll','heap_shrink',(42,),42),
    ('clang_heap_indirect','clang-heap.ll','heap_indirect',(42,1),42),
    ('clang_heap_pointer_copy','clang-heap.ll','heap_pointer_copy',(42,),42),
    ('llvm_heap_access','heap.ll','heap_access',(42,0,0),42),
    ('llvm_heap_overflow','heap.ll','heap_overflow',(1<<63,),1),
    ('llvm_heap_zero_size','heap.ll','heap_zero_size',(),1),
    ('clang_tagged_data','clang-pointers.ll','tagged_data',(100,1),107),
    ('clang_tagged_callback','clang-pointers.ll','tagged_callback',(10,1),5),
    ('clang_byte_roundtrip','clang-pointers.ll','byte_roundtrip',(42,),42),
    ('clang_pointer_distance','clang-pointers.ll','pointer_distance',(19,),3),
    ('clang_alignment_offset','clang-pointers.ll','alignment_offset',(19,),3),
    ('clang_numeric_bits','clang-pointers.ll','numeric_bits',((1<<64)-1,),(1<<64)-1),
    ('clang_pointer_patch','clang-pointers.ll','pointer_patch',(255,),255),
    ('llvm_virtual_offset','pointer-addresses.ll','virtual_offset',(42,3),42),
    ('llvm_pointer_mask','pointer-addresses.ll','pointer_mask',(42,),42),
    ('llvm_vector_roundtrip','pointer-addresses.ll','vector_roundtrip',(1,2),(1,2)),
    ('cpp_local_cleanup','clang-destructors.ll','local_cleanup',(3,7),73),
    ('cpp_conditional_cleanup','clang-destructors.ll','conditional_cleanup',(0,3,7),3),
    ('cpp_scoped_cleanup','clang-destructors.ll','scoped_cleanup',(1,3,7),3),
    ('cpp_nested_cleanup','clang-destructors.ll','nested_cleanup',(3,7),373),
    ('cpp_automatic_cleanup','clang-destructors.ll','automatic_cleanup',(3,),4),
    ('llvm_dtor_order','module-destructors.ll','dtor_order',(7,),8),
    ('llvm_exit_order','atexit.ll','exit_order',(3,7),73),
    ('llvm_register_cleanup','destructor-dispatch.ll','register_cleanup',(1,7),7),
    ('clang_string_concat','clang-string-append.ll','string_concat',(0x6261,0x6463),0x64636261),
    ('clang_string_nconcat','clang-string-append.ll','string_nconcat',(0x6261,0x6463,1),0x636261),
    ('clang_checked_string_copy','clang-string-append.ll','checked_string_copy',(0x636261,4),0x636261),
    ('clang_checked_string_copy_end','clang-string-append.ll','checked_string_copy_end',(0x636261,4),3),
    ('clang_checked_string_pad','clang-string-append.ll','checked_string_pad',(0x636261,6,6),0xffff000000636261),
    ('clang_checked_string_pad_end','clang-string-append.ll','checked_string_pad_end',(0x636261,2,2),2),
    ('clang_checked_string_concat','clang-string-append.ll','checked_string_concat',(0x6261,0x6463,5),0x64636261),
    ('clang_checked_string_nconcat','clang-string-append.ll','checked_string_nconcat',(0x6261,0x6463,1,4),0x636261),
    ('clang_string_first','clang-strings.ll','string_first',(0x01020102,2),0),
    ('clang_string_last','clang-strings.ll','string_last',(0x01020102,2),2),
    ('clang_string_copy','clang-strings.ll','string_copy',(0x01020102,),0xffffff0001020102),
    ('clang_string_copy_end','clang-strings.ll','string_copy_end',(0x01020102,),4),
    ('clang_string_pad','clang-strings.ll','string_pad',(0x01020102,7),0xff00000001020102),
    ('clang_string_pad_end','clang-strings.ll','string_pad_end',(0x01020102,3),3),
    ('max','max.ll','max',(7,-3),7),
    ('loop','loop.ll','sum',(5,),10),
    ('memory','memory.ll','memory',(3,0xfeedbeef),0xfeedbeef),
    ('clang_max','clang.ll','max',(-5,-2),0xfffffffe),
    ('clang_mix','clang.ll','mix',(0xfffffff0,25),(((0xfffffff0+25)&0xffffffff)^(0xfffffff0>>3))*3&0xffffffff),
    ('clang_indexed','clang.ll','indexed',(2,100),111),
    ('clang_loop','clang.ll','sum_loop',(5,),10),
    ('rust_max','rust.ll','rust_max',(-7,4),4),
    ('rust_mix','rust.ll','rust_mix',(2,3),((2+3)<<7)^3),
    ('clang_lookup','clang-intrinsics.ll','constant_lookup',(2,),7),
    ('clang_copied','clang-intrinsics.ll','copied_array',(2,100),110),
    ('clang_checked_add','clang-intrinsics.ll','checked_add',(0xffffffff,1),1<<32),
    ('clang_checked_mul','clang-intrinsics.ll','checked_multiply',(0x7fffffff,2),0x1fffffffe),
    ('rust_lookup','rust-intrinsics.ll','rust_lookup',(2,),7),
    ('rust_checked_add','rust-intrinsics.ll','rust_checked_add',(0xffffffff,1),1<<32),
    ('rust_checked_mul','rust-intrinsics.ll','rust_checked_multiply',(0x7fffffff,2),0x1fffffffe),
    ('clang_sat_add','clang-state.ll','saturating_add',(0xffffffff,1),0xffffffff),
    ('clang_sat_sub','clang-state.ll','saturating_sub',(-2147483648,1),0x80000000),
    ('clang_global_calls','clang-state.ll','global_calls',(1,100),108),
    ('clang_pointer_table','clang-state.ll','pointer_table',(1,100),111),
    ('clang_pointer_copy','clang-state.ll','pointer_copy',(1,100),101),
    ('rust_sat_add','rust-state.ll','rust_saturating_add',(0xffffffff,1),0xffffffff),
    ('rust_sat_sub','rust-state.ll','rust_saturating_sub',(-2147483648,1),0x80000000),
    ('rust_global_calls','rust-state.ll','rust_global_calls',(1,100),108),
    ('rust_pointer_table','rust-state.ll','rust_pointer_table',(1,100),111),
    ('rust_pointer_copy','rust-state.ll','rust_pointer_copy',(1,100),101),
    ('clang_dispatch','clang-dispatch.ll','dispatch',(2,10,3),31),
    ('clang_dispatch_twice','clang-dispatch.ll','dispatch_twice',(3,10,3),14),
    ('clang_copied_dispatch','clang-dispatch.ll','copied_dispatch',(1,10,3),29),
    ('clang_ctor_callback','clang-dispatch.ll','constructor_dispatch',(10,3),31),
    ('clang_constructors','clang-constructors.ll','initialized',(5,),27),
    ('rust_dispatch','rust-dispatch.ll','rust_dispatch',(2,10,3),31),
    ('rust_dispatch_twice','rust-dispatch.ll','rust_dispatch_twice',(3,10,3),14),
    ('rust_copied_dispatch','rust-dispatch.ll','rust_copied_dispatch',(1,10,3),29),
    ('rust_ctor_callback','rust-dispatch.ll','rust_constructor_dispatch',(10,3),31),
    ('alias_table','aliases.ll','alias_table',(1,50),37),
    ('rust_aliases','rust-aliases.ll','alias_dispatch',(1,0xffffffff),6),
    ('rust_merged_aliases','rust-merged-aliases.ll','alias_dispatch',(0,35),42),
    ('rust_alias_entry','rust-merged-aliases.ll','original',(35,),42),
    ('clang_triple','clang-abi.ll','make_triple',(10,3),(13,9,7)),
    ('clang_triple_callback','clang-abi.ll','choose_triple',(1,10,3),(13,9,(1<<64)-7)),
    ('clang_triple_calls','clang-abi.ll','call_triple',(10,3),26),
    ('clang_byval','clang-byval.ll','use_triple',(13,9,7),26),
    ('clang_byval_calls','clang-byval.ll','call_triple',(10,3),26),
    ('rust_triple','rust-abi.ll','rust_triple',(10,3),tuple(b for n in (13,9,7) for b in n.to_bytes(8,'little'))),
    ('rust_triple_calls','rust-abi.ll','rust_call_triple',(10,3),26),
    ('rust_triple_callback','rust-abi.ll','rust_choose_triple',(1,10,3),tuple(b for n in (13,9,(1<<64)-7) for b in n.to_bytes(8,'little'))),
    ('clang_swap64','clang-bits.ll','swap64',(0x0123456789abcdef,),0xefcdab8967452301),
    ('clang_hinted_bits','clang-bits.ll','hinted_mix32',(0x01234567,),0x67452301),
    ('clang_assumed_bits','clang-bits.ll','assumed_mix32',(0x01234567,),0x81e7e781),
    ('rust_reverse32','rust-bits.ll','rust_reverse32',(0x01234567,),0xe6a2c480),
    ('rust_hinted_bits','rust-bits.ll','rust_hinted_mix32',(0x01234567,),0x67452301),
    ('rust_assumed_bits','rust-bits.ll','rust_assumed_mix32',(0x01234567,),0x81e7e781),
    ('clang_bool_contract','clang-contracts.ll','bool_lookup',(1,100),111),
    ('clang_aligned_contract','clang-contracts.ll','aligned_lookup',(2,100),111),
    ('clang_offset_contract','clang-contracts.ll','offset_lookup',(3,100),111),
    ('rust_bool_contract','rust-contracts.ll','rust_bool_lookup',(0,100),107),
    ('rust_reference_contract','rust-contracts.ll','rust_reference_lookup',(1,100),129),
    ('range_guard','load-contracts.ll','range_guard',(255,),255),
    ('dynamic_stack','dynamic-stack.ll','stack_echo',(8,100),100),
    ('clang_vla','clang-vla.ll','vla_last',(3,100),107),
    ('clang_vla_scoped','clang-vla-raw.ll','vla_scoped',(3,100),110),
    ('clang_dynamic_objectsize','clang-objectsize-raw.ll','dynamic_suffix',(3,2),5),
    ('clang_checked_copy','clang-objectsize.ll','checked_copy',(8,100),103),
    ('clang_checked_move','clang-objectsize.ll','checked_move',(7,100),1893),
    ('clang_checked_set','clang-objectsize.ll','checked_set',(8,42),10794),
    ('clang_bit33','clang-wide.ll','bit33_mix',(0x1ffffffff,1,32),1),
    ('clang_optimized_sum','clang-wide.ll','optimized_sum',(0xffffffff,),0x80000001),
    ('clang_wide_add','clang-wide.ll','wide_add',((1<<64)-1,0,1,0),(0,1)),
    ('rust_wide_rotate','rust-wide.ll','rust_wide_rotate',(1,0,65),(0,2)),
    ('rust_wide_saturate','rust-wide.ll','rust_wide_saturate',((1<<64)-1,(1<<64)-1,1,0),((1<<64)-1,(1<<64)-1)),
    ('vector_shuffle','vectors.ll','vector_shuffle',(1,2,3,4),(5,5,5,5)),
    ('vector_lane','vectors.ll','vector_lane',(10,20,30,40,3),40),
    ('clang_vector_mix','clang-vectors.ll','vector_mix',(1,2,3,4,2),15),
    ('clang_vector_reduce','clang-vectors.ll','vector_reduce',(1,2,3,4),10),
    ('clang_vector_loop','clang-vectors.ll','vector_loop',(1,2,3,4),10),
    ('rust_vector_map','rust-vectors.ll','rust_vector_map',(1,2,3,4,6),1152),
    ('rust_vector_sum','rust-vectors.ll','rust_vector_sum',(1,2,3,4),60),
    ('packed_word','masked.ll','packed_word',(0x11223344,5),0x2244),
    ('expanded_word','masked.ll','expanded_word',(0x11223344,5,0xaa),0xaa33aa44),
    ('masked_tail','masked.ll','masked_tail',(0x1234,2),0x1234),
    ('vector_compress','masked.ll','vector_compress',(10,20,30,40,1,0,1,0,100,101,102,103),(10,30,102,103)),
    ('clang_masked_sum','clang-masked.ll','masked_sum',(7,11,13,17,3),31),
    ('rust_packed_word','rust-masked.ll','rust_packed_word',(0x11223344,5),0x2244),
    ('rust_expanded_word','rust-masked.ll','rust_expanded_word',(0x11223344,5,0xaa),0xaa33aa44),
    ('gather_values','pointer-vectors.ll','gather_values',(7,11,13,17,0x00010203,5),(17,0,11,0)),
    ('scatter_values','pointer-vectors.ll','scatter_values',(7,11,13,17,0x01010101,15),(0,17,0,0)),
    ('gathered_call','pointer-vectors.ll','gathered_call',(10,0x00010203,15,1),13),
    ('compressed_call','pointer-vectors.ll','compressed_call',(10,5,1),13),
    ('clang_gather_sum','clang-indirect-vectors.ll','gather_sum',(7,11,13,17,0x00010203,4),48),
    ('rust_gathered_call','rust-indirect-vectors.ll','rust_gathered_call',(10,0x00010203,15,1),13),
    ('rust_compressed_call','rust-indirect-vectors.ll','rust_compressed_call',(10,5,1),13),
    ('clang_byte_order','clang-bytes.ll','byte_order',(255,128,8),1),
    ('clang_byte_find','clang-bytes.ll','byte_find',(0x0102030405060708,5,8),5),
    ('clang_byte_length','clang-bytes.ll','byte_length',(0x0102030005060708,),4),
    ('clang_byte_bounded_length','clang-bytes.ll','byte_bounded_length',(0xffffffffffffffff,3),3),
    ('clang_string_order','clang-bytes.ll','string_order',(0x0101,0x0102),0xffffffff),
    ('rust_byte_equal','rust-bytes.ll','rust_byte_equal',(0xffffffffffffffff,0xffffffffffffffff,8),1),
    ('rust_byte_order','rust-bytes.ll','rust_byte_order',(255,128,8),1),
    ('rust_byte_find','rust-bytes.ll','rust_byte_find',(0x0102030405060708,9,8),256),
    ('cpp_template_max','clang-templates.ll','template_max',(7,11),18),
    ('cpp_inline_constructor','clang-templates.ll','initialized_value',(5,),22),
    ('cpp_template_dispatch','clang-templates.ll','template_dispatch',(1,10),19),
    ('cpp_template_state','clang-templates.ll','template_state',(10,),26),
    ('odr_dispatch','odr.ll','odr_twice',(10,1),34),
    ('odr_alias_entry','odr.ll','callback',(5,),12),
    ('clang_atomic_sequence','clang-atomics.ll','atomic_sequence',(7,5,3),(15<<32)|7),
    ('clang_atomic_compare','clang-atomics.ll','atomic_compare',(7,7,99),(99<<32)|0x80000007),
    ('clang_atomic_retry','clang-atomics.ll','atomic_retry',(0xffffffff,2),1),
    ('rust_atomic_sequence','rust-atomics.ll','rust_atomic_sequence',(7,5,3),(15<<32)|7),
    ('rust_atomic_compare','rust-atomics.ll','rust_atomic_compare',(7,7,99),(99<<32)|0x80000007),
    ('rust_atomic_retry','rust-atomics.ll','rust_atomic_retry',(0xffffffff,2),1),
    ('atomic_dispatch','atomic-dispatch.ll','atomic_dispatch',(1,10),63),
    ('cpp_guarded_constructor','clang-templates-default.ll','initialized_value',(5,),22),
    ('cpp_guarded_dispatch','clang-templates-default.ll','template_dispatch',(1,10),19),
    ('cpp_local_once','clang-guards.ll','local_once',(7,99),(28<<32)|28),
    ('cpp_local_conditional','clang-guards.ll','local_conditional',(0,7,99),304),
    ('cpp_local_counts','clang-guards.ll','local_counts',(7,99),1),
    ('cpp_local_nested','clang-guards.ll','local_nested',(7,99),(39<<32)|39),
    ('guard_retry','guards.ll','guard_retry',(1,1),0x01010007),
    ('clang_fixed_mul','clang-fixed.ll','fixed_mul',(128,192),192),
    ('clang_fixed_div','clang-fixed.ll','fixed_div',(192,256),96),
    ('clang_fixed_sat_mul','clang-fixed.ll','fixed_sat_mul',(30000,512),32767),
    ('clang_fixed_sat_div','clang-fixed.ll','fixed_sat_div',(30000,1),32767),
    ('clang_fixed_fraction_mul','clang-fixed.ll','fixed_fraction_mul',(127,127),126),
    ('clang_fixed_unsigned_fraction_mul','clang-fixed.ll','fixed_unsigned_fraction_mul',(255,255),254),
    ('fixed_vector','fixed.ll','fixed_vector',(64,127,32,32),(127,127)),
    ('fixed_wide_div','fixed.ll','fixed_wide_div',(13,),(1<<31,0)),
    ('clang_ubsan_sum','clang-checks.ll','checked_sum',(7,35),42),
    ('clang_ubsan_shift','clang-checks.ll','checked_shift',(3,4),48),
    ('clang_guarded_mix','clang-checks.ll','guarded_mix',(7,10),28),
    ('clang_checked_call','clang-checks.ll','checked_call',(1,7,10),37),
    ('clang_prefetched','clang-checks.ll','prefetched',(2,100),107),
    ('rust_abort_guard','rust-checks.ll','rust_abort_guard',(7,10),31),
    ('rust_checked_call','rust-checks.ll','rust_checked_call',(1,7,10),40),
    ('cpp_virtual_dispatch','clang-objects.ll','virtual_dispatch',(1,7,10),17),
    ('cpp_virtual_reconstruct','clang-objects.ll','virtual_reconstruct',(7,3,10),26),
    ('clang_library_copy','clang-library-pointers.ll','library_copy',(3,0x0102030405060708,4),0x05060708),
    ('clang_library_equal','clang-library-pointers.ll','library_equal',(1,0x0102030405060708,0x0102030405060708,8),1),
    ('clang_library_length','clang-library-pointers.ll','library_length',(0,0x010203),3),
    ('clang_library_fill','clang-library-pointers.ll','library_fill',(1,0,42,3),0x7f7f7f),
    ('rust_library_copy','rust-library-pointers.ll','rust_library_copy',(3,0x0102030405060708,4),0x05060708),
    ('rust_library_equal','rust-library-pointers.ll','rust_library_equal',(1,0x0102030405060708,0x0102030405060708,8),1),
    ('rust_library_length','rust-library-pointers.ll','rust_library_length',(0,0x010203),3),
    ('rust_library_fill','rust-library-pointers.ll','rust_library_fill',(1,0,42,3),0x7f7f7f),
    ('vector_active_tail','vector-structure.ll','active_tail_sum',(2,3,5,7,3),13),
    ('vector_window_checksum','vector-structure.ll','window_checksum',(0x04030201,0x08070605),85),
    ('clang_shape_mix','clang-vector-structure.ll','shape_mix',(1,2,3,4),64),
    ('rust_shape_mix','rust-vector-structure.ll','rust_shape_mix',(1,2,3,4),64),
    ('rust_active_tail','rust-vector-structure.ll','rust_active_tail_sum',(2,3,5,7,3),13),
    ('rust_window_checksum','rust-vector-structure.ll','rust_window_checksum',(0x04030201,0x08070605),85),
    ('vp_dot','vp.ll','vp_dot',(0x04030201,0x08070605,5,4,7),33),
    ('vp_divsum','vp.ll','vp_divsum',(0x281e140a,0x00030002,5,4,7),22),
    ('vp_choose','vp.ll','vp_choose',(0x04030201,0x08070605,5,3),0x08030601),
    ('clang_vp_dot','clang-vp.ll','dot',(0x04030201,0x08070605,5,4,7),33),
    ('clang_vp_divsum','clang-vp.ll','divsum',(0x281e140a,0x00030002,5,4,7),22),
    ('clang_vp_choose','clang-vp.ll','choose',(0x04030201,0x08070605,5,3),0x08030601),
    ('rust_vp_dot','rust-vp.ll','rust_dot',(0x04030201,0x08070605,5,4,7),33),
    ('rust_vp_divsum','rust-vp.ll','rust_divsum',(0x281e140a,0x00030002,5,4,7),22),
    ('rust_vp_choose','rust-vp.ll','rust_choose',(0x04030201,0x08070605,5,3),0x08030601),
    ('vp_mem_tail','vp-memory.ll','vp_tail_sum',(0x04030201,5,3),4),
    ('vp_mem_scatter','vp-memory.ll','vp_scatter_word',(0x04030201,0x01010101,15,4),1024),
    ('vp_mem_call','vp-memory.ll','vp_gathered_call',(10,0x00010203,15,4,1),13),
    ('clang_vp_mem_tail','clang-vp-memory.ll','tail_sum',(0x04030201,5,3),4),
    ('clang_vp_mem_scatter','clang-vp-memory.ll','scatter_word',(0x04030201,0x01010101,15,4),1024),
    ('clang_vp_mem_call','clang-vp-memory.ll','gathered_call',(10,0x00010203,15,4,1),13),
    ('rust_vp_mem_tail','rust-vp-memory.ll','rust_tail_sum',(0x04030201,5,3),4),
    ('rust_vp_mem_scatter','rust-vp-memory.ll','rust_scatter_word',(0x04030201,0x01010101,15,4),1024),
    ('rust_vp_mem_call','rust-vp-memory.ll','rust_gathered_call',(10,0x00010203,15,4,1),13),
    ('vp_strided_sum','vp-strided.ll','vp_strided_sum',(0x0807060504030201,1,5,3),12),
    ('vp_strided_store','vp-strided.ll','vp_strided_store',(0x04030201,2,15,4),1024),
    ('vp_strided_call','vp-strided.ll','vp_strided_call',(10,1,1),13),
    ('clang_strided_sum','clang-vp-strided.ll','strided_sum',(0x0807060504030201,1,5,3),12),
    ('clang_strided_store','clang-vp-strided.ll','strided_store',(0x04030201,2,15,4),1024),
    ('clang_strided_call','clang-vp-strided.ll','strided_call',(10,1,1),13),
    ('rust_strided_sum','rust-vp-strided.ll','rust_strided_sum',(0x0807060504030201,1,5,3),12),
    ('rust_strided_store','rust-vp-strided.ll','rust_strided_store',(0x04030201,2,15,4),1024),
    ('rust_strided_call','rust-vp-strided.ll','rust_strided_call',(10,1,1),13),
]


def demo_limits(source):
    if source in ('clang-new-delete.ll','clang-nothrow-placement.ll'):
        return Limits(max_steps=32,max_call_depth=6,max_memory_bytes=256,max_heap_alloc_bytes=128)
    if source in ('clang-destructors.ll','module-destructors.ll','atexit.ll','destructor-dispatch.ll'):
        return Limits(max_steps=32,max_call_depth=6)
    return Limits(max_steps=32,max_memory_bytes=128 if source in ('clang-objects.ll','clang-vector-structure.ll') else 64)


def demo_options(source):
    return {'limits':demo_limits(source),
            'pointer_model':'virtual' if source in ('clang-pointers.ll','pointer-addresses.ll','new-delete.ll','vp-pointer-casts.ll','indirect-label-bits.ll','vector-search-addresses.ll','matrix-byte-copy.ll','matrix-memory-addresses.ll') else 'opaque'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--iterations',type=int,default=20)
    args = parser.parse_args()
    if args.iterations<1: parser.error('iterations must be positive')
    reports = []
    for name,source,function,inputs,expected in DEMOS:
        output = HERE/'fonts'/f'{name}.ttf'
        manifest = build(HERE/'examples'/source,output,function=function,**demo_options(source))
        compile_seconds = build.last_seconds
        with NativeFont(output) as machine:
            assert machine.invoke(*inputs)==expected,(name,inputs)
            for _ in range(2): machine.invoke(*inputs)
            total_times,hb_times = [],[]
            for _ in range(args.iterations):
                started = time.perf_counter()
                assert machine.invoke(*inputs)==expected
                total_times.append(time.perf_counter()-started)
                hb_times.append(machine.shaper.last_harfbuzz_seconds)
            if name=='max':
                before = machine.encode(inputs)
                after = machine.shaper.shape(before)
                (HERE/'benchmarks/max-trace.json').write_text(json.dumps({
                    'arguments':inputs,'before':before,'after':after,
                    'result':machine.decode(after),'font_sha256':manifest['font_sha256'],
                },indent=2)+'\n')
        report = dict(name=name,source=source,function=function,inputs=inputs,result=expected,
                      compile_seconds=compile_seconds,
                      harfbuzz_median_seconds=statistics.median(hb_times),
                      invoke_median_seconds=statistics.median(total_times),
                      iterations=args.iterations,metrics=manifest['metrics'])
        reports.append(report)
        print(f"{name}: {report['metrics']['gates']} gates, {report['metrics']['font_bytes']} bytes, "
              f"{compile_seconds:.3f}s build, {statistics.median(hb_times)*1000:.3f}ms shaping")
    import ctypes
    harfbuzz.hb.hb_version_string.restype = ctypes.c_char_p
    (HERE/'benchmarks/latest.json').write_text(json.dumps({
        'platform':platform.platform(),'python':platform.python_version(),
        'llvm_version':list(llvm.llvm_version_info),
        'harfbuzz_version':harfbuzz.hb.hb_version_string().decode(),
        'benchmarks':reports,
    },indent=2)+'\n')


if __name__=='__main__': main()
