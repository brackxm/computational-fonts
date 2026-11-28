; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

define { i1, half, half, float, double } @half_compare_cast_flags(double %wide, float %single, half %small) {
  %from_wide = fptrunc nnan ninf nsz double %wide to half
  %from_single = fptrunc nnan ninf nsz float %single to half
  %to_single = fpext nnan ninf nsz half %small to float
  %to_wide = fpext nnan ninf nsz half %small to double
  %less = fcmp nnan ninf nsz olt half %from_wide, %from_single
  %r0 = insertvalue { i1, half, half, float, double } poison, i1 %less, 0
  %r1 = insertvalue { i1, half, half, float, double } %r0, half %from_wide, 1
  %r2 = insertvalue { i1, half, half, float, double } %r1, half %from_single, 2
  %r3 = insertvalue { i1, half, half, float, double } %r2, float %to_single, 3
  %r4 = insertvalue { i1, half, half, float, double } %r3, double %to_wide, 4
  ret { i1, half, half, float, double } %r4
}
