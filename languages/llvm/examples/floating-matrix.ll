; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare void @llvm.matrix.column.major.store.v4f32.i64(<4 x float>, ptr, i64, i1 immarg, i32 immarg, i32 immarg)
declare <4 x float> @llvm.matrix.column.major.load.v4f32.i64(ptr, i64, i1 immarg, i32 immarg, i32 immarg)
declare <4 x float> @llvm.matrix.transpose.v4f32(<4 x float>, i32 immarg, i32 immarg)
declare <2 x float> @llvm.matrix.multiply.v2f32.v4f32.v2f32(<4 x float>, <2 x float>, i32 immarg, i32 immarg, i32 immarg)

%result = type { <4 x i32>, <2 x i32> }

define %result @floating_matrix(<4 x i32> %bits, i64 %stride) {
  %matrix = bitcast <4 x i32> %bits to <4 x float>
  %bank = alloca [8 x float], align 16
  call void @llvm.matrix.column.major.store.v4f32.i64(<4 x float> %matrix, ptr align 4 %bank, i64 %stride, i1 false, i32 2, i32 2)
  %loaded = call <4 x float> @llvm.matrix.column.major.load.v4f32.i64(ptr align 4 %bank, i64 %stride, i1 false, i32 2, i32 2)
  %transpose = call <4 x float> @llvm.matrix.transpose.v4f32(<4 x float> %loaded, i32 2, i32 2)
  %product = call <2 x float> @llvm.matrix.multiply.v2f32.v4f32.v2f32(<4 x float> %transpose,
                                                                    <2 x float> <float 2.0, float 1.0>, i32 2, i32 2, i32 1)
  %transpose_bits = bitcast <4 x float> %transpose to <4 x i32>
  %product_bits = bitcast <2 x float> %product to <2 x i32>
  %first = insertvalue %result poison, <4 x i32> %transpose_bits, 0
  %result = insertvalue %result %first, <2 x i32> %product_bits, 1
  ret %result %result
}
