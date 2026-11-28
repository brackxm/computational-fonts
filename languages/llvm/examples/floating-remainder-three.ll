; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

define i64 @floating_remainder_three(i64 %bits) {
  %source = bitcast i64 %bits to double
  %remainder = frem double %source, -3.0
  %result = bitcast double %remainder to i64
  ret i64 %result
}
