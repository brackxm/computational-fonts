; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare float @llvm.experimental.constrained.fma.f32(float, float, float, metadata, metadata)
declare float @llvm.experimental.constrained.sqrt.f32(float, metadata, metadata)
declare float @llvm.experimental.constrained.floor.f32(float, metadata)
declare float @llvm.experimental.constrained.rint.f32(float, metadata, metadata)
declare i64 @llvm.experimental.constrained.llround.i64.f32(float, metadata)

%math_result = type { i32, i32, i32, i32, i64 }

define %math_result @constrained_math_rounding(i32 %left, i32 %right, i32 %adjustment) strictfp {
  %a = bitcast i32 %left to float
  %b = bitcast i32 %right to float
  %c = bitcast i32 %adjustment to float
  %fused = call float @llvm.experimental.constrained.fma.f32(float %a, float %b, float %c,
                                                            metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %root = call float @llvm.experimental.constrained.sqrt.f32(float %b,
                                                             metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %floor = call float @llvm.experimental.constrained.floor.f32(float %c, metadata !"fpexcept.ignore") strictfp
  %nearest = call float @llvm.experimental.constrained.rint.f32(float %c,
                                                                metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %away = call i64 @llvm.experimental.constrained.llround.i64.f32(float %c, metadata !"fpexcept.ignore") strictfp
  %fused_bits = bitcast float %fused to i32
  %root_bits = bitcast float %root to i32
  %floor_bits = bitcast float %floor to i32
  %nearest_bits = bitcast float %nearest to i32
  %r0 = insertvalue %math_result poison, i32 %fused_bits, 0
  %r1 = insertvalue %math_result %r0, i32 %root_bits, 1
  %r2 = insertvalue %math_result %r1, i32 %floor_bits, 2
  %r3 = insertvalue %math_result %r2, i32 %nearest_bits, 3
  %r4 = insertvalue %math_result %r3, i64 %away, 4
  ret %math_result %r4
}
