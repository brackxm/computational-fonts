; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare half @llvm.fabs.f16(half)
declare half @llvm.copysign.f16(half, half)
declare i1 @llvm.is.fpclass.f16(half, i32 immarg)

define { half, half, half, i1, i1 } @half_sign_class_compare(half %value, half %sign) {
  %absolute = call half @llvm.fabs.f16(half %value)
  %negated = fneg half %value
  %copied = call half @llvm.copysign.f16(half %absolute, half %sign)
  %less = fcmp olt half %value, %sign
  %signaling = call i1 @llvm.is.fpclass.f16(half %value, i32 1)
  %r0 = insertvalue { half, half, half, i1, i1 } poison, half %absolute, 0
  %r1 = insertvalue { half, half, half, i1, i1 } %r0, half %negated, 1
  %r2 = insertvalue { half, half, half, i1, i1 } %r1, half %copied, 2
  %r3 = insertvalue { half, half, half, i1, i1 } %r2, i1 %less, 3
  %r4 = insertvalue { half, half, half, i1, i1 } %r3, i1 %signaling, 4
  ret { half, half, half, i1, i1 } %r4
}
