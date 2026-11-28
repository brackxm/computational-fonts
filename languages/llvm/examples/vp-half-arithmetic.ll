; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <2 x half> @llvm.vp.fadd.v2f16(<2 x half>, <2 x half>, <2 x i1>, i32)
declare <2 x half> @llvm.vp.fsub.v2f16(<2 x half>, <2 x half>, <2 x i1>, i32)
declare <2 x half> @llvm.vp.fmul.v2f16(<2 x half>, <2 x half>, <2 x i1>, i32)
declare <2 x half> @llvm.vp.fdiv.v2f16(<2 x half>, <2 x half>, <2 x i1>, i32)
declare <2 x half> @llvm.vp.frem.v2f16(<2 x half>, <2 x half>, <2 x i1>, i32)

define <2 x half> @vp_half_arithmetic(<2 x half> %left, half %right_lane, <2 x i1> %mask, i32 %evl, i3 %op) {
entry:
  %right = insertelement <2 x half> <half poison, half 2.0>, half %right_lane, i32 0
  switch i3 %op, label %remainder [
    i3 0, label %add
    i3 1, label %subtract
    i3 2, label %multiply
    i3 3, label %divide
  ]

add:
  %sum = call <2 x half> @llvm.vp.fadd.v2f16(<2 x half> %left, <2 x half> %right, <2 x i1> %mask, i32 %evl)
  br label %done

subtract:
  %difference = call <2 x half> @llvm.vp.fsub.v2f16(<2 x half> %left, <2 x half> %right, <2 x i1> %mask, i32 %evl)
  br label %done

multiply:
  %product = call <2 x half> @llvm.vp.fmul.v2f16(<2 x half> %left, <2 x half> %right, <2 x i1> %mask, i32 %evl)
  br label %done

divide:
  %quotient = call <2 x half> @llvm.vp.fdiv.v2f16(<2 x half> %left, <2 x half> %right, <2 x i1> %mask, i32 %evl)
  br label %done

remainder:
  %rest = call <2 x half> @llvm.vp.frem.v2f16(<2 x half> %left, <2 x half> %right, <2 x i1> %mask, i32 %evl)
  br label %done

done:
  %value = phi <2 x half> [ %sum, %add ], [ %difference, %subtract ], [ %product, %multiply ],
                         [ %quotient, %divide ], [ %rest, %remainder ]
  %defined = freeze <2 x half> %value
  ret <2 x half> %defined
}
