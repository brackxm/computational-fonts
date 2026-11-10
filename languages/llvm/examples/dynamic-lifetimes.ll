; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; LLVM 20 whole-object lifetimes on bounded dynamic and non-entry allocas.
declare void @llvm.lifetime.start.p0(i64 immarg, ptr nocapture)
declare void @llvm.lifetime.end.p0(i64 immarg, ptr nocapture)
declare ptr @llvm.stacksave.p0()
declare void @llvm.stackrestore.p0(ptr)

define i32 @dynamic_lifetime_last(i32 %input, i32 %value) {
  %masked = and i32 %input, 3
  %count = add i32 %masked, 1
  %p = alloca i32, i32 %count, align 4
  call void @llvm.lifetime.start.p0(i64 -1, ptr %p)
  %last = sub i32 %count, 1
  %q = getelementptr inbounds i32, ptr %p, i32 %last
  store i32 %value, ptr %q, align 4
  %r = load i32, ptr %q, align 4
  call void @llvm.lifetime.end.p0(i64 -1, ptr %p)
  %sum = add i32 %r, %count
  ret i32 %sum
}

define i32 @branch_lifetime(i32 %value, i1 %take) {
  br i1 %take, label %allocate, label %other
allocate:
  %p = alloca i32, align 4
  call void @llvm.lifetime.start.p0(i64 4, ptr %p)
  store i32 %value, ptr %p, align 4
  br label %read
read:
  %r = load i32, ptr %p, align 4
  call void @llvm.lifetime.end.p0(i64 4, ptr %p)
  ret i32 %r
other:
  ret i32 7
}

define i32 @loop_lifetime_sum(i32 %value, i32 %input) {
  %masked = and i32 %input, 3
  %iterations = add i32 %masked, 1
  br label %loop
loop:
  %i = phi i32 [0, %0], [%next, %loop]
  %sum = phi i32 [0, %0], [%total, %loop]
  %saved = call ptr @llvm.stacksave.p0()
  %p = alloca i32, align 4
  call void @llvm.lifetime.start.p0(i64 4, ptr %p)
  %v = add i32 %value, %i
  store i32 %v, ptr %p, align 4
  %r = load i32, ptr %p, align 4
  call void @llvm.lifetime.end.p0(i64 4, ptr %p)
  call void @llvm.stackrestore.p0(ptr %saved)
  %total = add i32 %sum, %r
  %next = add i32 %i, 1
  %more = icmp ult i32 %next, %iterations
  br i1 %more, label %loop, label %done
done:
  ret i32 %total
}

define i32 @dynamic_lifetime_access(i32 %count, i32 %value, i1 %after) {
  %p = alloca i32, i32 %count, align 4
  call void @llvm.lifetime.start.p0(i64 -1, ptr %p)
  store i32 %value, ptr %p, align 4
  br i1 %after, label %ended, label %read
ended:
  call void @llvm.lifetime.end.p0(i64 -1, ptr %p)
  br label %read
read:
  %r = load i32, ptr %p, align 4
  ret i32 %r
}
