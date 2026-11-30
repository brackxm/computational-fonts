; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

target datalayout = "E-p:64:64"

declare ppc_fp128 @llvm.minimum.ppcf128(ppc_fp128, ppc_fp128)
declare ppc_fp128 @llvm.maximumnum.ppcf128(ppc_fp128, ppc_fp128)
declare ppc_fp128 @llvm.vector.reduce.fminimum.v2ppcf128(<2 x ppc_fp128>)
declare ppc_fp128 @llvm.vp.reduce.fmax.v2ppcf128(ppc_fp128, <2 x ppc_fp128>, <2 x i1>, i32)

define { i128, i128 } @extrema(i128 %raw_a, i128 %raw_b) {
  %a = bitcast i128 %raw_a to ppc_fp128
  %b = bitcast i128 %raw_b to ppc_fp128
  %least = call ppc_fp128 @llvm.minimum.ppcf128(ppc_fp128 %a, ppc_fp128 %b)
  %greatest = call ppc_fp128 @llvm.maximumnum.ppcf128(ppc_fp128 %a, ppc_fp128 %b)
  %lo = bitcast ppc_fp128 %least to i128
  %hi = bitcast ppc_fp128 %greatest to i128
  %first = insertvalue { i128, i128 } poison, i128 %lo, 0
  %result = insertvalue { i128, i128 } %first, i128 %hi, 1
  ret { i128, i128 } %result
}

define { i128, i128 } @reduce(i128 %raw_a, i128 %raw_b, <2 x i1> %mask, i32 %evl) {
  %a = bitcast i128 %raw_a to ppc_fp128
  %b = bitcast i128 %raw_b to ppc_fp128
  %head = insertelement <2 x ppc_fp128> poison, ppc_fp128 %a, i32 0
  %pair = insertelement <2 x ppc_fp128> %head, ppc_fp128 %b, i32 1
  %least = call ppc_fp128 @llvm.vector.reduce.fminimum.v2ppcf128(<2 x ppc_fp128> %pair)
  %greatest = call ppc_fp128 @llvm.vp.reduce.fmax.v2ppcf128(ppc_fp128 0xMFFF00000000000000000000000000000,
      <2 x ppc_fp128> %pair, <2 x i1> %mask, i32 %evl)
  %lo = bitcast ppc_fp128 %least to i128
  %hi = bitcast ppc_fp128 %greatest to i128
  %first = insertvalue { i128, i128 } poison, i128 %lo, 0
  %result = insertvalue { i128, i128 } %first, i128 %hi, 1
  ret { i128, i128 } %result
}
