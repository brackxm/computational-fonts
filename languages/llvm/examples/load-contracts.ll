; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Dynamic range contract: -2, -1, 0 and 1 are valid i8 results.
define i8 @range_guard(i8 %value) {
entry:
  %slot = alloca i8
  store i8 %value, ptr %slot
  %result = load i8, ptr %slot, !range !0
  ret i8 %result
}
!0 = !{i8 -2, i8 2}
