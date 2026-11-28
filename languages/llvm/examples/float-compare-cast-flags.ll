; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

define { i1, float, double } @float_compare_cast_flags(double %wide, float %small) {
  %narrow = fptrunc nnan ninf double %wide to float
  %extended = fpext nnan ninf float %small to double
  %less = fcmp nnan ninf olt float %narrow, %small
  %r0 = insertvalue { i1, float, double } poison, i1 %less, 0
  %r1 = insertvalue { i1, float, double } %r0, float %narrow, 1
  %r2 = insertvalue { i1, float, double } %r1, double %extended, 2
  ret { i1, float, double } %r2
}
