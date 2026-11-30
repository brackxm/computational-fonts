; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

target datalayout = "e"

declare ppc_fp128 @llvm.canonicalize.ppcf128(ppc_fp128)
declare ppc_fp128 @llvm.roundeven.ppcf128(ppc_fp128)

define i128 @canonicalize(i128 %bits) {
  %value = bitcast i128 %bits to ppc_fp128
  %canonical = call ppc_fp128 @llvm.canonicalize.ppcf128(ppc_fp128 %value)
  %result = bitcast ppc_fp128 %canonical to i128
  ret i128 %result
}

define i128 @round_even(i128 %bits) {
  %value = bitcast i128 %bits to ppc_fp128
  %rounded = call ppc_fp128 @llvm.roundeven.ppcf128(ppc_fp128 %value)
  %result = bitcast ppc_fp128 %rounded to i128
  ret i128 %result
}
