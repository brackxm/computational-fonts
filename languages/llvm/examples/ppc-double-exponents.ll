; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

target datalayout = "e"

declare {ppc_fp128,i32} @llvm.frexp.ppcf128.i32(ppc_fp128)
declare ppc_fp128 @llvm.ldexp.ppcf128.i32(ppc_fp128,i32)

define {i128,i32} @decompose(i128 %bits) {
  %value = bitcast i128 %bits to ppc_fp128
  %parts = call {ppc_fp128,i32} @llvm.frexp.ppcf128.i32(ppc_fp128 %value)
  %fraction = extractvalue {ppc_fp128,i32} %parts, 0
  %exponent = extractvalue {ppc_fp128,i32} %parts, 1
  %raw = bitcast ppc_fp128 %fraction to i128
  %first = insertvalue {i128,i32} poison, i128 %raw, 0
  %result = insertvalue {i128,i32} %first, i32 %exponent, 1
  ret {i128,i32} %result
}

define i128 @scale(i128 %bits, i32 %exponent) {
  %value = bitcast i128 %bits to ppc_fp128
  %scaled = call ppc_fp128 @llvm.ldexp.ppcf128.i32(ppc_fp128 %value, i32 %exponent)
  %result = bitcast ppc_fp128 %scaled to i128
  ret i128 %result
}
