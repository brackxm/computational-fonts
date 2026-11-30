; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

define i128 @literal(i128 %raw) {
  %value = bitcast i128 %raw to fp128
  %remainder = frem fp128 %value, -3.0
  %bits = bitcast fp128 %remainder to i128
  ret i128 %bits
}

define i128 @widened(i32 %left, i32 %right) {
  %a = bitcast i32 %left to float
  %b = bitcast i32 %right to float
  %wide_a = fpext float %a to fp128
  %wide_b = fpext float %b to fp128
  %remainder = frem fp128 %wide_a, %wide_b
  %bits = bitcast fp128 %remainder to i128
  ret i128 %bits
}
