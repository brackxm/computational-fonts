; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare half @llvm.experimental.constrained.fadd.f16(half, half, metadata, metadata)
declare half @llvm.experimental.constrained.fsub.f16(half, half, metadata, metadata)
declare half @llvm.experimental.constrained.fmul.f16(half, half, metadata, metadata)
declare half @llvm.experimental.constrained.fdiv.f16(half, half, metadata, metadata)
declare half @llvm.experimental.constrained.frem.f16(half, half, metadata, metadata)

define <5 x half> @constrained_half_arithmetic(half %left, half %right, i3 %operation) strictfp {
entry:
  switch i3 %operation, label %frem [
    i3 0, label %fadd
    i3 1, label %fsub
    i3 2, label %fmul
    i3 3, label %fdiv
  ]

fadd:
  %fadd_nearest = call half @llvm.experimental.constrained.fadd.f16(half %left, half %right,
    metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %fadd_nearest_away = call half @llvm.experimental.constrained.fadd.f16(half %left, half %right,
    metadata !"round.tonearestaway", metadata !"fpexcept.ignore") strictfp
  %fadd_upward = call half @llvm.experimental.constrained.fadd.f16(half %left, half %right,
    metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %fadd_downward = call half @llvm.experimental.constrained.fadd.f16(half %left, half %right,
    metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %fadd_toward_zero = call half @llvm.experimental.constrained.fadd.f16(half %left, half %right,
    metadata !"round.towardzero", metadata !"fpexcept.ignore") strictfp
  %fadd_result0 = insertelement <5 x half> poison, half %fadd_nearest, i32 0
  %fadd_result1 = insertelement <5 x half> %fadd_result0, half %fadd_nearest_away, i32 1
  %fadd_result2 = insertelement <5 x half> %fadd_result1, half %fadd_upward, i32 2
  %fadd_result3 = insertelement <5 x half> %fadd_result2, half %fadd_downward, i32 3
  %fadd_result4 = insertelement <5 x half> %fadd_result3, half %fadd_toward_zero, i32 4
  ret <5 x half> %fadd_result4

fsub:
  %fsub_nearest = call half @llvm.experimental.constrained.fsub.f16(half %left, half %right,
    metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %fsub_nearest_away = call half @llvm.experimental.constrained.fsub.f16(half %left, half %right,
    metadata !"round.tonearestaway", metadata !"fpexcept.ignore") strictfp
  %fsub_upward = call half @llvm.experimental.constrained.fsub.f16(half %left, half %right,
    metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %fsub_downward = call half @llvm.experimental.constrained.fsub.f16(half %left, half %right,
    metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %fsub_toward_zero = call half @llvm.experimental.constrained.fsub.f16(half %left, half %right,
    metadata !"round.towardzero", metadata !"fpexcept.ignore") strictfp
  %fsub_result0 = insertelement <5 x half> poison, half %fsub_nearest, i32 0
  %fsub_result1 = insertelement <5 x half> %fsub_result0, half %fsub_nearest_away, i32 1
  %fsub_result2 = insertelement <5 x half> %fsub_result1, half %fsub_upward, i32 2
  %fsub_result3 = insertelement <5 x half> %fsub_result2, half %fsub_downward, i32 3
  %fsub_result4 = insertelement <5 x half> %fsub_result3, half %fsub_toward_zero, i32 4
  ret <5 x half> %fsub_result4

fmul:
  %fmul_nearest = call half @llvm.experimental.constrained.fmul.f16(half %left, half %right,
    metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %fmul_nearest_away = call half @llvm.experimental.constrained.fmul.f16(half %left, half %right,
    metadata !"round.tonearestaway", metadata !"fpexcept.ignore") strictfp
  %fmul_upward = call half @llvm.experimental.constrained.fmul.f16(half %left, half %right,
    metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %fmul_downward = call half @llvm.experimental.constrained.fmul.f16(half %left, half %right,
    metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %fmul_toward_zero = call half @llvm.experimental.constrained.fmul.f16(half %left, half %right,
    metadata !"round.towardzero", metadata !"fpexcept.ignore") strictfp
  %fmul_result0 = insertelement <5 x half> poison, half %fmul_nearest, i32 0
  %fmul_result1 = insertelement <5 x half> %fmul_result0, half %fmul_nearest_away, i32 1
  %fmul_result2 = insertelement <5 x half> %fmul_result1, half %fmul_upward, i32 2
  %fmul_result3 = insertelement <5 x half> %fmul_result2, half %fmul_downward, i32 3
  %fmul_result4 = insertelement <5 x half> %fmul_result3, half %fmul_toward_zero, i32 4
  ret <5 x half> %fmul_result4

fdiv:
  %fdiv_nearest = call half @llvm.experimental.constrained.fdiv.f16(half %left, half %right,
    metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %fdiv_nearest_away = call half @llvm.experimental.constrained.fdiv.f16(half %left, half %right,
    metadata !"round.tonearestaway", metadata !"fpexcept.ignore") strictfp
  %fdiv_upward = call half @llvm.experimental.constrained.fdiv.f16(half %left, half %right,
    metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %fdiv_downward = call half @llvm.experimental.constrained.fdiv.f16(half %left, half %right,
    metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %fdiv_toward_zero = call half @llvm.experimental.constrained.fdiv.f16(half %left, half %right,
    metadata !"round.towardzero", metadata !"fpexcept.ignore") strictfp
  %fdiv_result0 = insertelement <5 x half> poison, half %fdiv_nearest, i32 0
  %fdiv_result1 = insertelement <5 x half> %fdiv_result0, half %fdiv_nearest_away, i32 1
  %fdiv_result2 = insertelement <5 x half> %fdiv_result1, half %fdiv_upward, i32 2
  %fdiv_result3 = insertelement <5 x half> %fdiv_result2, half %fdiv_downward, i32 3
  %fdiv_result4 = insertelement <5 x half> %fdiv_result3, half %fdiv_toward_zero, i32 4
  ret <5 x half> %fdiv_result4

frem:
  %frem_nearest = call half @llvm.experimental.constrained.frem.f16(half %left, half %right,
    metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %frem_nearest_away = call half @llvm.experimental.constrained.frem.f16(half %left, half %right,
    metadata !"round.tonearestaway", metadata !"fpexcept.ignore") strictfp
  %frem_upward = call half @llvm.experimental.constrained.frem.f16(half %left, half %right,
    metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %frem_downward = call half @llvm.experimental.constrained.frem.f16(half %left, half %right,
    metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %frem_toward_zero = call half @llvm.experimental.constrained.frem.f16(half %left, half %right,
    metadata !"round.towardzero", metadata !"fpexcept.ignore") strictfp
  %frem_result0 = insertelement <5 x half> poison, half %frem_nearest, i32 0
  %frem_result1 = insertelement <5 x half> %frem_result0, half %frem_nearest_away, i32 1
  %frem_result2 = insertelement <5 x half> %frem_result1, half %frem_upward, i32 2
  %frem_result3 = insertelement <5 x half> %frem_result2, half %frem_downward, i32 3
  %frem_result4 = insertelement <5 x half> %frem_result3, half %frem_toward_zero, i32 4
  ret <5 x half> %frem_result4
}
