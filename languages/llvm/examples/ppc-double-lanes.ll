; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

target datalayout = "E-p:64:64-f128:128-v256:128"

declare <2 x ppc_fp128> @llvm.vector.reverse.v2ppcf128(<2 x ppc_fp128>)
declare <2 x ppc_fp128> @llvm.experimental.vector.compress.v2ppcf128(
    <2 x ppc_fp128>, <2 x i1>, <2 x ppc_fp128>)
declare ppc_fp128 @llvm.experimental.vector.extract.last.active.v2ppcf128(
    <2 x ppc_fp128>, <2 x i1>, ppc_fp128)
declare void @llvm.matrix.column.major.store.v4ppcf128.i32(
    <4 x ppc_fp128>, ptr, i32, i1, i32, i32)
declare <4 x ppc_fp128> @llvm.matrix.column.major.load.v4ppcf128.i32(ptr, i32, i1, i32, i32)
declare <4 x ppc_fp128> @llvm.matrix.transpose.v4ppcf128(<4 x ppc_fp128>, i32, i32)

define { <2 x i128>, i128 } @wire(<2 x i128> %raw, <2 x i1> %mask) {
  %values = bitcast <2 x i128> %raw to <2 x ppc_fp128>
  %reverse = call <2 x ppc_fp128> @llvm.vector.reverse.v2ppcf128(<2 x ppc_fp128> %values)
  %packed = call <2 x ppc_fp128> @llvm.experimental.vector.compress.v2ppcf128(
      <2 x ppc_fp128> %reverse, <2 x i1> %mask, <2 x ppc_fp128> zeroinitializer)
  %last = call ppc_fp128 @llvm.experimental.vector.extract.last.active.v2ppcf128(
      <2 x ppc_fp128> %reverse, <2 x i1> %mask, ppc_fp128 0xM80000000000000000000000000000000)
  %pair = bitcast <2 x ppc_fp128> %packed to <2 x i128>
  %bits = bitcast ppc_fp128 %last to i128
  %first = insertvalue { <2 x i128>, i128 } poison, <2 x i128> %pair, 0
  %result = insertvalue { <2 x i128>, i128 } %first, i128 %bits, 1
  ret { <2 x i128>, i128 } %result
}

define { i128, i64 } @columns(i128 %raw_a, i128 %raw_b) {
  %a = bitcast i128 %raw_a to ppc_fp128
  %b = bitcast i128 %raw_b to ppc_fp128
  %first = insertelement <4 x ppc_fp128> zeroinitializer, ppc_fp128 %a, i32 0
  %values = insertelement <4 x ppc_fp128> %first, ppc_fp128 %b, i32 1
  %memory = alloca [64 x i8], align 16
  call void @llvm.matrix.column.major.store.v4ppcf128.i32(
      <4 x ppc_fp128> %values, ptr align 16 %memory, i32 2, i1 false, i32 2, i32 2)
  %leading = load i64, ptr %memory, align 16
  %loaded = call <4 x ppc_fp128> @llvm.matrix.column.major.load.v4ppcf128.i32(
      ptr align 16 %memory, i32 2, i1 false, i32 2, i32 2)
  %transpose = call <4 x ppc_fp128> @llvm.matrix.transpose.v4ppcf128(
      <4 x ppc_fp128> %loaded, i32 2, i32 2)
  %lane = extractelement <4 x ppc_fp128> %transpose, i32 2
  %bits = bitcast ppc_fp128 %lane to i128
  %a_result = insertvalue { i128, i64 } poison, i128 %bits, 0
  %result = insertvalue { i128, i64 } %a_result, i64 %leading, 1
  ret { i128, i64 } %result
}
