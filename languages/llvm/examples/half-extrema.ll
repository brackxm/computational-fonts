; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare half @llvm.minimum.f16(half, half)
declare half @llvm.maximum.f16(half, half)
declare half @llvm.minnum.f16(half, half)
declare half @llvm.maxnum.f16(half, half)
declare half @llvm.minimumnum.f16(half, half)
declare half @llvm.maximumnum.f16(half, half)

define { half, half, half, half, half, half } @half_extrema(half %left, half %right) {
  %minimum = call half @llvm.minimum.f16(half %left, half %right)
  %maximum = call half @llvm.maximum.f16(half %left, half %right)
  %minnum = call half @llvm.minnum.f16(half %left, half %right)
  %maxnum = call half @llvm.maxnum.f16(half %left, half %right)
  %minimumnum = call half @llvm.minimumnum.f16(half %left, half %right)
  %maximumnum = call half @llvm.maximumnum.f16(half %left, half %right)
  %r0 = insertvalue { half, half, half, half, half, half } poison, half %minimum, 0
  %r1 = insertvalue { half, half, half, half, half, half } %r0, half %maximum, 1
  %r2 = insertvalue { half, half, half, half, half, half } %r1, half %minnum, 2
  %r3 = insertvalue { half, half, half, half, half, half } %r2, half %maxnum, 3
  %r4 = insertvalue { half, half, half, half, half, half } %r3, half %minimumnum, 4
  %r5 = insertvalue { half, half, half, half, half, half } %r4, half %maximumnum, 5
  ret { half, half, half, half, half, half } %r5
}
