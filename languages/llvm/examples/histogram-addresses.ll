; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Adding four to stored pointer bits advances one i32 within its allocation.
declare void @llvm.experimental.vector.histogram.add.v2p0.i64(<2 x ptr>, i64, <2 x i1>)

define i32 @histogram_pointer_bytes(i32 %a, i32 %b, <2 x i1> %mask) {
  %data = alloca [2 x i32], align 4
  %slot = alloca ptr, align 8
  %second = getelementptr i32, ptr %data, i64 1
  store i32 %a, ptr %data, align 4
  store i32 %b, ptr %second, align 4
  store ptr %data, ptr %slot, align 8
  %p0 = insertelement <2 x ptr> poison, ptr %slot, i32 0
  %p = shufflevector <2 x ptr> %p0, <2 x ptr> poison, <2 x i32> zeroinitializer
  call void @llvm.experimental.vector.histogram.add.v2p0.i64(<2 x ptr> %p, i64 4, <2 x i1> %mask)
  %after = load ptr, ptr %slot, align 8
  %r = load i32, ptr %after, align 4
  ret i32 %r
}
