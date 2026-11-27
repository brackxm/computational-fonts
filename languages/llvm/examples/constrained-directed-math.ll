; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare float @llvm.experimental.constrained.sqrt.f32(float, metadata, metadata)
declare float @llvm.experimental.constrained.ldexp.f32.i32(float, i32, metadata, metadata)

define <4 x i32> @constrained_directed_math(i32 %bits, i32 %exponent) strictfp {
  %data = bitcast i32 %bits to float
  %root_down = call float @llvm.experimental.constrained.sqrt.f32(float %data,
                                                                   metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %root_up = call float @llvm.experimental.constrained.sqrt.f32(float %data,
                                                                 metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %scale_zero = call float @llvm.experimental.constrained.ldexp.f32.i32(float %data, i32 %exponent,
                                                                         metadata !"round.towardzero", metadata !"fpexcept.ignore") strictfp
  %scale_up = call float @llvm.experimental.constrained.ldexp.f32.i32(float %data, i32 %exponent,
                                                                       metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %root_down_bits = bitcast float %root_down to i32
  %root_up_bits = bitcast float %root_up to i32
  %scale_zero_bits = bitcast float %scale_zero to i32
  %scale_up_bits = bitcast float %scale_up to i32
  %r0 = insertelement <4 x i32> poison, i32 %root_down_bits, i32 0
  %r1 = insertelement <4 x i32> %r0, i32 %root_up_bits, i32 1
  %r2 = insertelement <4 x i32> %r1, i32 %scale_zero_bits, i32 2
  %r3 = insertelement <4 x i32> %r2, i32 %scale_up_bits, i32 3
  ret <4 x i32> %r3
}
