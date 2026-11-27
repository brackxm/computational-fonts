; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare float @llvm.fptrunc.round.f32.f64(double, metadata)

define <5 x i32> @directed_fptrunc(i64 %bits) {
  %input = bitcast i64 %bits to double
  %nearest = call float @llvm.fptrunc.round.f32.f64(double %input, metadata !"round.tonearest")
  %nearest_away = call float @llvm.fptrunc.round.f32.f64(double %input, metadata !"round.tonearestaway")
  %downward = call float @llvm.fptrunc.round.f32.f64(double %input, metadata !"round.downward")
  %upward = call float @llvm.fptrunc.round.f32.f64(double %input, metadata !"round.upward")
  %toward_zero = call float @llvm.fptrunc.round.f32.f64(double %input, metadata !"round.towardzero")
  %nearest_bits = bitcast float %nearest to i32
  %nearest_away_bits = bitcast float %nearest_away to i32
  %downward_bits = bitcast float %downward to i32
  %upward_bits = bitcast float %upward to i32
  %toward_zero_bits = bitcast float %toward_zero to i32
  %r0 = insertelement <5 x i32> poison, i32 %nearest_bits, i32 0
  %r1 = insertelement <5 x i32> %r0, i32 %nearest_away_bits, i32 1
  %r2 = insertelement <5 x i32> %r1, i32 %downward_bits, i32 2
  %r3 = insertelement <5 x i32> %r2, i32 %upward_bits, i32 3
  %r4 = insertelement <5 x i32> %r3, i32 %toward_zero_bits, i32 4
  ret <5 x i32> %r4
}
