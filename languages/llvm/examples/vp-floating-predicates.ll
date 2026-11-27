; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <2 x i1> @llvm.vp.fcmp.v2f32(<2 x float>, <2 x float>, metadata, <2 x i1>, i32)
declare <2 x i1> @llvm.vp.is.fpclass.v2f32(<2 x float>, i32 immarg, <2 x i1>, i32)

define { <2 x i1>, <2 x i1> } @vp_floating_predicates(<2 x i32> %a, <2 x i32> %b, <2 x i1> %mask, i32 %evl) {
  %left = bitcast <2 x i32> %a to <2 x float>
  %right = bitcast <2 x i32> %b to <2 x float>
  %cmp = call <2 x i1> @llvm.vp.fcmp.v2f32(<2 x float> %left, <2 x float> %right, metadata !"olt", <2 x i1> %mask, i32 %evl)
  %class = call <2 x i1> @llvm.vp.is.fpclass.v2f32(<2 x float> %left, i32 3, <2 x i1> %mask, i32 %evl)
  %length_lane = insertelement <2 x i32> poison, i32 %evl, i32 0
  %length = shufflevector <2 x i32> %length_lane, <2 x i32> poison, <2 x i32> zeroinitializer
  %within = icmp ult <2 x i32> <i32 0, i32 1>, %length
  %enabled = and <2 x i1> %within, %mask
  %safe_cmp = select <2 x i1> %enabled, <2 x i1> %cmp, <2 x i1> zeroinitializer
  %safe_class = select <2 x i1> %enabled, <2 x i1> %class, <2 x i1> zeroinitializer
  %partial = insertvalue { <2 x i1>, <2 x i1> } poison, <2 x i1> %safe_cmp, 0
  %result = insertvalue { <2 x i1>, <2 x i1> } %partial, <2 x i1> %safe_class, 1
  ret { <2 x i1>, <2 x i1> } %result
}
