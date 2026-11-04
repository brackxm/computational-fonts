; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Runtime signed strides, lane predicates, overlapping stores and code pointers.
declare <4 x i8> @llvm.experimental.vp.strided.load.v4i8.p0.i64(ptr,i64,<4 x i1>,i32)
declare void @llvm.experimental.vp.strided.store.v4i8.p0.i64(<4 x i8>,ptr,i64,<4 x i1>,i32)
declare <4 x ptr> @llvm.experimental.vp.strided.load.v4p0.p0.i64(ptr,i64,<4 x i1>,i32)
declare i32 @llvm.vector.reduce.add.v4i32(<4 x i32>)

define i32 @vp_strided_sum(i64 %word,i32 %reverse,i32 %mask,i32 %n) {
entry:
  %data=alloca i64,align 8
  store i64 %word,ptr %data
  %r=and i32 %reverse,1
  %back=icmp ne i32 %r,0
  %offset=select i1 %back,i64 7,i64 0
  %stride=select i1 %back,i64 -2,i64 2
  %p=getelementptr i8,ptr %data,i64 %offset
  %m=trunc i32 %mask to i4
  %ms=bitcast i4 %m to <4 x i1>
  %evl=urem i32 %n,5
  %v=call <4 x i8> @llvm.experimental.vp.strided.load.v4i8.p0.i64(ptr align 1 %p,i64 %stride,<4 x i1> %ms,i32 %evl)
  %n0=insertelement <4 x i32> poison,i32 %evl,i32 0
  %ns=shufflevector <4 x i32> %n0,<4 x i32> poison,<4 x i32> zeroinitializer
  %within=icmp ult <4 x i32> <i32 0,i32 1,i32 2,i32 3>,%ns
  %enabled=and <4 x i1> %within,%ms
  %safe=select <4 x i1> %enabled,<4 x i8> %v,<4 x i8> zeroinitializer
  %wide=zext <4 x i8> %safe to <4 x i32>
  %sum=call i32 @llvm.vector.reduce.add.v4i32(<4 x i32> %wide)
  ret i32 %sum
}

define i32 @vp_strided_store(i32 %word,i32 %mode,i32 %mask,i32 %n) {
entry:
  %data=alloca i32,align 4
  store i32 0,ptr %data
  %kind=urem i32 %mode,3
  %back=icmp eq i32 %kind,1
  %broadcast=icmp eq i32 %kind,2
  %forward.offset=select i1 %broadcast,i64 1,i64 0
  %offset=select i1 %back,i64 3,i64 %forward.offset
  %forward.stride=select i1 %broadcast,i64 0,i64 1
  %stride=select i1 %back,i64 -1,i64 %forward.stride
  %p=getelementptr i8,ptr %data,i64 %offset
  %values=bitcast i32 %word to <4 x i8>
  %m=trunc i32 %mask to i4
  %ms=bitcast i4 %m to <4 x i1>
  %evl=urem i32 %n,5
  call void @llvm.experimental.vp.strided.store.v4i8.p0.i64(<4 x i8> %values,ptr align 1 %p,i64 %stride,<4 x i1> %ms,i32 %evl)
  %out=load i32,ptr %data
  ret i32 %out
}

define internal i32 @add3(i32 %x){%r=add i32 %x,3
  ret i32 %r}
define internal i32 @mul5(i32 %x){%r=mul i32 %x,5
  ret i32 %r}
define internal i32 @xor7(i32 %x){%r=xor i32 %x,7
  ret i32 %r}
define internal i32 @sub2(i32 %x){%r=sub i32 %x,2
  ret i32 %r}
@callbacks=constant [4 x ptr] [ptr @add3,ptr @mul5,ptr @xor7,ptr @sub2],align 8

define i32 @vp_strided_call(i32 %value,i32 %reverse,i32 %slot) {
entry:
  %r=and i32 %reverse,1
  %back=icmp ne i32 %r,0
  %offset=select i1 %back,i64 3,i64 0
  %stride=select i1 %back,i64 -8,i64 8
  %p=getelementptr [4 x ptr],ptr @callbacks,i64 0,i64 %offset
  %table=call <4 x ptr> @llvm.experimental.vp.strided.load.v4p0.p0.i64(ptr align 8 %p,i64 %stride,<4 x i1> <i1 true,i1 true,i1 true,i1 true>,i32 4)
  %index=and i32 %slot,3
  %fn=extractelement <4 x ptr> %table,i32 %index
  %out=call i32 %fn(i32 %value)
  ret i32 %out
}
