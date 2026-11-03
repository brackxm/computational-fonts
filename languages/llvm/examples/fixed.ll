; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
declare <2 x i8> @llvm.smul.fix.sat.v2i8(<2 x i8>,<2 x i8>,i32)
declare i128 @llvm.sdiv.fix.i128(i128,i128,i32)
define <2 x i8> @fixed_vector(<2 x i8> %a,<2 x i8> %b) {
  %r=call <2 x i8> @llvm.smul.fix.sat.v2i8(<2 x i8> %a,<2 x i8> %b,i32 4)
  ret <2 x i8> %r
}
; Bounded-width entry, wide result and a constant divisor keep this circuit small.
define i128 @fixed_wide_div(i64 %a) {
  %x=sext i64 %a to i128
  %r=call i128 @llvm.sdiv.fix.i128(i128 %x,i128 13,i32 31)
  ret i128 %r
}
