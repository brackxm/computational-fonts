; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Bounded fixed-vector chunk selection and a VP tail-processing loop.
declare i32 @llvm.experimental.get.vector.length.i32(i32,i32 immarg,i1 immarg)
declare i32 @llvm.experimental.get.vector.length.i128(i128,i32 immarg,i1 immarg)
declare i32 @llvm.umin.i32(i32,i32)
declare <4 x i32> @llvm.vp.load.v4i32.p0(ptr,<4 x i1>,i32)
declare i32 @llvm.vp.reduce.add.v4i32(i32,<4 x i32>,<4 x i1>,i32)

define i32 @vector_length32(i32 %count){
 %length=call i32 @llvm.experimental.get.vector.length.i32(i32 %count,i32 4,i1 false)
 ret i32 %length
}
define i32 @vector_length128(i128 %count){
 %length=call i32 @llvm.experimental.get.vector.length.i128(i128 %count,i32 16,i1 false)
 ret i32 %length
}
define i32 @vector_length_sum(<8 x i32> %data,i32 %count){
entry:
 %buffer=alloca [8 x i32],align 16
 store <8 x i32> %data,ptr %buffer,align 16
 %bounded=call i32 @llvm.umin.i32(i32 %count,i32 8)
 %empty=icmp eq i32 %bounded,0
 br i1 %empty,label %done,label %loop
loop:
 %left=phi i32 [%bounded,%entry],[%nextleft,%loop]
 %index=phi i32 [0,%entry],[%nextindex,%loop]
 %sum=phi i32 [0,%entry],[%nextsum,%loop]
 %length=call i32 @llvm.experimental.get.vector.length.i32(i32 %left,i32 4,i1 false)
 %base=getelementptr i32,ptr %buffer,i32 %index
 %values=call <4 x i32> @llvm.vp.load.v4i32.p0(ptr align 4 %base,<4 x i1> <i1 true,i1 true,i1 true,i1 true>,i32 %length)
 %nextsum=call i32 @llvm.vp.reduce.add.v4i32(i32 %sum,<4 x i32> %values,<4 x i1> <i1 true,i1 true,i1 true,i1 true>,i32 %length)
 %nextleft=sub i32 %left,%length
 %nextindex=add i32 %index,%length
 %finished=icmp eq i32 %nextleft,0
 br i1 %finished,label %done,label %loop
done:
 %result=phi i32 [0,%entry],[%nextsum,%loop]
 ret i32 %result
}
