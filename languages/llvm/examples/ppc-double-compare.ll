; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

target datalayout = "e-p:64:64"

declare i1 @llvm.is.fpclass.ppcf128(ppc_fp128, i32)

define { i1, i1, i1 } @compare(i128 %left, i128 %right) {
  %a = bitcast i128 %left to ppc_fp128
  %b = bitcast i128 %right to ppc_fp128
  %equal = fcmp oeq ppc_fp128 %a, %b
  %less = fcmp olt ppc_fp128 %a, %b
  %unordered = fcmp uno ppc_fp128 %a, %b
  %first = insertvalue { i1, i1, i1 } poison, i1 %equal, 0
  %second = insertvalue { i1, i1, i1 } %first, i1 %less, 1
  %result = insertvalue { i1, i1, i1 } %second, i1 %unordered, 2
  ret { i1, i1, i1 } %result
}

define { i1, i1, i1, i1 } @classes(i128 %bits) {
  %value = bitcast i128 %bits to ppc_fp128
  %signaling = call i1 @llvm.is.fpclass.ppcf128(ppc_fp128 %value, i32 1)
  %subnormal = call i1 @llvm.is.fpclass.ppcf128(ppc_fp128 %value, i32 144)
  %normal = call i1 @llvm.is.fpclass.ppcf128(ppc_fp128 %value, i32 264)
  %negative_zero = call i1 @llvm.is.fpclass.ppcf128(ppc_fp128 %value, i32 32)
  %a = insertvalue { i1, i1, i1, i1 } poison, i1 %signaling, 0
  %b = insertvalue { i1, i1, i1, i1 } %a, i1 %subnormal, 1
  %c = insertvalue { i1, i1, i1, i1 } %b, i1 %normal, 2
  %result = insertvalue { i1, i1, i1, i1 } %c, i1 %negative_zero, 3
  ret { i1, i1, i1, i1 } %result
}
