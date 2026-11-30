; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

target triple = "x86_64-unknown-linux-gnu"

declare i32 @llvm.fptosi.sat.i32.f80(x86_fp80)
declare i32 @llvm.fptoui.sat.i32.f80(x86_fp80)

define {i128,i64,i80} @precision(i80 %extended, i128 %quad) {
  %x = bitcast i80 %extended to x86_fp80
  %q = bitcast i128 %quad to fp128
  %wide = fpext x86_fp80 %x to fp128
  %narrow = fptrunc x86_fp80 %x to double
  %rounded = fptrunc fp128 %q to x86_fp80
  %wide_bits = bitcast fp128 %wide to i128
  %narrow_bits = bitcast double %narrow to i64
  %rounded_bits = bitcast x86_fp80 %rounded to i80
  %first = insertvalue {i128,i64,i80} poison, i128 %wide_bits, 0
  %second = insertvalue {i128,i64,i80} %first, i64 %narrow_bits, 1
  %result = insertvalue {i128,i64,i80} %second, i80 %rounded_bits, 2
  ret {i128,i64,i80} %result
}

define {i80,i80,i80} @from_int_and_double(i128 %raw, i64 %double_bits) {
  %s = sitofp i128 %raw to x86_fp80
  %u = uitofp i128 %raw to x86_fp80
  %d = bitcast i64 %double_bits to double
  %x = fpext double %d to x86_fp80
  %signed_bits = bitcast x86_fp80 %s to i80
  %unsigned_bits = bitcast x86_fp80 %u to i80
  %extended_bits = bitcast x86_fp80 %x to i80
  %first = insertvalue {i80,i80,i80} poison, i80 %signed_bits, 0
  %second = insertvalue {i80,i80,i80} %first, i80 %unsigned_bits, 1
  %result = insertvalue {i80,i80,i80} %second, i80 %extended_bits, 2
  ret {i80,i80,i80} %result
}

define {i32,i32} @saturate(i80 %raw) {
  %x = bitcast i80 %raw to x86_fp80
  %s = call i32 @llvm.fptosi.sat.i32.f80(x86_fp80 %x)
  %u = call i32 @llvm.fptoui.sat.i32.f80(x86_fp80 %x)
  %first = insertvalue {i32,i32} poison, i32 %s, 0
  %result = insertvalue {i32,i32} %first, i32 %u, 1
  ret {i32,i32} %result
}
