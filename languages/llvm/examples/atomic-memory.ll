; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
declare void @llvm.memcpy.element.unordered.atomic.p0.p0.i64(ptr, ptr, i64, i32 immarg)

define i32 @atomic_copy_pointer(i32 %value) {
  %x = alloca i32, align 4
  %source = alloca ptr, align 8
  %dest = alloca ptr, align 8
  store i32 %value, ptr %x, align 4
  store ptr %x, ptr %source, align 8
  call void @llvm.memcpy.element.unordered.atomic.p0.p0.i64(ptr align 8 %dest, ptr align 8 %source, i64 8, i32 8)
  %p = load ptr, ptr %dest, align 8
  %r = load i32, ptr %p, align 4
  ret i32 %r
}

define <2 x i64> @atomic_copy_wide(<2 x i64> %values) {
  %source = alloca [2 x i64], align 16
  %dest = alloca [2 x i64], align 16
  store <2 x i64> %values, ptr %source, align 16
  call void @llvm.memcpy.element.unordered.atomic.p0.p0.i64(ptr align 16 %dest, ptr align 16 %source, i64 16, i32 16)
  %r = load <2 x i64>, ptr %dest, align 16
  ret <2 x i64> %r
}
