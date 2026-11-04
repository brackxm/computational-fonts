; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Fixed-vector search and masked callback selection.
declare i32 @llvm.experimental.cttz.elts.i32.v4i8(<4 x i8>,i1 immarg)
declare <4 x i1> @llvm.experimental.vector.match.v4i32.v2i32(<4 x i32>,<2 x i32>,<4 x i1>)
declare i32 @llvm.experimental.vector.extract.last.active.v4i32(<4 x i32>,<4 x i1>,i32)
declare ptr @llvm.experimental.vector.extract.last.active.v4p0(<4 x ptr>,<4 x i1>,ptr)

define i32 @search_first(<4 x i8> %values){
 %r=call i32 @llvm.experimental.cttz.elts.i32.v4i8(<4 x i8> %values,i1 false)
 ret i32 %r
}
define i32 @search_match(<4 x i32> %values,<2 x i32> %needles,i32 %mask){
 %low=trunc i32 %mask to i4
 %enabled=bitcast i4 %low to <4 x i1>
 %r=call <4 x i1> @llvm.experimental.vector.match.v4i32.v2i32(<4 x i32> %values,<2 x i32> %needles,<4 x i1> %enabled)
 %bits=bitcast <4 x i1> %r to i4
 %result=zext i4 %bits to i32
 ret i32 %result
}
define i32 @search_last(<4 x i32> %values,i32 %mask,i32 %fallback){
 %low=trunc i32 %mask to i4
 %enabled=bitcast i4 %low to <4 x i1>
 %r=call i32 @llvm.experimental.vector.extract.last.active.v4i32(<4 x i32> %values,<4 x i1> %enabled,i32 %fallback)
 ret i32 %r
}
define internal i32 @add(i32 %x){%r=add i32 %x,3
 ret i32 %r}
define internal i32 @subtract(i32 %x){%r=sub i32 %x,5
 ret i32 %r}
define internal i32 @multiply(i32 %x){%r=mul i32 %x,7
 ret i32 %r}
define internal i32 @identity(i32 %x){ret i32 %x}
define i32 @search_callback(i32 %x,i32 %mask){
 %low=trunc i32 %mask to i4
 %enabled=bitcast i4 %low to <4 x i1>
 %callback=call ptr @llvm.experimental.vector.extract.last.active.v4p0(<4 x ptr> <ptr @add,ptr @subtract,ptr @multiply,ptr @identity>,<4 x i1> %enabled,ptr @identity)
 %r=call i32 %callback(i32 %x)
 ret i32 %r
}
