; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Virtual pointer mode is required; addresses are not host addresses.
declare ptr @llvm.ptrmask.p0.i64(ptr,i64)

define i8 @virtual_offset(i8 %value,i64 %offset){
 %a=alloca [8 x i8],align 8
 %b=alloca i8
 store [8 x i8] zeroinitializer,ptr %a,align 8
 store i8 19,ptr %b
 %p=getelementptr i8,ptr %a,i64 3
 store i8 %value,ptr %p
 %number=ptrtoint ptr %a to i64
 %changed=add i64 %number,%offset
 %q=inttoptr i64 %changed to ptr
 %r=load i8,ptr %q
 ret i8 %r
}

define i32 @pointer_mask(i32 %value){
 %a=alloca i32,align 4
 store i32 %value,ptr %a
 %number=ptrtoint ptr %a to i64
 %bits=or i64 %number,3
 %tagged=inttoptr i64 %bits to ptr
 %q=call ptr @llvm.ptrmask.p0.i64(ptr %tagged,i64 -4)
 %r=load i32,ptr %q
 ret i32 %r
}

define <2 x i32> @vector_roundtrip(i32 %x,i32 %y){
 %a=alloca i32
 %b=alloca i32
 store i32 %x,ptr %a
 store i32 %y,ptr %b
 %v0=insertelement <2 x ptr> poison,ptr %a,i32 0
 %v1=insertelement <2 x ptr> %v0,ptr %b,i32 1
 %bits=ptrtoint <2 x ptr> %v1 to <2 x i128>
 %back=inttoptr <2 x i128> %bits to <2 x ptr>
 %p=extractelement <2 x ptr> %back,i32 0
 %q=extractelement <2 x ptr> %back,i32 1
 %vx=load i32,ptr %p
 %vy=load i32,ptr %q
 %r0=insertelement <2 x i32> poison,i32 %vx,i32 0
 %r1=insertelement <2 x i32> %r0,i32 %vy,i32 1
 ret <2 x i32> %r1
}
