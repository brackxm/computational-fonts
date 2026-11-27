; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare i32 @llvm.lround.i32.f64(double)
declare i64 @llvm.llround.i64.f64(double)
declare i32 @llvm.lrint.i32.f64(double)
declare i64 @llvm.llrint.i64.f64(double)

%result = type { i32, i64, i32, i64 }

define %result @floating_integer_rounding(i64 %bits) {
  %value = bitcast i64 %bits to double
  %round = call i32 @llvm.lround.i32.f64(double %value)
  %round_wide = call i64 @llvm.llround.i64.f64(double %value)
  %rint = call i32 @llvm.lrint.i32.f64(double %value)
  %rint_wide = call i64 @llvm.llrint.i64.f64(double %value)
  %r0 = insertvalue %result poison, i32 %round, 0
  %r1 = insertvalue %result %r0, i64 %round_wide, 1
  %r2 = insertvalue %result %r1, i32 %rint, 2
  %r3 = insertvalue %result %r2, i64 %rint_wide, 3
  ret %result %r3
}
