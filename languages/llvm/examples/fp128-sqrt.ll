; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

target triple = "x86_64-unknown-linux-gnu"

declare fp128 @llvm.sqrt.f128(fp128)
declare <vscale x 1 x fp128> @llvm.vp.sqrt.nxv1f128(<vscale x 1 x fp128>, <vscale x 1 x i1>, i32)

define i128 @scalar_root(i128 %bits) {
  %value = bitcast i128 %bits to fp128
  %root = call fp128 @llvm.sqrt.f128(fp128 %value)
  %raw = bitcast fp128 %root to i128
  ret i128 %raw
}

define i128 @predicated_root(i128 %bits, i1 %enabled, i32 %evl, i1 %lane) vscale_range(2,2) {
  %value = bitcast i128 %bits to fp128
  %with_constant = insertelement <vscale x 1 x fp128> zeroinitializer, fp128 f0x40022000000000000000000000000000, i32 1
  %values = insertelement <vscale x 1 x fp128> %with_constant, fp128 %value, i32 0
  %mask = insertelement <vscale x 1 x i1> splat (i1 true), i1 %enabled, i32 0
  %roots = call <vscale x 1 x fp128> @llvm.vp.sqrt.nxv1f128(<vscale x 1 x fp128> %values, <vscale x 1 x i1> %mask, i32 %evl)
  %result = extractelement <vscale x 1 x fp128> %roots, i1 %lane
  %raw = bitcast fp128 %result to i128
  ret i128 %raw
}
