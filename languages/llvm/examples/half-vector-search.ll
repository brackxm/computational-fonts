; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare half @llvm.experimental.vector.extract.last.active.v4f16(<4 x half>, <4 x i1>, half)
declare <4 x half> @llvm.experimental.vector.compress.v4f16(<4 x half>, <4 x i1>, <4 x half>)

%result = type { half, <4 x half> }

define %result @half_vector_search(<4 x half> %data, <4 x half> %pass, half %fallback, i4 %mask_bits) {
  %mask = bitcast i4 %mask_bits to <4 x i1>
  %last = call half @llvm.experimental.vector.extract.last.active.v4f16(<4 x half> %data, <4 x i1> %mask, half %fallback)
  %packed = call <4 x half> @llvm.experimental.vector.compress.v4f16(<4 x half> %data, <4 x i1> %mask, <4 x half> %pass)
  %r0 = insertvalue %result poison, half %last, 0
  %r1 = insertvalue %result %r0, <4 x half> %packed, 1
  ret %result %r1
}
