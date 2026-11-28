; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

define internal nofpclass(sub) float @multiply(float nofpclass(zero) %left, float %right) {
  %product = fmul nnan ninf float %left, %right
  ret float %product
}

define i32 @floating_contracts(i32 %left, i32 %right) {
  %a = bitcast i32 %left to float
  %b = bitcast i32 %right to float
  %product = call float @multiply(float %a, float %b)
  %bits = bitcast float %product to i32
  ret i32 %bits
}
