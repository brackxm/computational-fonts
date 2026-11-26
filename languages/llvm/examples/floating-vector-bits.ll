; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <2 x float> @llvm.fabs.v2f32(<2 x float>)
declare <2 x float> @llvm.copysign.v2f32(<2 x float>, <2 x float>)
declare <2 x i1> @llvm.is.fpclass.v2f32(<2 x float>, i32 immarg)

define { <2 x i32>, <2 x i32>, <2 x i1> } @floating_vector_bits(<2 x i32> %bits, <2 x i32> %signs) {
    %values = bitcast <2 x i32> %bits to <2 x float>
    %donors = bitcast <2 x i32> %signs to <2 x float>
    %absolute = call <2 x float> @llvm.fabs.v2f32(<2 x float> %values)
    %signed = call <2 x float> @llvm.copysign.v2f32(<2 x float> %absolute, <2 x float> %donors)
    %classes = call <2 x i1> @llvm.is.fpclass.v2f32(<2 x float> %values, i32 19)
    %absolute_bits = bitcast <2 x float> %absolute to <2 x i32>
    %signed_bits = bitcast <2 x float> %signed to <2 x i32>
    %r0 = insertvalue { <2 x i32>, <2 x i32>, <2 x i1> } poison, <2 x i32> %absolute_bits, 0
    %r1 = insertvalue { <2 x i32>, <2 x i32>, <2 x i1> } %r0, <2 x i32> %signed_bits, 1
    %r2 = insertvalue { <2 x i32>, <2 x i32>, <2 x i1> } %r1, <2 x i1> %classes, 2
    ret { <2 x i32>, <2 x i32>, <2 x i1> } %r2
}
