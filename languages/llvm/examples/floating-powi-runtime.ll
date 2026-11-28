; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare float @llvm.experimental.constrained.powi.f32(float, i32, metadata, metadata)

define i32 @floating_powi_runtime(i32 %bits, i2 %exponent) strictfp {
  %base = bitcast i32 %bits to float
  %power = zext i2 %exponent to i32
  %raised = call float @llvm.experimental.constrained.powi.f32(float %base, i32 %power,
      metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %result = bitcast float %raised to i32
  ret i32 %result
}
