; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Selected integer pointer bits keep only their own allocation authority.
declare i64 @llvm.experimental.vector.extract.last.active.v2i64(<2 x i64>,<2 x i1>,i64)
define i32 @search_pointer_bits(i32 %x,i32 %y,i32 %mask){
 %a=alloca i32,align 4
 %b=alloca i32,align 4
 store i32 %x,ptr %a,align 4
 store i32 %y,ptr %b,align 4
 %ai=ptrtoint ptr %a to i64
 %bi=ptrtoint ptr %b to i64
 %v0=insertelement <2 x i64> poison,i64 %ai,i32 0
 %values=insertelement <2 x i64> %v0,i64 %bi,i32 1
 %low=trunc i32 %mask to i2
 %enabled=bitcast i2 %low to <2 x i1>
 %bits=call i64 @llvm.experimental.vector.extract.last.active.v2i64(<2 x i64> %values,<2 x i1> %enabled,i64 %ai)
 %pointer=inttoptr i64 %bits to ptr
 %r=load i32,ptr %pointer,align 4
 ret i32 %r
}
