; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <4 x half> @llvm.vector.reverse.v4f16(<4 x half>)
declare <4 x half> @llvm.vector.splice.v4f16(<4 x half>, <4 x half>, i32)
declare <4 x half> @llvm.vector.insert.v4f16.v2f16(<4 x half>, <2 x half>, i64)
declare <2 x half> @llvm.vector.extract.v2f16.v4f16(<4 x half>, i64)
declare { <2 x half>, <2 x half> } @llvm.vector.deinterleave2.v4f16(<4 x half>)
declare <4 x half> @llvm.vector.interleave2.v4f16(<2 x half>, <2 x half>)
declare <4 x half> @llvm.experimental.vp.splat.v4f16(half, <4 x i1>, i32)
declare <4 x half> @llvm.experimental.vp.reverse.v4f16(<4 x half>, <4 x i1>, i32)
declare <4 x half> @llvm.experimental.vp.splice.v4f16(<4 x half>, <4 x half>, i32, <4 x i1>, i32, i32)

%result = type { <4 x half>, <4 x half>, <4 x half>, <4 x half> }

define %result @half_vector_structure(<4 x half> %values, half %fill, i4 %mask_bits, i32 %source_length, i32 %evl) {
  %mask = bitcast i4 %mask_bits to <4 x i1>
  %reversed = call <4 x half> @llvm.vector.reverse.v4f16(<4 x half> %values)
  %split = call { <2 x half>, <2 x half> } @llvm.vector.deinterleave2.v4f16(<4 x half> %reversed)
  %even = extractvalue { <2 x half>, <2 x half> } %split, 0
  %odd = extractvalue { <2 x half>, <2 x half> } %split, 1
  %alternating = call <4 x half> @llvm.vector.interleave2.v4f16(<2 x half> %odd, <2 x half> %even)
  %tail = call <2 x half> @llvm.vector.extract.v2f16.v4f16(<4 x half> %alternating, i64 2)
  %updated = call <4 x half> @llvm.vector.insert.v4f16.v2f16(<4 x half> %reversed, <2 x half> %tail, i64 2)
  %window = call <4 x half> @llvm.vector.splice.v4f16(<4 x half> %updated, <4 x half> %values, i32 1)

  %splat = call <4 x half> @llvm.experimental.vp.splat.v4f16(half %fill, <4 x i1> %mask, i32 %evl)
  %reverse_prefix = call <4 x half> @llvm.experimental.vp.reverse.v4f16(<4 x half> %window, <4 x i1> %mask, i32 %evl)
  %splice_prefix = call <4 x half> @llvm.experimental.vp.splice.v4f16(<4 x half> %window, <4 x half> %reversed,
                                                                    i32 -1, <4 x i1> %mask, i32 %source_length, i32 %evl)
  %safe_splat = freeze <4 x half> %splat
  %safe_reverse = freeze <4 x half> %reverse_prefix
  %safe_splice = freeze <4 x half> %splice_prefix
  %r0 = insertvalue %result poison, <4 x half> %window, 0
  %r1 = insertvalue %result %r0, <4 x half> %safe_splat, 1
  %r2 = insertvalue %result %r1, <4 x half> %safe_reverse, 2
  %r3 = insertvalue %result %r2, <4 x half> %safe_splice, 3
  ret %result %r3
}
