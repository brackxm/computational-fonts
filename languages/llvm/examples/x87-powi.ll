; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare x86_fp80 @llvm.powi.f80.i32(x86_fp80, i32)

define i80 @square(i80 %raw) {
  %base = bitcast i80 %raw to x86_fp80
  %power = call x86_fp80 @llvm.powi.f80.i32(x86_fp80 %base, i32 2)
  %bits = bitcast x86_fp80 %power to i80
  ret i80 %bits
}

define i80 @conditional_reciprocal(i80 %raw, i1 %reciprocal) {
  %base = bitcast i80 %raw to x86_fp80
  %exponent = sext i1 %reciprocal to i32
  %power = call x86_fp80 @llvm.powi.f80.i32(x86_fp80 %base, i32 %exponent)
  %bits = bitcast x86_fp80 %power to i80
  ret i80 %bits
}

define i80 @power_of_two(i32 %exponent) {
  %power = call x86_fp80 @llvm.powi.f80.i32(x86_fp80 -2.0, i32 %exponent)
  %bits = bitcast x86_fp80 %power to i80
  ret i80 %bits
}
