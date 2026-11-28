; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <2 x i1> @llvm.vp.fcmp.v2f16(<2 x half>, <2 x half>, metadata, <2 x i1>, i32)
declare <2 x i1> @llvm.vp.is.fpclass.v2f16(<2 x half>, i32, <2 x i1>, i32)
declare <2 x half> @llvm.vp.select.v2f16(<2 x i1>, <2 x half>, <2 x half>, i32)
declare <2 x half> @llvm.vp.merge.v2f16(<2 x i1>, <2 x half>, <2 x half>, i32)

define { <2 x i1>, <2 x i1>, <2 x half>, <2 x half> } @vp_half_predicates_selection(
    <2 x half> %left, <2 x half> %right, i2 %enabled, i32 %length) {
  %mask = bitcast i2 %enabled to <2 x i1>
  %cmp = call <2 x i1> @llvm.vp.fcmp.v2f16(<2 x half> %left, <2 x half> %right,
    metadata !"olt", <2 x i1> %mask, i32 %length)
  %nan = call <2 x i1> @llvm.vp.is.fpclass.v2f16(<2 x half> %left, i32 3,
    <2 x i1> %mask, i32 %length)
  %selected = call <2 x half> @llvm.vp.select.v2f16(<2 x i1> %mask, <2 x half> %left,
    <2 x half> %right, i32 %length)
  %merged = call <2 x half> @llvm.vp.merge.v2f16(<2 x i1> %mask, <2 x half> %left,
    <2 x half> %right, i32 %length)
  %cmp_defined = freeze <2 x i1> %cmp
  %nan_defined = freeze <2 x i1> %nan
  %r0 = insertvalue { <2 x i1>, <2 x i1>, <2 x half>, <2 x half> } poison, <2 x i1> %cmp_defined, 0
  %r1 = insertvalue { <2 x i1>, <2 x i1>, <2 x half>, <2 x half> } %r0, <2 x i1> %nan_defined, 1
  %r2 = insertvalue { <2 x i1>, <2 x i1>, <2 x half>, <2 x half> } %r1, <2 x half> %selected, 2
  %r3 = insertvalue { <2 x i1>, <2 x i1>, <2 x half>, <2 x half> } %r2, <2 x half> %merged, 3
  ret { <2 x i1>, <2 x i1>, <2 x half>, <2 x half> } %r3
}
