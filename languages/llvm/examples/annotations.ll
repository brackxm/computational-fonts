; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Annotations preserve only the first operand, including poison and pointer tags.
@tag = private constant [4 x i8] c"tag\00", section "llvm.metadata"
@file = private constant [8 x i8] c"demo.ll\00", section "llvm.metadata"
declare i32 @llvm.annotation.i32.p0(i32, ptr, ptr, i32)
declare ptr @llvm.ptr.annotation.p0.p0(ptr, ptr, ptr, i32, ptr)
declare void @llvm.var.annotation.p0.p0(ptr, ptr, ptr, i32, ptr)
declare void @llvm.memcpy.p0.p0.i64(ptr, ptr, i64, i1 immarg)

define i32 @annotation_integer(i32 %x) {
  %v = call i32 @llvm.annotation.i32.p0(i32 %x, ptr @tag, ptr @file, i32 11)
  %r = add i32 %v, 3
  ret i32 %r
}

define i32 @plus(i32 %x) { %r = add i32 %x, 7
  ret i32 %r }
define i32 @mask(i32 %x) { %r = xor i32 %x, 85
  ret i32 %r }
define i32 @annotation_callback(i32 %x, i1 %choose) {
  %p = select i1 %choose, ptr @plus, ptr @mask
  %q = call ptr @llvm.ptr.annotation.p0.p0(ptr %p, ptr @tag, ptr @file, i32 22, ptr null)
  %r = call i32 %q(i32 %x)
  ret i32 %r
}

define i32 @annotation_pointer_bytes(i32 %x) {
  %p = alloca i32, align 4
  %slot = alloca ptr, align 8
  %copy = alloca ptr, align 8
  store i32 %x, ptr %p, align 4
  store ptr %p, ptr %slot, align 8
  call void @llvm.var.annotation.p0.p0(ptr %slot, ptr @tag, ptr @file, i32 33, ptr null)
  %source = call ptr @llvm.ptr.annotation.p0.p0(ptr %slot, ptr @tag, ptr @file, i32 44, ptr null)
  %dest = call ptr @llvm.ptr.annotation.p0.p0(ptr %copy, ptr @tag, ptr @file, i32 44, ptr null)
  call void @llvm.memcpy.p0.p0.i64(ptr %dest, ptr %source, i64 8, i1 false)
  %q = load ptr, ptr %copy, align 8
  %address = call ptr @llvm.ptr.annotation.p0.p0(ptr %q, ptr @tag, ptr @file, i32 55, ptr null)
  %r = load i32, ptr %address, align 4
  ret i32 %r
}
