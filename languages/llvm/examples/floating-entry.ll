; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

%entry_result = type { float, <2 x double>, half, i32 }

define %entry_result @floating_entry(float %value, <2 x double> %pair, half %offset, i32 %label) {
  %offset_wide = fpext half %offset to float
  %single = fadd float %value, %offset_wide
  %value_wide = fpext float %value to double
  %first = extractelement <2 x double> %pair, i32 0
  %total = fadd double %first, %value_wide
  %updated = insertelement <2 x double> %pair, double %total, i32 0
  %r0 = insertvalue %entry_result poison, float %single, 0
  %r1 = insertvalue %entry_result %r0, <2 x double> %updated, 1
  %r2 = insertvalue %entry_result %r1, half %offset, 2
  %r3 = insertvalue %entry_result %r2, i32 %label, 3
  ret %entry_result %r3
}
