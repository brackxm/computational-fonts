; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

define { half, half } @half_division_remainder(half %dividend, half %divisor) {
  %quotient = fdiv half %dividend, %divisor
  %remainder = frem half %dividend, %divisor
  %r0 = insertvalue { half, half } poison, half %quotient, 0
  %r1 = insertvalue { half, half } %r0, half %remainder, 1
  ret { half, half } %r1
}
