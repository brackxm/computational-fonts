; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare half @llvm.fptrunc.round.f16.f64(double, metadata)
declare half @llvm.experimental.constrained.fptrunc.f16.f64(double, metadata, metadata)
declare float @llvm.experimental.constrained.fpext.f32.f16(half, metadata)

define internal half @narrow_downward(double %value) strictfp {
  %result = call half @llvm.experimental.constrained.fptrunc.f16.f64(double %value,
    metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  ret half %result
}

define internal float @widen(half %value) strictfp {
  %result = call float @llvm.experimental.constrained.fpext.f32.f16(half %value,
    metadata !"fpexcept.ignore") strictfp
  ret float %result
}

define { half, half, float } @half_directed_casts(double %value) {
  %up = call half @llvm.fptrunc.round.f16.f64(double %value, metadata !"round.upward")
  %down = call half @narrow_downward(double %value)
  %wide = call float @widen(half %up)
  %r0 = insertvalue { half, half, float } poison, half %up, 0
  %r1 = insertvalue { half, half, float } %r0, half %down, 1
  %r2 = insertvalue { half, half, float } %r1, float %wide, 2
  ret { half, half, float } %r2
}
