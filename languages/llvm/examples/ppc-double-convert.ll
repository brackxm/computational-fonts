; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

target datalayout = "E-p:64:64"

define i128 @extend_x87(i80 %raw) {
  %value = bitcast i80 %raw to x86_fp80
  %extended = fpext x86_fp80 %value to ppc_fp128
  %result = bitcast ppc_fp128 %extended to i128
  ret i128 %result
}

define { i32, i64, i80 } @narrow(i128 %raw) {
  %value = bitcast i128 %raw to ppc_fp128
  %single = fptrunc ppc_fp128 %value to float
  %double = fptrunc ppc_fp128 %value to double
  %extended = fptrunc ppc_fp128 %value to x86_fp80
  %a = bitcast float %single to i32
  %b = bitcast double %double to i64
  %c = bitcast x86_fp80 %extended to i80
  %first = insertvalue { i32, i64, i80 } poison, i32 %a, 0
  %second = insertvalue { i32, i64, i80 } %first, i64 %b, 1
  %result = insertvalue { i32, i64, i80 } %second, i80 %c, 2
  ret { i32, i64, i80 } %result
}
