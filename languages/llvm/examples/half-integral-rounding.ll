; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare half @llvm.floor.f16(half)
declare half @llvm.ceil.f16(half)
declare half @llvm.trunc.f16(half)
declare half @llvm.round.f16(half)
declare half @llvm.roundeven.f16(half)
declare half @llvm.rint.f16(half)
declare half @llvm.nearbyint.f16(half)

define { half, half, half, half, half, half, half } @half_integral_rounding(half %value) {
  %floor = call half @llvm.floor.f16(half %value)
  %ceil = call half @llvm.ceil.f16(half %value)
  %trunc = call half @llvm.trunc.f16(half %value)
  %round = call half @llvm.round.f16(half %value)
  %roundeven = call half @llvm.roundeven.f16(half %value)
  %rint = call half @llvm.rint.f16(half %value)
  %nearbyint = call half @llvm.nearbyint.f16(half %value)
  %r0 = insertvalue { half, half, half, half, half, half, half } poison, half %floor, 0
  %r1 = insertvalue { half, half, half, half, half, half, half } %r0, half %ceil, 1
  %r2 = insertvalue { half, half, half, half, half, half, half } %r1, half %trunc, 2
  %r3 = insertvalue { half, half, half, half, half, half, half } %r2, half %round, 3
  %r4 = insertvalue { half, half, half, half, half, half, half } %r3, half %roundeven, 4
  %r5 = insertvalue { half, half, half, half, half, half, half } %r4, half %rint, 5
  %r6 = insertvalue { half, half, half, half, half, half, half } %r5, half %nearbyint, 6
  ret { half, half, half, half, half, half, half } %r6
}
