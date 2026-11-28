; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare float @llvm.experimental.constrained.fdiv.f32(float, float, metadata, metadata)

define <3 x i32> @constrained_directed_division(i32 %dividend, i32 %divisor) strictfp {
  %a = bitcast i32 %dividend to float
  %b = bitcast i32 %divisor to float
  %down = call float @llvm.experimental.constrained.fdiv.f32(float %a, float %b,
      metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %up = call float @llvm.experimental.constrained.fdiv.f32(float %a, float %b,
      metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %away = call float @llvm.experimental.constrained.fdiv.f32(float %a, float %b,
      metadata !"round.tonearestaway", metadata !"fpexcept.ignore") strictfp
  %down_bits = bitcast float %down to i32
  %up_bits = bitcast float %up to i32
  %away_bits = bitcast float %away to i32
  %r0 = insertelement <3 x i32> poison, i32 %down_bits, i32 0
  %r1 = insertelement <3 x i32> %r0, i32 %up_bits, i32 1
  %r2 = insertelement <3 x i32> %r1, i32 %away_bits, i32 2
  ret <3 x i32> %r2
}
