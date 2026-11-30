; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

define i128 @compute(i128 %left, i128 %right) {
  %a = bitcast i128 %left to fp128
  %b = bitcast i128 %right to fp128
  %quotient = fdiv fp128 %a, %b
  %bits = bitcast fp128 %quotient to i128
  ret i128 %bits
}
