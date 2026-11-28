; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare half @llvm.fma.f16(half, half, half)
declare half @llvm.fmuladd.f16(half, half, half)

define { half, half } @half_fused(half %left, half %right, half %addend) {
  %fused = call half @llvm.fma.f16(half %left, half %right, half %addend)
  %contractible = call half @llvm.fmuladd.f16(half %left, half %right, half %addend)
  %r0 = insertvalue { half, half } poison, half %fused, 0
  %r1 = insertvalue { half, half } %r0, half %contractible, 1
  ret { half, half } %r1
}
