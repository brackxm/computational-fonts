; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <2 x float> @llvm.vp.minimum.v2f32(<2 x float>, <2 x float>, <2 x i1>, i32)
declare <2 x float> @llvm.vp.maximum.v2f32(<2 x float>, <2 x float>, <2 x i1>, i32)
declare <2 x float> @llvm.vp.minnum.v2f32(<2 x float>, <2 x float>, <2 x i1>, i32)
declare <2 x float> @llvm.vp.maxnum.v2f32(<2 x float>, <2 x float>, <2 x i1>, i32)
declare <2 x float> @llvm.vp.sqrt.v2f32(<2 x float>, <2 x i1>, i32)

define <2 x i32> @vp_floating_extrema_sqrt(<2 x i32> %x, <2 x i32> %y, <2 x i1> %mask, i32 %evl, i8 %mode) {
entry:
  %a = bitcast <2 x i32> %x to <2 x float>
  %b = bitcast <2 x i32> %y to <2 x float>
  switch i8 %mode, label %root [
    i8 0, label %minimum
    i8 1, label %maximum
    i8 2, label %minnum
    i8 3, label %maxnum
  ]

minimum:
  %min = call <2 x float> @llvm.vp.minimum.v2f32(<2 x float> %a, <2 x float> %b, <2 x i1> %mask, i32 %evl)
  br label %done

maximum:
  %max = call <2 x float> @llvm.vp.maximum.v2f32(<2 x float> %a, <2 x float> %b, <2 x i1> %mask, i32 %evl)
  br label %done

minnum:
  %min_number = call <2 x float> @llvm.vp.minnum.v2f32(<2 x float> %a, <2 x float> %b, <2 x i1> %mask, i32 %evl)
  br label %done

maxnum:
  %max_number = call <2 x float> @llvm.vp.maxnum.v2f32(<2 x float> %a, <2 x float> %b, <2 x i1> %mask, i32 %evl)
  br label %done

root:
  %sqrt = call <2 x float> @llvm.vp.sqrt.v2f32(<2 x float> %a, <2 x i1> %mask, i32 %evl)
  br label %done

done:
  %value = phi <2 x float> [ %min, %minimum ], [ %max, %maximum ],
                         [ %min_number, %minnum ], [ %max_number, %maxnum ], [ %sqrt, %root ]
  %bits = bitcast <2 x float> %value to <2 x i32>
  %length_lane = insertelement <2 x i32> poison, i32 %evl, i32 0
  %length = shufflevector <2 x i32> %length_lane, <2 x i32> poison, <2 x i32> zeroinitializer
  %within = icmp ult <2 x i32> <i32 0, i32 1>, %length
  %enabled = and <2 x i1> %within, %mask
  %result = select <2 x i1> %enabled, <2 x i32> %bits, <2 x i32> zeroinitializer
  ret <2 x i32> %result
}
