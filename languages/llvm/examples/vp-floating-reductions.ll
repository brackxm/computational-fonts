; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare float @llvm.vp.reduce.fadd.v2f32(float, <2 x float>, <2 x i1>, i32)
declare float @llvm.vp.reduce.fmul.v2f32(float, <2 x float>, <2 x i1>, i32)
declare float @llvm.vp.reduce.fmin.v2f32(float, <2 x float>, <2 x i1>, i32)
declare float @llvm.vp.reduce.fmax.v2f32(float, <2 x float>, <2 x i1>, i32)
declare float @llvm.vp.reduce.fminimum.v2f32(float, <2 x float>, <2 x i1>, i32)
declare float @llvm.vp.reduce.fmaximum.v2f32(float, <2 x float>, <2 x i1>, i32)

define <6 x i32> @vp_floating_reductions(i32 %initial, <2 x i32> %bits, <2 x i1> %mask, i32 %evl) {
  %start = bitcast i32 %initial to float
  %values = bitcast <2 x i32> %bits to <2 x float>
  %sum = call float @llvm.vp.reduce.fadd.v2f32(float %start, <2 x float> %values, <2 x i1> %mask, i32 %evl)
  %product = call float @llvm.vp.reduce.fmul.v2f32(float %start, <2 x float> %values, <2 x i1> %mask, i32 %evl)
  %minnum = call float @llvm.vp.reduce.fmin.v2f32(float %start, <2 x float> %values, <2 x i1> %mask, i32 %evl)
  %maxnum = call float @llvm.vp.reduce.fmax.v2f32(float %start, <2 x float> %values, <2 x i1> %mask, i32 %evl)
  %minimum = call float @llvm.vp.reduce.fminimum.v2f32(float %start, <2 x float> %values, <2 x i1> %mask, i32 %evl)
  %maximum = call float @llvm.vp.reduce.fmaximum.v2f32(float %start, <2 x float> %values, <2 x i1> %mask, i32 %evl)
  %sum_bits = bitcast float %sum to i32
  %product_bits = bitcast float %product to i32
  %minnum_bits = bitcast float %minnum to i32
  %maxnum_bits = bitcast float %maxnum to i32
  %minimum_bits = bitcast float %minimum to i32
  %maximum_bits = bitcast float %maximum to i32
  %r0 = insertelement <6 x i32> poison, i32 %sum_bits, i32 0
  %r1 = insertelement <6 x i32> %r0, i32 %product_bits, i32 1
  %r2 = insertelement <6 x i32> %r1, i32 %minnum_bits, i32 2
  %r3 = insertelement <6 x i32> %r2, i32 %maxnum_bits, i32 3
  %r4 = insertelement <6 x i32> %r3, i32 %minimum_bits, i32 4
  %r5 = insertelement <6 x i32> %r4, i32 %maximum_bits, i32 5
  ret <6 x i32> %r5
}
