; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

target triple = "x86_64-unknown-linux-gnu"

declare x86_fp80 @llvm.sqrt.f80(x86_fp80)
declare x86_fp80 @llvm.fma.f80(x86_fp80, x86_fp80, x86_fp80)
declare x86_fp80 @llvm.fmuladd.f80(x86_fp80, x86_fp80, x86_fp80)

define {i80,i80} @add_sub(i80 %left, i80 %right) {
  %a = bitcast i80 %left to x86_fp80
  %b = bitcast i80 %right to x86_fp80
  %sum = fadd x86_fp80 %a, %b
  %difference = fsub x86_fp80 %a, %b
  %sum_bits = bitcast x86_fp80 %sum to i80
  %difference_bits = bitcast x86_fp80 %difference to i80
  %first = insertvalue {i80,i80} poison, i80 %sum_bits, 0
  %result = insertvalue {i80,i80} %first, i80 %difference_bits, 1
  ret {i80,i80} %result
}

define i80 @multiply(i80 %left, i80 %right) {
  %a = bitcast i80 %left to x86_fp80
  %b = bitcast i80 %right to x86_fp80
  %product = fmul x86_fp80 %a, %b
  %bits = bitcast x86_fp80 %product to i80
  ret i80 %bits
}

define i80 @divide(i80 %left, i80 %right) {
  %a = bitcast i80 %left to x86_fp80
  %b = bitcast i80 %right to x86_fp80
  %quotient = fdiv x86_fp80 %a, %b
  %bits = bitcast x86_fp80 %quotient to i80
  ret i80 %bits
}

define i80 @square_root(i80 %raw) {
  %value = bitcast i80 %raw to x86_fp80
  %root = call x86_fp80 @llvm.sqrt.f80(x86_fp80 %value)
  %bits = bitcast x86_fp80 %root to i80
  ret i80 %bits
}

define {i80,i80} @fused(i80 %left, i80 %right, i80 %addend) {
  %a = bitcast i80 %left to x86_fp80
  %b = bitcast i80 %right to x86_fp80
  %z = bitcast i80 %addend to x86_fp80
  %fma = call x86_fp80 @llvm.fma.f80(x86_fp80 %a, x86_fp80 %b, x86_fp80 %z)
  %contract = call x86_fp80 @llvm.fmuladd.f80(x86_fp80 %a, x86_fp80 %b, x86_fp80 %z)
  %fma_bits = bitcast x86_fp80 %fma to i80
  %contract_bits = bitcast x86_fp80 %contract to i80
  %first = insertvalue {i80,i80} poison, i80 %fma_bits, 0
  %result = insertvalue {i80,i80} %first, i80 %contract_bits, 1
  ret {i80,i80} %result
}
