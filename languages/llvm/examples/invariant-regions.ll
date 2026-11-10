; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Descriptors are opaque and used only by matching ends in the same function.
declare ptr @llvm.invariant.start.p0(i64 immarg, ptr nocapture)
declare void @llvm.invariant.end.p0(ptr, i64 immarg, ptr nocapture)

define {i32, i32} @invariant_local(i32 %x, i32 %y) {
  %p = alloca i32, align 4
  store i32 %x, ptr %p, align 4
  %scope = call ptr @llvm.invariant.start.p0(i64 4, ptr %p)
  %before = load i32, ptr %p, align 4
  call void @llvm.invariant.end.p0(ptr %scope, i64 4, ptr %p)
  store i32 %y, ptr %p, align 4
  %after = load i32, ptr %p, align 4
  %a = insertvalue {i32, i32} poison, i32 %before, 0
  %r = insertvalue {i32, i32} %a, i32 %after, 1
  ret {i32, i32} %r
}

define i32 @invariant_branch(i32 %x, i1 %choose) {
  %p = alloca i32, align 4
  store i32 %x, ptr %p, align 4
  %scope = call ptr @llvm.invariant.start.p0(i64 4, ptr %p)
  br i1 %choose, label %yes, label %no
yes:
  %a = load i32, ptr %p, align 4
  call void @llvm.invariant.end.p0(ptr %scope, i64 4, ptr %p)
  %b = add i32 %a, 3
  store i32 %b, ptr %p, align 4
  ret i32 %b
no:
  %c = load i32, ptr %p, align 4
  call void @llvm.invariant.end.p0(ptr %scope, i64 4, ptr %p)
  %d = xor i32 %c, 85
  store i32 %d, ptr %p, align 4
  ret i32 %d
}

define i32 @invariant_pointer_copy(i32 %x) {
  %p = alloca i32, align 4
  %slot = alloca ptr, align 8
  store i32 %x, ptr %p, align 4
  store ptr %p, ptr %slot, align 8
  %scope = call ptr @llvm.invariant.start.p0(i64 8, ptr %slot)
  %q = load ptr, ptr %slot, align 8
  call void @llvm.invariant.end.p0(ptr %scope, i64 8, ptr %slot)
  store ptr null, ptr %slot, align 8
  %r = load i32, ptr %q, align 4
  ret i32 %r
}
