; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Four byte lanes, selected by runtime mask and bounded explicit vector length.
define internal <4 x i1> @mask(i32 %bits) {
 %s1=lshr i32 %bits,1
 %s2=lshr i32 %bits,2
 %s3=lshr i32 %bits,3
 %b0=trunc i32 %bits to i1
 %b1=trunc i32 %s1 to i1
 %b2=trunc i32 %s2 to i1
 %b3=trunc i32 %s3 to i1
 %m0=insertelement <4 x i1> poison,i1 %b0,i32 0
 %m1=insertelement <4 x i1> %m0,i1 %b1,i32 1
 %m2=insertelement <4 x i1> %m1,i1 %b2,i32 2
 %m3=insertelement <4 x i1> %m2,i1 %b3,i32 3
 ret <4 x i1> %m3
}
declare <4 x i32> @llvm.vp.zext.v4i32.v4i8(<4 x i8>,<4 x i1>,i32)
declare <4 x i32> @llvm.vp.mul.v4i32(<4 x i32>,<4 x i32>,<4 x i1>,i32)
declare <4 x i8> @llvm.vp.udiv.v4i8(<4 x i8>,<4 x i8>,<4 x i1>,i32)
declare i32 @llvm.vp.reduce.add.v4i32(i32,<4 x i32>,<4 x i1>,i32)
declare <4 x i8> @llvm.vp.merge.v4i8(<4 x i1>,<4 x i8>,<4 x i8>,i32)

define i32 @vp_dot(i32 %a,i32 %b,i32 %mask_bits,i32 %n,i32 %start) {
 %count=urem i32 %n,5
 %m=call <4 x i1> @mask(i32 %mask_bits)
 %av=bitcast i32 %a to <4 x i8>
 %bv=bitcast i32 %b to <4 x i8>
 %aw=call <4 x i32> @llvm.vp.zext.v4i32.v4i8(<4 x i8> %av,<4 x i1> %m,i32 %count)
 %bw=call <4 x i32> @llvm.vp.zext.v4i32.v4i8(<4 x i8> %bv,<4 x i1> %m,i32 %count)
 %products=call <4 x i32> @llvm.vp.mul.v4i32(<4 x i32> %aw,<4 x i32> %bw,<4 x i1> %m,i32 %count)
 %sum=call i32 @llvm.vp.reduce.add.v4i32(i32 %start,<4 x i32> %products,<4 x i1> %m,i32 %count)
 ret i32 %sum
}

define i32 @vp_divsum(i32 %a,i32 %b,i32 %mask_bits,i32 %n,i32 %start) {
 %count=urem i32 %n,5
 %m=call <4 x i1> @mask(i32 %mask_bits)
 %av=bitcast i32 %a to <4 x i8>
 %bv=bitcast i32 %b to <4 x i8>
 %quotients=call <4 x i8> @llvm.vp.udiv.v4i8(<4 x i8> %av,<4 x i8> %bv,<4 x i1> %m,i32 %count)
 %wide=call <4 x i32> @llvm.vp.zext.v4i32.v4i8(<4 x i8> %quotients,<4 x i1> %m,i32 %count)
 %sum=call i32 @llvm.vp.reduce.add.v4i32(i32 %start,<4 x i32> %wide,<4 x i1> %m,i32 %count)
 ret i32 %sum
}

define i32 @vp_choose(i32 %a,i32 %b,i32 %mask_bits,i32 %n) {
 %count=urem i32 %n,5
 %m=call <4 x i1> @mask(i32 %mask_bits)
 %av=bitcast i32 %a to <4 x i8>
 %bv=bitcast i32 %b to <4 x i8>
 %merged=call <4 x i8> @llvm.vp.merge.v4i8(<4 x i1> %m,<4 x i8> %av,<4 x i8> %bv,i32 %count)
 %result=bitcast <4 x i8> %merged to i32
 ret i32 %result
}
