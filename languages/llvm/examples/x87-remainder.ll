; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

define i80 @literal(i80 %raw) {
  %value = bitcast i80 %raw to x86_fp80
  %remainder = frem x86_fp80 %value, 0xKC000C000000000000000
  %bits = bitcast x86_fp80 %remainder to i80
  ret i80 %bits
}

define i80 @widened(i32 %left, i32 %right) {
  %a = bitcast i32 %left to float
  %b = bitcast i32 %right to float
  %wide_a = fpext float %a to x86_fp80
  %wide_b = fpext float %b to x86_fp80
  %remainder = frem x86_fp80 %wide_a, %wide_b
  %bits = bitcast x86_fp80 %remainder to i80
  ret i80 %bits
}
