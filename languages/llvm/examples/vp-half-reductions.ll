; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare half @llvm.vp.reduce.fadd.v2f16(half, <2 x half>, <2 x i1>, i32)
declare half @llvm.vp.reduce.fmul.v2f16(half, <2 x half>, <2 x i1>, i32)
declare half @llvm.vp.reduce.fmin.v2f16(half, <2 x half>, <2 x i1>, i32)
declare half @llvm.vp.reduce.fmax.v2f16(half, <2 x half>, <2 x i1>, i32)
declare half @llvm.vp.reduce.fminimum.v2f16(half, <2 x half>, <2 x i1>, i32)
declare half @llvm.vp.reduce.fmaximum.v2f16(half, <2 x half>, <2 x i1>, i32)

define <6 x half> @vp_half_reductions(half %start, <2 x half> %values, <2 x i1> %mask, i32 %evl) {
  %sum = call half @llvm.vp.reduce.fadd.v2f16(half %start, <2 x half> %values, <2 x i1> %mask, i32 %evl)
  %product = call half @llvm.vp.reduce.fmul.v2f16(half %start, <2 x half> %values, <2 x i1> %mask, i32 %evl)
  %minnum = call half @llvm.vp.reduce.fmin.v2f16(half %start, <2 x half> %values, <2 x i1> %mask, i32 %evl)
  %maxnum = call half @llvm.vp.reduce.fmax.v2f16(half %start, <2 x half> %values, <2 x i1> %mask, i32 %evl)
  %minimum = call half @llvm.vp.reduce.fminimum.v2f16(half %start, <2 x half> %values, <2 x i1> %mask, i32 %evl)
  %maximum = call half @llvm.vp.reduce.fmaximum.v2f16(half %start, <2 x half> %values, <2 x i1> %mask, i32 %evl)
  %r0 = insertelement <6 x half> poison, half %sum, i32 0
  %r1 = insertelement <6 x half> %r0, half %product, i32 1
  %r2 = insertelement <6 x half> %r1, half %minnum, i32 2
  %r3 = insertelement <6 x half> %r2, half %maxnum, i32 3
  %r4 = insertelement <6 x half> %r3, half %minimum, i32 4
  %r5 = insertelement <6 x half> %r4, half %maximum, i32 5
  ret <6 x half> %r5
}
