; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare half @llvm.experimental.constrained.sqrt.f16(half, metadata, metadata)

define <5 x half> @constrained_half_square_root(half %value) strictfp {
sqrt:
  %sqrt_nearest = call half @llvm.experimental.constrained.sqrt.f16(half %value,
    metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %sqrt_nearest_away = call half @llvm.experimental.constrained.sqrt.f16(half %value,
    metadata !"round.tonearestaway", metadata !"fpexcept.ignore") strictfp
  %sqrt_upward = call half @llvm.experimental.constrained.sqrt.f16(half %value,
    metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %sqrt_downward = call half @llvm.experimental.constrained.sqrt.f16(half %value,
    metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %sqrt_toward_zero = call half @llvm.experimental.constrained.sqrt.f16(half %value,
    metadata !"round.towardzero", metadata !"fpexcept.ignore") strictfp
  %sqrt_result0 = insertelement <5 x half> poison, half %sqrt_nearest, i32 0
  %sqrt_result1 = insertelement <5 x half> %sqrt_result0, half %sqrt_nearest_away, i32 1
  %sqrt_result2 = insertelement <5 x half> %sqrt_result1, half %sqrt_upward, i32 2
  %sqrt_result3 = insertelement <5 x half> %sqrt_result2, half %sqrt_downward, i32 3
  %sqrt_result4 = insertelement <5 x half> %sqrt_result3, half %sqrt_toward_zero, i32 4
  ret <5 x half> %sqrt_result4
}
