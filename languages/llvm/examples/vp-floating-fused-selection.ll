; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <2 x float> @llvm.vp.fma.v2f32(<2 x float>, <2 x float>, <2 x float>, <2 x i1>, i32)
declare <2 x float> @llvm.vp.fmuladd.v2f32(<2 x float>, <2 x float>, <2 x float>, <2 x i1>, i32)
declare <2 x float> @llvm.vp.copysign.v2f32(<2 x float>, <2 x float>, <2 x i1>, i32)
declare <2 x float> @llvm.vp.select.v2f32(<2 x i1>, <2 x float>, <2 x float>, i32)
declare <2 x float> @llvm.vp.merge.v2f32(<2 x i1>, <2 x float>, <2 x float>, i32)

%result = type { <2 x i32>, <2 x i32>, <2 x i32>, <2 x i32>, <2 x i32> }

define %result @vp_floating_fused_selection(<2 x i32> %x, <2 x i32> %y, <2 x i32> %z, <2 x i1> %mask, i32 %evl) {
  %a = bitcast <2 x i32> %x to <2 x float>
  %b = bitcast <2 x i32> %y to <2 x float>
  %c = bitcast <2 x i32> %z to <2 x float>
  %fused = call <2 x float> @llvm.vp.fma.v2f32(<2 x float> %a, <2 x float> %b, <2 x float> %c, <2 x i1> %mask, i32 %evl)
  %contract = call <2 x float> @llvm.vp.fmuladd.v2f32(<2 x float> %a, <2 x float> %b, <2 x float> %c, <2 x i1> %mask, i32 %evl)
  %sign = call <2 x float> @llvm.vp.copysign.v2f32(<2 x float> %a, <2 x float> %b, <2 x i1> %mask, i32 %evl)
  %selected = call <2 x float> @llvm.vp.select.v2f32(<2 x i1> %mask, <2 x float> %a, <2 x float> %b, i32 %evl)
  %merged = call <2 x float> @llvm.vp.merge.v2f32(<2 x i1> %mask, <2 x float> %a, <2 x float> %b, i32 %evl)
  %fused_bits = bitcast <2 x float> %fused to <2 x i32>
  %contract_bits = bitcast <2 x float> %contract to <2 x i32>
  %sign_bits = bitcast <2 x float> %sign to <2 x i32>
  %select_bits = bitcast <2 x float> %selected to <2 x i32>
  %merge_bits = bitcast <2 x float> %merged to <2 x i32>
  %length_lane = insertelement <2 x i32> poison, i32 %evl, i32 0
  %length = shufflevector <2 x i32> %length_lane, <2 x i32> poison, <2 x i32> zeroinitializer
  %within = icmp ult <2 x i32> <i32 0, i32 1>, %length
  %enabled = and <2 x i1> %within, %mask
  %safe_fused = select <2 x i1> %enabled, <2 x i32> %fused_bits, <2 x i32> zeroinitializer
  %safe_contract = select <2 x i1> %enabled, <2 x i32> %contract_bits, <2 x i32> zeroinitializer
  %safe_sign = select <2 x i1> %enabled, <2 x i32> %sign_bits, <2 x i32> zeroinitializer
  %safe_select = select <2 x i1> %within, <2 x i32> %select_bits, <2 x i32> zeroinitializer
  %r0 = insertvalue %result poison, <2 x i32> %safe_fused, 0
  %r1 = insertvalue %result %r0, <2 x i32> %safe_contract, 1
  %r2 = insertvalue %result %r1, <2 x i32> %safe_sign, 2
  %r3 = insertvalue %result %r2, <2 x i32> %safe_select, 3
  %r4 = insertvalue %result %r3, <2 x i32> %merge_bits, 4
  ret %result %r4
}
