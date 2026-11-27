; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <2 x float> @llvm.vp.load.v2f32.p0(ptr, <2 x i1>, i32)
declare void @llvm.vp.store.v2f32.p0(<2 x float>, ptr, <2 x i1>, i32)
declare <2 x float> @llvm.vector.reverse.v2f32(<2 x float>)

define <2 x i32> @vp_floating_memory_structure(<2 x i32> %bits, <2 x i1> %mask, i32 %evl) {
  %source = alloca <2 x i32>, align 8
  %destination = alloca <2 x i32>, align 8
  store <2 x i32> %bits, ptr %source, align 8
  store <2 x i32> zeroinitializer, ptr %destination, align 8
  %value = call <2 x float> @llvm.vp.load.v2f32.p0(ptr align 8 %source, <2 x i1> %mask, i32 %evl)
  %reversed = call <2 x float> @llvm.vector.reverse.v2f32(<2 x float> %value)
  %length_lane = insertelement <2 x i32> poison, i32 %evl, i32 0
  %length = shufflevector <2 x i32> %length_lane, <2 x i32> poison, <2 x i32> zeroinitializer
  %within = icmp ult <2 x i32> <i32 0, i32 1>, %length
  %enabled = and <2 x i1> %within, %mask
  %reversed_mask = shufflevector <2 x i1> %enabled, <2 x i1> poison, <2 x i32> <i32 1, i32 0>
  call void @llvm.vp.store.v2f32.p0(<2 x float> %reversed, ptr align 8 %destination, <2 x i1> %reversed_mask, i32 2)
  %result = load <2 x i32>, ptr %destination, align 8
  ret <2 x i32> %result
}
