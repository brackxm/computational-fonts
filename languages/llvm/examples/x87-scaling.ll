; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare { x86_fp80, i32 } @llvm.frexp.f80.i32(x86_fp80)
declare x86_fp80 @llvm.ldexp.f80.i32(x86_fp80, i32)

define { i80, i32 } @decompose(i80 %raw) {
  %value = bitcast i80 %raw to x86_fp80
  %split = call { x86_fp80, i32 } @llvm.frexp.f80.i32(x86_fp80 %value)
  %fraction = extractvalue { x86_fp80, i32 } %split, 0
  %exponent = extractvalue { x86_fp80, i32 } %split, 1
  %bits = bitcast x86_fp80 %fraction to i80
  %first = insertvalue { i80, i32 } poison, i80 %bits, 0
  %result = insertvalue { i80, i32 } %first, i32 %exponent, 1
  ret { i80, i32 } %result
}

define i80 @scale(i80 %raw, i32 %exponent) {
  %value = bitcast i80 %raw to x86_fp80
  %scaled = call x86_fp80 @llvm.ldexp.f80.i32(x86_fp80 %value, i32 %exponent)
  %bits = bitcast x86_fp80 %scaled to i80
  ret i80 %bits
}
