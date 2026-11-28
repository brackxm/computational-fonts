; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <2 x half> @llvm.vp.minimum.v2f16(<2 x half>, <2 x half>, <2 x i1>, i32)
declare <2 x half> @llvm.vp.maximum.v2f16(<2 x half>, <2 x half>, <2 x i1>, i32)
declare <2 x half> @llvm.vp.minnum.v2f16(<2 x half>, <2 x half>, <2 x i1>, i32)
declare <2 x half> @llvm.vp.maxnum.v2f16(<2 x half>, <2 x half>, <2 x i1>, i32)

%result = type { <2 x half>, <2 x half>, <2 x half>, <2 x half> }

define %result @vp_half_minmax(<2 x half> %a, <2 x half> %b, <2 x i1> %mask, i32 %evl) {
  %minimum = call <2 x half> @llvm.vp.minimum.v2f16(<2 x half> %a, <2 x half> %b, <2 x i1> %mask, i32 %evl)
  %maximum = call <2 x half> @llvm.vp.maximum.v2f16(<2 x half> %a, <2 x half> %b, <2 x i1> %mask, i32 %evl)
  %minnum = call <2 x half> @llvm.vp.minnum.v2f16(<2 x half> %a, <2 x half> %b, <2 x i1> %mask, i32 %evl)
  %maxnum = call <2 x half> @llvm.vp.maxnum.v2f16(<2 x half> %a, <2 x half> %b, <2 x i1> %mask, i32 %evl)
  %min_value = freeze <2 x half> %minimum
  %max_value = freeze <2 x half> %maximum
  %min_number = freeze <2 x half> %minnum
  %max_number = freeze <2 x half> %maxnum
  %r0 = insertvalue %result poison, <2 x half> %min_value, 0
  %r1 = insertvalue %result %r0, <2 x half> %max_value, 1
  %r2 = insertvalue %result %r1, <2 x half> %min_number, 2
  %r3 = insertvalue %result %r2, <2 x half> %max_number, 3
  ret %result %r3
}
