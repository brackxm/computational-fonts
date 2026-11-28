; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare half @llvm.experimental.constrained.fma.f16(half, half, half, metadata, metadata)
declare half @llvm.experimental.constrained.fmuladd.f16(half, half, half, metadata, metadata)

define <5 x half> @constrained_half_fused(
    half %left, half %right, half %addend, i1 %contract) strictfp {
entry:
  br i1 %contract, label %fmuladd, label %fma

fma:
  %fma_nearest = call half @llvm.experimental.constrained.fma.f16(half %left, half %right, half %addend,
    metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %fma_nearest_away = call half @llvm.experimental.constrained.fma.f16(half %left, half %right, half %addend,
    metadata !"round.tonearestaway", metadata !"fpexcept.ignore") strictfp
  %fma_upward = call half @llvm.experimental.constrained.fma.f16(half %left, half %right, half %addend,
    metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %fma_downward = call half @llvm.experimental.constrained.fma.f16(half %left, half %right, half %addend,
    metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %fma_toward_zero = call half @llvm.experimental.constrained.fma.f16(half %left, half %right, half %addend,
    metadata !"round.towardzero", metadata !"fpexcept.ignore") strictfp
  %fma_result0 = insertelement <5 x half> poison, half %fma_nearest, i32 0
  %fma_result1 = insertelement <5 x half> %fma_result0, half %fma_nearest_away, i32 1
  %fma_result2 = insertelement <5 x half> %fma_result1, half %fma_upward, i32 2
  %fma_result3 = insertelement <5 x half> %fma_result2, half %fma_downward, i32 3
  %fma_result4 = insertelement <5 x half> %fma_result3, half %fma_toward_zero, i32 4
  ret <5 x half> %fma_result4

fmuladd:
  %fmuladd_nearest = call half @llvm.experimental.constrained.fmuladd.f16(half %left, half %right, half %addend,
    metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %fmuladd_nearest_away = call half @llvm.experimental.constrained.fmuladd.f16(half %left, half %right, half %addend,
    metadata !"round.tonearestaway", metadata !"fpexcept.ignore") strictfp
  %fmuladd_upward = call half @llvm.experimental.constrained.fmuladd.f16(half %left, half %right, half %addend,
    metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %fmuladd_downward = call half @llvm.experimental.constrained.fmuladd.f16(half %left, half %right, half %addend,
    metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %fmuladd_toward_zero = call half @llvm.experimental.constrained.fmuladd.f16(half %left, half %right, half %addend,
    metadata !"round.towardzero", metadata !"fpexcept.ignore") strictfp
  %fmuladd_result0 = insertelement <5 x half> poison, half %fmuladd_nearest, i32 0
  %fmuladd_result1 = insertelement <5 x half> %fmuladd_result0, half %fmuladd_nearest_away, i32 1
  %fmuladd_result2 = insertelement <5 x half> %fmuladd_result1, half %fmuladd_upward, i32 2
  %fmuladd_result3 = insertelement <5 x half> %fmuladd_result2, half %fmuladd_downward, i32 3
  %fmuladd_result4 = insertelement <5 x half> %fmuladd_result3, half %fmuladd_toward_zero, i32 4
  ret <5 x half> %fmuladd_result4
}
