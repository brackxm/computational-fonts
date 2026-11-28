; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <2 x half> @llvm.vp.sqrt.v2f16(<2 x half>, <2 x i1>, i32)

define <2 x half> @vp_half_square_root(<2 x half> %value, <2 x i1> %mask, i32 %evl, i1 %raw) {
  %root = call <2 x half> @llvm.vp.sqrt.v2f16(<2 x half> %value, <2 x i1> %mask, i32 %evl)
  %defined = freeze <2 x half> %root
  %result = select i1 %raw, <2 x half> %root, <2 x half> %defined
  ret <2 x half> %result
}
