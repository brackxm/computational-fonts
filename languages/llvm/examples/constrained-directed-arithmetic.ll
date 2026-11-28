; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare float @llvm.experimental.constrained.fadd.f32(float, float, metadata, metadata)
declare float @llvm.experimental.constrained.fsub.f32(float, float, metadata, metadata)
declare float @llvm.experimental.constrained.fmul.f32(float, float, metadata, metadata)

define <4 x i32> @constrained_directed_arithmetic(i32 %left, i32 %right) strictfp {
  %a = bitcast i32 %left to float
  %b = bitcast i32 %right to float
  %sum = call float @llvm.experimental.constrained.fadd.f32(float %a, float %b,
                                                            metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %difference = call float @llvm.experimental.constrained.fsub.f32(float %a, float %b,
                                                                   metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %product_zero = call float @llvm.experimental.constrained.fmul.f32(float %a, float %b,
                                                                     metadata !"round.towardzero", metadata !"fpexcept.ignore") strictfp
  %product_away = call float @llvm.experimental.constrained.fmul.f32(float %a, float %b,
                                                                     metadata !"round.tonearestaway", metadata !"fpexcept.ignore") strictfp
  %sum_bits = bitcast float %sum to i32
  %difference_bits = bitcast float %difference to i32
  %product_zero_bits = bitcast float %product_zero to i32
  %product_away_bits = bitcast float %product_away to i32
  %r0 = insertelement <4 x i32> poison, i32 %sum_bits, i32 0
  %r1 = insertelement <4 x i32> %r0, i32 %difference_bits, i32 1
  %r2 = insertelement <4 x i32> %r1, i32 %product_zero_bits, i32 2
  %r3 = insertelement <4 x i32> %r2, i32 %product_away_bits, i32 3
  ret <4 x i32> %r3
}
