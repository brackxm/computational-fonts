; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare float @llvm.experimental.constrained.powi.f32(float, i32, metadata, metadata)

define i32 @floating_powi(i32 %bits) strictfp {
  %base = bitcast i32 %bits to float
  %cubed = call float @llvm.experimental.constrained.powi.f32(float %base, i32 3,
                                                               metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %result = bitcast float %cubed to i32
  ret i32 %result
}
