; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

target datalayout = "e-p:64:64"

define i128 @from_unsigned(i128 %value) {
  %converted = uitofp i128 %value to ppc_fp128
  %bits = bitcast ppc_fp128 %converted to i128
  ret i128 %bits
}

define i128 @to_signed(i128 %raw) {
  %value = bitcast i128 %raw to ppc_fp128
  %converted = fptosi ppc_fp128 %value to i128
  ret i128 %converted
}
