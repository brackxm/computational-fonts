; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare float @llvm.experimental.constrained.minnum.f32(float, float, metadata)
declare float @llvm.experimental.constrained.ldexp.f32.i32(float, i32, metadata, metadata)
declare float @llvm.experimental.constrained.rint.f32(float, metadata, metadata)
declare float @llvm.experimental.constrained.nearbyint.f32(float, metadata, metadata)
declare i32 @llvm.experimental.constrained.lrint.i32.f32(float, metadata, metadata)

define <5 x i32> @constrained_scaling_rounding(i32 %left, i32 %right, i32 %exponent) strictfp {
  %a = bitcast i32 %left to float
  %b = bitcast i32 %right to float
  %minimum = call float @llvm.experimental.constrained.minnum.f32(float %a, float %b,
                                                                 metadata !"fpexcept.ignore") strictfp
  %scaled = call float @llvm.experimental.constrained.ldexp.f32.i32(float %minimum, i32 %exponent,
                                                                   metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %up = call float @llvm.experimental.constrained.rint.f32(float %scaled,
                                                           metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %down = call float @llvm.experimental.constrained.nearbyint.f32(float %scaled,
                                                                 metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %ties_away = call float @llvm.experimental.constrained.rint.f32(float %scaled,
                                                                  metadata !"round.tonearestaway", metadata !"fpexcept.ignore") strictfp
  %integer = call i32 @llvm.experimental.constrained.lrint.i32.f32(float %scaled,
                                                                  metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %scaled_bits = bitcast float %scaled to i32
  %up_bits = bitcast float %up to i32
  %down_bits = bitcast float %down to i32
  %ties_away_bits = bitcast float %ties_away to i32
  %r0 = insertelement <5 x i32> poison, i32 %scaled_bits, i32 0
  %r1 = insertelement <5 x i32> %r0, i32 %up_bits, i32 1
  %r2 = insertelement <5 x i32> %r1, i32 %down_bits, i32 2
  %r3 = insertelement <5 x i32> %r2, i32 %ties_away_bits, i32 3
  %r4 = insertelement <5 x i32> %r3, i32 %integer, i32 4
  ret <5 x i32> %r4
}
