; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare float @llvm.experimental.constrained.fma.f32(float, float, float, metadata, metadata)
declare float @llvm.experimental.constrained.fmuladd.f32(float, float, float, metadata, metadata)

define <3 x i32> @constrained_directed_fused(i32 %left, i32 %right, i32 %addend) strictfp {
  %a = bitcast i32 %left to float
  %b = bitcast i32 %right to float
  %c = bitcast i32 %addend to float
  %down = call float @llvm.experimental.constrained.fma.f32(float %a, float %b, float %c,
      metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %up = call float @llvm.experimental.constrained.fmuladd.f32(float %a, float %b, float %c,
      metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %away = call float @llvm.experimental.constrained.fma.f32(float %a, float %b, float %c,
      metadata !"round.tonearestaway", metadata !"fpexcept.ignore") strictfp
  %down_bits = bitcast float %down to i32
  %up_bits = bitcast float %up to i32
  %away_bits = bitcast float %away to i32
  %r0 = insertelement <3 x i32> poison, i32 %down_bits, i32 0
  %r1 = insertelement <3 x i32> %r0, i32 %up_bits, i32 1
  %r2 = insertelement <3 x i32> %r1, i32 %away_bits, i32 2
  ret <3 x i32> %r2
}
