; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Virtual pointer bytes retain their address bits and allocation authority.
declare <8 x i8> @llvm.matrix.transpose.v8i8(<8 x i8>,i32 immarg,i32 immarg)
define i32 @matrix_pointer_bytes(i32 %x){
 %value=alloca i32,align 4
 %slot=alloca ptr,align 8
 %copy=alloca ptr,align 8
 store i32 %x,ptr %value,align 4
 store ptr %value,ptr %slot,align 8
 %bytes=load <8 x i8>,ptr %slot,align 1
 %transposed=call <8 x i8> @llvm.matrix.transpose.v8i8(<8 x i8> %bytes,i32 2,i32 4)
 %restored=call <8 x i8> @llvm.matrix.transpose.v8i8(<8 x i8> %transposed,i32 4,i32 2)
 store <8 x i8> %restored,ptr %copy,align 1
 %pointer=load ptr,ptr %copy,align 8
 %r=load i32,ptr %pointer,align 4
 ret i32 %r
}
