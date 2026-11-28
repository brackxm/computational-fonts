; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare void @llvm.matrix.column.major.store.v4f16.i64(<4 x half>, ptr, i64, i1 immarg, i32 immarg, i32 immarg)
declare <4 x half> @llvm.matrix.column.major.load.v4f16.i64(ptr, i64, i1 immarg, i32 immarg, i32 immarg)
declare <4 x half> @llvm.matrix.transpose.v4f16(<4 x half>, i32 immarg, i32 immarg)
declare <2 x half> @llvm.matrix.multiply.v2f16.v4f16.v2f16(<4 x half>, <2 x half>, i32 immarg, i32 immarg, i32 immarg)

%result = type { <4 x half>, <2 x half>, <8 x half> }

define %result @half_matrix(<4 x half> %matrix, i64 %stride) {
  %bank = alloca [8 x half], align 16
  store <8 x half> <half 0xH7E2A, half 0xH7E2A, half 0xH7E2A, half 0xH7E2A,
                    half 0xH7E2A, half 0xH7E2A, half 0xH7E2A, half 0xH7E2A>, ptr %bank, align 16
  call void @llvm.matrix.column.major.store.v4f16.i64(<4 x half> %matrix, ptr align 2 %bank, i64 %stride,
                                                     i1 false, i32 2, i32 2)
  %loaded = call <4 x half> @llvm.matrix.column.major.load.v4f16.i64(ptr align 2 %bank, i64 %stride,
                                                                   i1 false, i32 2, i32 2)
  %transpose = call <4 x half> @llvm.matrix.transpose.v4f16(<4 x half> %loaded, i32 2, i32 2)
  %product = call <2 x half> @llvm.matrix.multiply.v2f16.v4f16.v2f16(<4 x half> %transpose,
                                                                   <2 x half> <half 2.0, half 1.0>, i32 2, i32 2, i32 1)
  %backing = load <8 x half>, ptr %bank, align 16
  %r0 = insertvalue %result poison, <4 x half> %transpose, 0
  %r1 = insertvalue %result %r0, <2 x half> %product, 1
  %r2 = insertvalue %result %r1, <8 x half> %backing, 2
  ret %result %r2
}
