; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

define i64 @floating_remainder_power_of_two(i64 %bits) {
  %source = bitcast i64 %bits to double
  %remainder = frem double %source, -5.000000e-01
  %result = bitcast double %remainder to i64
  ret i64 %result
}
