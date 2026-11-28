; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare i8 @llvm.fptosi.sat.i8.f16(half)
declare i8 @llvm.fptoui.sat.i8.f16(half)
declare i32 @llvm.fptosi.sat.i32.f16(half)
declare i32 @llvm.fptoui.sat.i32.f16(half)

define { i8, i8, i32, i32 } @half_saturating_casts(half %value) {
  %signed_byte = call i8 @llvm.fptosi.sat.i8.f16(half %value)
  %unsigned_byte = call i8 @llvm.fptoui.sat.i8.f16(half %value)
  %signed_word = call i32 @llvm.fptosi.sat.i32.f16(half %value)
  %unsigned_word = call i32 @llvm.fptoui.sat.i32.f16(half %value)
  %r0 = insertvalue { i8, i8, i32, i32 } poison, i8 %signed_byte, 0
  %r1 = insertvalue { i8, i8, i32, i32 } %r0, i8 %unsigned_byte, 1
  %r2 = insertvalue { i8, i8, i32, i32 } %r1, i32 %signed_word, 2
  %r3 = insertvalue { i8, i8, i32, i32 } %r2, i32 %unsigned_word, 3
  ret { i8, i8, i32, i32 } %r3
}
