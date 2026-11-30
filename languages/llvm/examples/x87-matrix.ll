; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

target datalayout = "e-p:64:64-f80:128-v160:128"

declare <1 x x86_fp80> @llvm.matrix.multiply.v1f80.v2f80.v2f80(
    <2 x x86_fp80>, <2 x x86_fp80>, i32, i32, i32)
declare <4 x x86_fp80> @llvm.matrix.transpose.v4f80(<4 x x86_fp80>, i32, i32)
declare void @llvm.matrix.column.major.store.v4f80.i32(
    <4 x x86_fp80>, ptr, i32, i1, i32, i32)
declare <4 x x86_fp80> @llvm.matrix.column.major.load.v4f80.i32(
    ptr, i32, i1, i32, i32)

define i80 @dot(i80 %raw_a, i80 %raw_b) {
  %a = bitcast i80 %raw_a to x86_fp80
  %b = bitcast i80 %raw_b to x86_fp80
  %first = insertelement <2 x x86_fp80> poison, x86_fp80 %a, i32 0
  %row = insertelement <2 x x86_fp80> %first, x86_fp80 %b, i32 1
  %product = call <1 x x86_fp80> @llvm.matrix.multiply.v1f80.v2f80.v2f80(
      <2 x x86_fp80> %row, <2 x x86_fp80> <x86_fp80 1.0, x86_fp80 -1.0>, i32 1, i32 2, i32 1)
  %lane = extractelement <1 x x86_fp80> %product, i32 0
  %bits = bitcast x86_fp80 %lane to i80
  ret i80 %bits
}

define { i80, i80, i8 } @columns(i80 %raw_a, i80 %raw_b) {
  %a = bitcast i80 %raw_a to x86_fp80
  %b = bitcast i80 %raw_b to x86_fp80
  %first = insertelement <4 x x86_fp80> zeroinitializer, x86_fp80 %a, i32 1
  %values = insertelement <4 x x86_fp80> %first, x86_fp80 %b, i32 3
  %memory = alloca [64 x i8], align 16
  %padding = getelementptr i8, ptr %memory, i32 20
  store i8 93, ptr %padding, align 1
  call void @llvm.matrix.column.major.store.v4f80.i32(
      <4 x x86_fp80> %values, ptr align 16 %memory, i32 2, i1 false, i32 2, i32 2)
  %packed_row = getelementptr i8, ptr %memory, i32 42
  %raw = load i80, ptr %packed_row, align 1
  %loaded = call <4 x x86_fp80> @llvm.matrix.column.major.load.v4f80.i32(
      ptr align 16 %memory, i32 2, i1 false, i32 2, i32 2)
  %transposed = call <4 x x86_fp80> @llvm.matrix.transpose.v4f80(<4 x x86_fp80> %loaded, i32 2, i32 2)
  %lane = extractelement <4 x x86_fp80> %transposed, i32 2
  %bits = bitcast x86_fp80 %lane to i80
  %marker = load i8, ptr %padding, align 1
  %first_result = insertvalue { i80, i80, i8 } poison, i80 %bits, 0
  %second_result = insertvalue { i80, i80, i8 } %first_result, i80 %raw, 1
  %result = insertvalue { i80, i80, i8 } %second_result, i8 %marker, 2
  ret { i80, i80, i8 } %result
}
