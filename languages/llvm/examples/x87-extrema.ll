; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare x86_fp80 @llvm.minimum.f80(x86_fp80, x86_fp80)
declare x86_fp80 @llvm.maximumnum.f80(x86_fp80, x86_fp80)
declare x86_fp80 @llvm.vector.reduce.fminimum.v2f80(<2 x x86_fp80>)
declare x86_fp80 @llvm.vp.reduce.fmax.v2f80(x86_fp80, <2 x x86_fp80>, <2 x i1>, i32)

define { i80, i80 } @extrema(i80 %raw_a, i80 %raw_b) {
  %a = bitcast i80 %raw_a to x86_fp80
  %b = bitcast i80 %raw_b to x86_fp80
  %least = call x86_fp80 @llvm.minimum.f80(x86_fp80 %a, x86_fp80 %b)
  %greatest = call x86_fp80 @llvm.maximumnum.f80(x86_fp80 %a, x86_fp80 %b)
  %least_bits = bitcast x86_fp80 %least to i80
  %greatest_bits = bitcast x86_fp80 %greatest to i80
  %first = insertvalue { i80, i80 } poison, i80 %least_bits, 0
  %result = insertvalue { i80, i80 } %first, i80 %greatest_bits, 1
  ret { i80, i80 } %result
}

define { i80, i80 } @reduce(i80 %raw_a, i80 %raw_b, i1 %on_a, i1 %on_b, i32 %evl) {
  %a = bitcast i80 %raw_a to x86_fp80
  %b = bitcast i80 %raw_b to x86_fp80
  %first_value = insertelement <2 x x86_fp80> poison, x86_fp80 %a, i32 0
  %values = insertelement <2 x x86_fp80> %first_value, x86_fp80 %b, i32 1
  %first_mask = insertelement <2 x i1> poison, i1 %on_a, i32 0
  %mask = insertelement <2 x i1> %first_mask, i1 %on_b, i32 1
  %least = call x86_fp80 @llvm.vector.reduce.fminimum.v2f80(<2 x x86_fp80> %values)
  %greatest = call x86_fp80 @llvm.vp.reduce.fmax.v2f80(x86_fp80 0xKFFFF8000000000000000,
      <2 x x86_fp80> %values, <2 x i1> %mask, i32 %evl)
  %least_bits = bitcast x86_fp80 %least to i80
  %greatest_bits = bitcast x86_fp80 %greatest to i80
  %first = insertvalue { i80, i80 } poison, i80 %least_bits, 0
  %result = insertvalue { i80, i80 } %first, i80 %greatest_bits, 1
  ret { i80, i80 } %result
}
