; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <2 x half> @llvm.vp.fneg.v2f16(<2 x half>, <2 x i1>, i32)
declare <2 x half> @llvm.vp.fabs.v2f16(<2 x half>, <2 x i1>, i32)
declare <2 x half> @llvm.vp.copysign.v2f16(<2 x half>, <2 x half>, <2 x i1>, i32)

define { <2 x half>, <2 x half>, <2 x half> } @vp_half_sign(
    <2 x half> %value, <2 x half> %sign, i2 %enabled, i32 %length) {
  %mask = bitcast i2 %enabled to <2 x i1>
  %negated = call <2 x half> @llvm.vp.fneg.v2f16(<2 x half> %value, <2 x i1> %mask, i32 %length)
  %absolute = call <2 x half> @llvm.vp.fabs.v2f16(<2 x half> %value, <2 x i1> %mask, i32 %length)
  %copied = call <2 x half> @llvm.vp.copysign.v2f16(<2 x half> %value, <2 x half> %sign,
    <2 x i1> %mask, i32 %length)
  %negated_defined = freeze <2 x half> %negated
  %absolute_defined = freeze <2 x half> %absolute
  %copied_defined = freeze <2 x half> %copied
  %r0 = insertvalue { <2 x half>, <2 x half>, <2 x half> } poison, <2 x half> %negated_defined, 0
  %r1 = insertvalue { <2 x half>, <2 x half>, <2 x half> } %r0, <2 x half> %absolute_defined, 1
  %r2 = insertvalue { <2 x half>, <2 x half>, <2 x half> } %r1, <2 x half> %copied_defined, 2
  ret { <2 x half>, <2 x half>, <2 x half> } %r2
}
