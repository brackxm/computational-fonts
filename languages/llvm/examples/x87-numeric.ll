; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

target triple = "x86_64-unknown-linux-gnu"

declare x86_fp80 @llvm.canonicalize.f80(x86_fp80)
declare i1 @llvm.is.fpclass.f80(x86_fp80, i32 immarg)

define {i1,i1,i1} @compare(i80 %left, i80 %right) {
  %a = bitcast i80 %left to x86_fp80
  %b = bitcast i80 %right to x86_fp80
  %ordered = fcmp ord x86_fp80 %a, %b
  %equal = fcmp oeq x86_fp80 %a, %b
  %less = fcmp olt x86_fp80 %a, %b
  %first = insertvalue {i1,i1,i1} poison, i1 %ordered, 0
  %second = insertvalue {i1,i1,i1} %first, i1 %equal, 1
  %result = insertvalue {i1,i1,i1} %second, i1 %less, 2
  ret {i1,i1,i1} %result
}

define {i80,i1,i1,i1} @canonicalize(i80 %bits) {
  %value = bitcast i80 %bits to x86_fp80
  %canonical = call x86_fp80 @llvm.canonicalize.f80(x86_fp80 %value)
  %canonical_bits = bitcast x86_fp80 %canonical to i80
  %signaling = call i1 @llvm.is.fpclass.f80(x86_fp80 %value, i32 1)
  %quiet = call i1 @llvm.is.fpclass.f80(x86_fp80 %value, i32 2)
  %normal = call i1 @llvm.is.fpclass.f80(x86_fp80 %value, i32 264)
  %first = insertvalue {i80,i1,i1,i1} poison, i80 %canonical_bits, 0
  %second = insertvalue {i80,i1,i1,i1} %first, i1 %signaling, 1
  %third = insertvalue {i80,i1,i1,i1} %second, i1 %quiet, 2
  %result = insertvalue {i80,i1,i1,i1} %third, i1 %normal, 3
  ret {i80,i1,i1,i1} %result
}
