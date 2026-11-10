; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Split a pointer's bytes into padded columns, then restore its typed authority.
declare <8 x i8> @llvm.matrix.column.major.load.v8i8.i64(ptr, i64, i1 immarg, i32 immarg, i32 immarg)
declare void @llvm.matrix.column.major.store.v8i8.i64(<8 x i8>, ptr, i64, i1 immarg, i32 immarg, i32 immarg)

define i32 @matrix_memory_pointer_bytes(i32 %value) {
  %x = alloca i32, align 4
  %source = alloca ptr, align 8
  %stage = alloca [12 x i8], align 4
  %copy = alloca ptr, align 8
  store i32 %value, ptr %x, align 4
  store ptr %x, ptr %source, align 8
  %a = call <8 x i8> @llvm.matrix.column.major.load.v8i8.i64(ptr %source, i64 4, i1 false, i32 4, i32 2)
  call void @llvm.matrix.column.major.store.v8i8.i64(<8 x i8> %a, ptr %stage, i64 8, i1 false, i32 4, i32 2)
  %b = call <8 x i8> @llvm.matrix.column.major.load.v8i8.i64(ptr %stage, i64 8, i1 false, i32 4, i32 2)
  call void @llvm.matrix.column.major.store.v8i8.i64(<8 x i8> %b, ptr %copy, i64 4, i1 false, i32 4, i32 2)
  %p = load ptr, ptr %copy, align 8
  %r = load i32, ptr %p, align 4
  ret i32 %r
}
