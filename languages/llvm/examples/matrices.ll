; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Column-major rectangular matrices and per-output poison.
declare <6 x i8> @llvm.matrix.transpose.v6i8(<6 x i8>,i32 immarg,i32 immarg)
declare <4 x i8> @llvm.matrix.multiply.v4i8.v6i8.v6i8(<6 x i8>,<6 x i8>,i32 immarg,i32 immarg,i32 immarg)
declare <4 x i8> @llvm.matrix.multiply.v4i8.v4i8.v4i8(<4 x i8>,<4 x i8>,i32 immarg,i32 immarg,i32 immarg)
define <6 x i8> @transpose_rectangular(<6 x i8> %a){
 %r=call <6 x i8> @llvm.matrix.transpose.v6i8(<6 x i8> %a,i32 2,i32 3)
 ret <6 x i8> %r
}
define <4 x i8> @multiply_rectangular(<6 x i8> %a,<6 x i8> %b){
 %r=call <4 x i8> @llvm.matrix.multiply.v4i8.v6i8.v6i8(<6 x i8> %a,<6 x i8> %b,i32 2,i32 3,i32 2)
 ret <4 x i8> %r
}
define i8 @matrix_poison_row(i32 %lane){
 %r=call <4 x i8> @llvm.matrix.multiply.v4i8.v4i8.v4i8(<4 x i8> <i8 poison,i8 2,i8 3,i8 4>,<4 x i8> <i8 1,i8 0,i8 0,i8 1>,i32 2,i32 2,i32 2)
 %i=and i32 %lane,3
 %value=extractelement <4 x i8> %r,i32 %i
 ret i8 %value
}
