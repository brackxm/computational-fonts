; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

define { half, half, i32, i32 } @half_integer_casts(i32 %integer, half %real) {
  %signed_half = sitofp i32 %integer to half
  %unsigned_half = uitofp i32 %integer to half
  %signed_integer = fptosi half %real to i32
  %unsigned_integer = fptoui half %real to i32
  %r0 = insertvalue { half, half, i32, i32 } poison, half %signed_half, 0
  %r1 = insertvalue { half, half, i32, i32 } %r0, half %unsigned_half, 1
  %r2 = insertvalue { half, half, i32, i32 } %r1, i32 %signed_integer, 2
  %r3 = insertvalue { half, half, i32, i32 } %r2, i32 %unsigned_integer, 3
  ret { half, half, i32, i32 } %r3
}
