; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare half @llvm.vector.reduce.fmin.v4f16(<4 x half>)
declare half @llvm.vector.reduce.fmax.v4f16(<4 x half>)
declare half @llvm.vector.reduce.fminimum.v4f16(<4 x half>)
declare half @llvm.vector.reduce.fmaximum.v4f16(<4 x half>)

define { half, half, half, half } @half_extrema_reductions(<4 x half> %values) {
  %numeric_min = call half @llvm.vector.reduce.fmin.v4f16(<4 x half> %values)
  %numeric_max = call half @llvm.vector.reduce.fmax.v4f16(<4 x half> %values)
  %minimum = call half @llvm.vector.reduce.fminimum.v4f16(<4 x half> %values)
  %maximum = call half @llvm.vector.reduce.fmaximum.v4f16(<4 x half> %values)
  %r0 = insertvalue { half, half, half, half } poison, half %numeric_min, 0
  %r1 = insertvalue { half, half, half, half } %r0, half %numeric_max, 1
  %r2 = insertvalue { half, half, half, half } %r1, half %minimum, 2
  %r3 = insertvalue { half, half, half, half } %r2, half %maximum, 3
  ret { half, half, half, half } %r3
}
