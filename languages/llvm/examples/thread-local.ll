; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
@counter = thread_local(localexec) global i32 7, align 4
@values = thread_local(initialexec) global [2 x i32] [i32 11, i32 19], align 4
declare ptr @llvm.threadlocal.address.p0(ptr)

define internal i32 @advance(i32 %x) {
  %p = call ptr @llvm.threadlocal.address.p0(ptr @counter)
  %old = load i32, ptr %p, align 4
  %new = add i32 %old, %x
  store i32 %new, ptr %p, align 4
  ret i32 %new
}

define i32 @tls_chain(i32 %x) {
  %a = call i32 @advance(i32 %x)
  %b = call i32 @advance(i32 3)
  %weighted = mul i32 %a, 100
  %r = add i32 %weighted, %b
  ret i32 %r
}

define i32 @tls_offset(i32 %index, i32 %delta) {
  %base = call ptr @llvm.threadlocal.address.p0(ptr @values)
  %p = getelementptr i32, ptr %base, i32 %index
  %old = load i32, ptr %p, align 4
  %new = add i32 %old, %delta
  store i32 %new, ptr %p, align 4
  %weighted = mul i32 %old, 100
  %r = add i32 %weighted, %new
  ret i32 %r
}
