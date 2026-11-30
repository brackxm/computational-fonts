; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare fp128 @llvm.powi.f128.i32(fp128, i32)

define i128 @square(i128 %raw) {
  %base = bitcast i128 %raw to fp128
  %power = call fp128 @llvm.powi.f128.i32(fp128 %base, i32 2)
  %bits = bitcast fp128 %power to i128
  ret i128 %bits
}

define i128 @fourth(i128 %raw) {
  %base = bitcast i128 %raw to fp128
  %power = call fp128 @llvm.powi.f128.i32(fp128 %base, i32 4)
  %bits = bitcast fp128 %power to i128
  ret i128 %bits
}

define i128 @conditional_reciprocal(i128 %raw, i1 %reciprocal) {
  %base = bitcast i128 %raw to fp128
  %exponent = sext i1 %reciprocal to i32
  %power = call fp128 @llvm.powi.f128.i32(fp128 %base, i32 %exponent)
  %bits = bitcast fp128 %power to i128
  ret i128 %bits
}

define i128 @power_of_two(i32 %exponent) {
  %power = call fp128 @llvm.powi.f128.i32(fp128 -2.0, i32 %exponent)
  %bits = bitcast fp128 %power to i128
  ret i128 %bits
}

define i128 @fractional_power_of_two(i32 %exponent) {
  %power = call fp128 @llvm.powi.f128.i32(fp128 -0.5, i32 %exponent)
  %bits = bitcast fp128 %power to i128
  ret i128 %bits
}
