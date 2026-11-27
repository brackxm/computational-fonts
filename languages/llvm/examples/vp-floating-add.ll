; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <2 x float> @llvm.vp.fadd.v2f32(<2 x float>, <2 x float>, <2 x i1>, i32)

define <2 x i32> @vp_floating_add(<2 x i32> %x, <2 x i32> %y, <2 x i1> %mask, i32 %evl) {
  %a = bitcast <2 x i32> %x to <2 x float>
  %b = bitcast <2 x i32> %y to <2 x float>
  %sum = call <2 x float> @llvm.vp.fadd.v2f32(<2 x float> %a, <2 x float> %b, <2 x i1> %mask, i32 %evl)
  %bits = bitcast <2 x float> %sum to <2 x i32>
  %length_lane = insertelement <2 x i32> poison, i32 %evl, i32 0
  %length = shufflevector <2 x i32> %length_lane, <2 x i32> poison, <2 x i32> zeroinitializer
  %within = icmp ult <2 x i32> <i32 0, i32 1>, %length
  %enabled = and <2 x i1> %within, %mask
  %result = select <2 x i1> %enabled, <2 x i32> %bits, <2 x i32> zeroinitializer
  ret <2 x i32> %result
}
