; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <4 x float> @llvm.experimental.vp.splat.v4f32(float, <4 x i1>, i32)
declare <4 x float> @llvm.experimental.vector.compress.v4f32(<4 x float>, <4 x i1>, <4 x float>)
declare float @llvm.experimental.vector.extract.last.active.v4f32(<4 x float>, <4 x i1>, float)
declare void @llvm.masked.compressstore.v4f32(<4 x float>, ptr, <4 x i1>)
declare <4 x float> @llvm.masked.expandload.v4f32(ptr, <4 x i1>, <4 x float>)

%result = type { <4 x i32>, <4 x i32>, i32 }

define %result @floating_masked_lanes(<4 x i32> %bits, i32 %fill_bits, <4 x i1> %mask, i32 %evl) {
  %values = bitcast <4 x i32> %bits to <4 x float>
  %fill = bitcast i32 %fill_bits to float
  %splat = call <4 x float> @llvm.experimental.vp.splat.v4f32(float %fill, <4 x i1> <i1 true, i1 true, i1 true, i1 true>, i32 %evl)
  %length_lane = insertelement <4 x i32> poison, i32 %evl, i32 0
  %length = shufflevector <4 x i32> %length_lane, <4 x i32> poison, <4 x i32> zeroinitializer
  %within = icmp ult <4 x i32> <i32 0, i32 1, i32 2, i32 3>, %length
  %enabled = and <4 x i1> %within, %mask
  %passthru = select <4 x i1> %within, <4 x float> %splat, <4 x float> zeroinitializer
  %compact = call <4 x float> @llvm.experimental.vector.compress.v4f32(<4 x float> %values, <4 x i1> %enabled, <4 x float> %passthru)
  %last = call float @llvm.experimental.vector.extract.last.active.v4f32(<4 x float> %values, <4 x i1> %enabled, float %fill)
  %bank = alloca <4 x float>, align 16
  call void @llvm.masked.compressstore.v4f32(<4 x float> %values, ptr %bank, <4 x i1> %enabled)
  %expanded = call <4 x float> @llvm.masked.expandload.v4f32(ptr %bank, <4 x i1> %enabled, <4 x float> %passthru)
  %compacted_bits = bitcast <4 x float> %compact to <4 x i32>
  %expanded_bits = bitcast <4 x float> %expanded to <4 x i32>
  %last_bits = bitcast float %last to i32
  %r0 = insertvalue %result poison, <4 x i32> %compacted_bits, 0
  %r1 = insertvalue %result %r0, <4 x i32> %expanded_bits, 1
  %r2 = insertvalue %result %r1, i32 %last_bits, 2
  ret %result %r2
}
