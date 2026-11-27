; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare double @llvm.experimental.constrained.fpext.f64.f32(float, metadata)
declare double @llvm.experimental.constrained.fadd.f64(double, double, metadata, metadata)
declare i1 @llvm.experimental.constrained.fcmp.f64(double, double, metadata, metadata)
declare i1 @llvm.experimental.constrained.fcmps.f64(double, double, metadata, metadata)

%constrained_result = type { i64, i64, i1, i1 }

define %constrained_result @constrained_floating(i32 %source, i64 %increment) strictfp {
  %a = bitcast i32 %source to float
  %b = bitcast i64 %increment to double
  %wide = call double @llvm.experimental.constrained.fpext.f64.f32(float %a, metadata !"fpexcept.ignore") strictfp
  %sum = call double @llvm.experimental.constrained.fadd.f64(double %wide, double %b,
                                                           metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %greater = call i1 @llvm.experimental.constrained.fcmp.f64(double %sum, double %wide,
                                                           metadata !"ogt", metadata !"fpexcept.ignore") strictfp
  %unordered = call i1 @llvm.experimental.constrained.fcmps.f64(double %sum, double %wide,
                                                              metadata !"uno", metadata !"fpexcept.ignore") strictfp
  %wide_bits = bitcast double %wide to i64
  %sum_bits = bitcast double %sum to i64
  %r0 = insertvalue %constrained_result poison, i64 %wide_bits, 0
  %r1 = insertvalue %constrained_result %r0, i64 %sum_bits, 1
  %r2 = insertvalue %constrained_result %r1, i1 %greater, 2
  %r3 = insertvalue %constrained_result %r2, i1 %unordered, 3
  ret %constrained_result %r3
}
