; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Only each accumulator lane and its contributing addends carry authority.
declare <2 x i64> @llvm.experimental.vector.partial.reduce.add.v2i64.v4i64(<2 x i64>,<4 x i64>)
define i32 @partial_pointer(i32 %x,i32 %y,i32 %which){
 %a=alloca i32,align 4
 %b=alloca i32,align 4
 store i32 %x,ptr %a
 store i32 %y,ptr %b
 %ai=ptrtoint ptr %a to i64
 %bi=ptrtoint ptr %b to i64
 %s0=insertelement <2 x i64> poison,i64 %ai,i32 0
 %start=insertelement <2 x i64> %s0,i64 %bi,i32 1
 %r=call <2 x i64> @llvm.experimental.vector.partial.reduce.add.v2i64.v4i64(<2 x i64> %start,<4 x i64> zeroinitializer)
 %bits=extractelement <2 x i64> %r,i32 %which
 %pointer=inttoptr i64 %bits to ptr
 %value=load i32,ptr %pointer
 ret i32 %value
}
