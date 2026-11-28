; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <2 x half> @llvm.vp.fma.v2f16(<2 x half>, <2 x half>, <2 x half>, <2 x i1>, i32)
declare <2 x half> @llvm.vp.fmuladd.v2f16(<2 x half>, <2 x half>, <2 x half>, <2 x i1>, i32)

define { <2 x half>, <2 x half> } @vp_half_fused(<2 x half> %left, <2 x half> %right, <2 x half> %addend,
                                                <2 x i1> %mask, i32 %evl) {
  %fma = call <2 x half> @llvm.vp.fma.v2f16(<2 x half> %left, <2 x half> %right, <2 x half> %addend,
                                         <2 x i1> %mask, i32 %evl)
  %fmuladd = call <2 x half> @llvm.vp.fmuladd.v2f16(<2 x half> %left, <2 x half> %right, <2 x half> %addend,
                                                 <2 x i1> %mask, i32 %evl)
  %fused = freeze <2 x half> %fma
  %contracted = freeze <2 x half> %fmuladd
  %first = insertvalue { <2 x half>, <2 x half> } poison, <2 x half> %fused, 0
  %result = insertvalue { <2 x half>, <2 x half> } %first, <2 x half> %contracted, 1
  ret { <2 x half>, <2 x half> } %result
}
