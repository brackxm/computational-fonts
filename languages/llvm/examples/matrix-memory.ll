; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Matrix columns may be separated by padding. Elements within a column are packed.
declare <6 x i8> @llvm.matrix.column.major.load.v6i8.i64(ptr, i64, i1 immarg, i32 immarg, i32 immarg)
declare void @llvm.matrix.column.major.store.v6i8.i64(<6 x i8>, ptr, i64, i1 immarg, i32 immarg, i32 immarg)
declare <4 x i24> @llvm.matrix.column.major.load.v4i24.i64(ptr, i64, i1 immarg, i32 immarg, i32 immarg)

define <6 x i8> @matrix_column_load(<12 x i8> %bytes, i64 %pitch) {
  %p = alloca [12 x i8], align 16
  store <12 x i8> %bytes, ptr %p, align 1
  %r = call <6 x i8> @llvm.matrix.column.major.load.v6i8.i64(ptr %p, i64 %pitch, i1 false, i32 2, i32 3)
  ret <6 x i8> %r
}

define <12 x i8> @matrix_column_store(<6 x i8> %values, i64 %pitch) {
  %p = alloca [12 x i8], align 16
  store [12 x i8] [i8 99, i8 99, i8 99, i8 99, i8 99, i8 99, i8 99, i8 99, i8 99, i8 99, i8 99, i8 99], ptr %p, align 1
  call void @llvm.matrix.column.major.store.v6i8.i64(<6 x i8> %values, ptr %p, i64 %pitch, i1 false, i32 2, i32 3)
  %r = load <12 x i8>, ptr %p, align 1
  ret <12 x i8> %r
}

define <4 x i24> @matrix_i24_load(<16 x i8> %bytes) {
  %p = alloca [16 x i8], align 16
  store <16 x i8> %bytes, ptr %p, align 16
  ; i24 has four-byte allocation stride, but three-byte packed vector lanes.
  %r = call <4 x i24> @llvm.matrix.column.major.load.v4i24.i64(ptr %p, i64 2, i1 false, i32 2, i32 2)
  ret <4 x i24> %r
}
