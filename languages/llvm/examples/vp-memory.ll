; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Bounded VP memory with runtime data, masks, lengths, indices and callbacks.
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
define internal <4 x i32> @indices(i32 %bits) {
 %s1=lshr i32 %bits,8
 %s2=lshr i32 %bits,16
 %s3=lshr i32 %bits,24
 %v0=insertelement <4 x i32> poison,i32 %bits,i32 0
 %v1=insertelement <4 x i32> %v0,i32 %s1,i32 1
 %v2=insertelement <4 x i32> %v1,i32 %s2,i32 2
 %v3=insertelement <4 x i32> %v2,i32 %s3,i32 3
 %result=and <4 x i32> %v3,<i32 3,i32 3,i32 3,i32 3>
 ret <4 x i32> %result
}
declare <4 x i8> @llvm.vp.load.v4i8.p0(ptr,<4 x i1>,i32)
declare <4 x i32> @llvm.vp.zext.v4i32.v4i8(<4 x i8>,<4 x i1>,i32)
declare i32 @llvm.vp.reduce.add.v4i32(i32,<4 x i32>,<4 x i1>,i32)
declare void @llvm.vp.scatter.v4i8.v4p0(<4 x i8>,<4 x ptr>,<4 x i1>,i32)

define i32 @vp_tail_sum(i32 %word,i32 %mask_bits,i32 %n) {
 %storage=alloca i32,align 4
 store i32 %word,ptr %storage,align 4
 %m=call <4 x i1> @mask(i32 %mask_bits)
 %count=urem i32 %n,5
 %bytes=call <4 x i8> @llvm.vp.load.v4i8.p0(ptr align 1 %storage,<4 x i1> %m,i32 %count)
 %wide=call <4 x i32> @llvm.vp.zext.v4i32.v4i8(<4 x i8> %bytes,<4 x i1> %m,i32 %count)
 %sum=call i32 @llvm.vp.reduce.add.v4i32(i32 0,<4 x i32> %wide,<4 x i1> %m,i32 %count)
 ret i32 %sum
}

define i32 @vp_scatter_word(i32 %word,i32 %index_bits,i32 %mask_bits,i32 %n) {
 %storage=alloca i32,align 4
 store i32 0,ptr %storage,align 4
 %values=bitcast i32 %word to <4 x i8>
 %m=call <4 x i1> @mask(i32 %mask_bits)
 %where=call <4 x i32> @indices(i32 %index_bits)
 %cells=getelementptr i8,ptr %storage,<4 x i32> %where
 %count=urem i32 %n,5
 call void @llvm.vp.scatter.v4i8.v4p0(<4 x i8> %values,<4 x ptr> align 1 %cells,<4 x i1> %m,i32 %count)
 %result=load i32,ptr %storage,align 4
 ret i32 %result
}

define internal i32 @add3(i32 %x) { %r=add i32 %x,3
ret i32 %r }
define internal i32 @mul5(i32 %x) { %r=mul i32 %x,5
ret i32 %r }
define internal i32 @xor7(i32 %x) { %r=xor i32 %x,7
ret i32 %r }
define internal i32 @sub2(i32 %x) { %r=sub i32 %x,2
ret i32 %r }
@callbacks=internal constant [4 x ptr] [ptr @add3,ptr @mul5,ptr @xor7,ptr @sub2],align 8
declare <4 x ptr> @llvm.vp.load.v4p0.p0(ptr,<4 x i1>,i32)
declare void @llvm.vp.store.v4p0.p0(<4 x ptr>,ptr,<4 x i1>,i32)
declare <4 x ptr> @llvm.vp.gather.v4p0.v4p0(<4 x ptr>,<4 x i1>,i32)

define i32 @vp_gathered_call(i32 %value,i32 %index_bits,i32 %mask_bits,i32 %n,i32 %slot) {
 %copy=alloca [4 x ptr],align 8
 %all=call <4 x ptr> @llvm.vp.load.v4p0.p0(ptr align 8 @callbacks,<4 x i1> <i1 true,i1 true,i1 true,i1 true>,i32 4)
 call void @llvm.vp.store.v4p0.p0(<4 x ptr> %all,ptr align 8 %copy,<4 x i1> <i1 true,i1 true,i1 true,i1 true>,i32 4)
 %m=call <4 x i1> @mask(i32 %mask_bits)
 %where=call <4 x i32> @indices(i32 %index_bits)
 %cells=getelementptr ptr,ptr %copy,<4 x i32> %where
 %count=urem i32 %n,5
 %picked=call <4 x ptr> @llvm.vp.gather.v4p0.v4p0(<4 x ptr> align 8 %cells,<4 x i1> %m,i32 %count)
 %index=and i32 %slot,3
 %below=icmp ult i32 %index,%count
 %shift=lshr i32 %mask_bits,%index
 %bit=trunc i32 %shift to i1
 %enabled=and i1 %below,%bit
 br i1 %enabled,label %call,label %zero
call:
 %callee=extractelement <4 x ptr> %picked,i32 %index
 %result=call i32 %callee(i32 %value)
 ret i32 %result
zero:
 ret i32 0
}
