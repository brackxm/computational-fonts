; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Predicated pointer identity and callbacks in default opaque mode.
@bytes=internal constant [8 x i8] zeroinitializer,align 8
@choices=constant [2 x ptr] [ptr @add_three,ptr @sub_five],align 8
declare <2 x i1> @llvm.vp.icmp.v2p0(<2 x ptr>,<2 x ptr>,metadata,<2 x i1>,i32)
define internal <2 x i1> @enabled(<2 x i1> %mask,i32 %evl){
 %a=icmp ugt i32 %evl,0
 %b=icmp ugt i32 %evl,1
 %v0=insertelement <2 x i1> poison,i1 %a,i32 0
 %v=insertelement <2 x i1> %v0,i1 %b,i32 1
 %on=and <2 x i1> %mask,%v
 ret <2 x i1> %on
}
define internal <2 x i1> @mask(i32 %bits){
 %a=trunc i32 %bits to i1
 %shift=lshr i32 %bits,1
 %b=trunc i32 %shift to i1
 %m0=insertelement <2 x i1> poison,i1 %a,i32 0
 %m=insertelement <2 x i1> %m0,i1 %b,i32 1
 ret <2 x i1> %m
}
define i32 @add_three(i32 %x){%r=add i32 %x,3
 ret i32 %r}
define i32 @sub_five(i32 %x){%r=sub i32 %x,5
 ret i32 %r}
define i32 @pointer_equality(i32 %left,i32 %right,i32 %bits,i32 %evl){
 %a=getelementptr [8 x i8],ptr @bytes,i64 0,i32 %left
 %b=getelementptr [8 x i8],ptr @bytes,i64 0,i32 %right
 %v0=insertelement <2 x ptr> poison,ptr %a,i32 0
 %v=insertelement <2 x ptr> %v0,ptr %b,i32 1
 %w0=insertelement <2 x ptr> poison,ptr %b,i32 0
 %w=insertelement <2 x ptr> %w0,ptr %a,i32 1
 %m=call <2 x i1> @mask(i32 %bits)
 %compared=call <2 x i1> @llvm.vp.icmp.v2p0(<2 x ptr> %v,<2 x ptr> %w,metadata !"eq",<2 x i1> %m,i32 %evl)
 %on=call <2 x i1> @enabled(<2 x i1> %m,i32 %evl)
 %safe=select <2 x i1> %on,<2 x i1> %compared,<2 x i1> zeroinitializer
 %packed=bitcast <2 x i1> %safe to i2
 %r=zext i2 %packed to i32
 ret i32 %r
}
define i32 @pointer_callback(i32 %value,i32 %slot,i32 %bits,i32 %evl){
 %m=call <2 x i1> @mask(i32 %bits)
 %functions=load <2 x ptr>,ptr @choices,align 8
 %nonnull=call <2 x i1> @llvm.vp.icmp.v2p0(<2 x ptr> %functions,<2 x ptr> zeroinitializer,metadata !"ne",<2 x i1> %m,i32 %evl)
 %index=and i32 %slot,1
 %within=icmp ult i32 %index,%evl
 %enabled=extractelement <2 x i1> %m,i32 %index
 %on=and i1 %within,%enabled
 %test=extractelement <2 x i1> %nonnull,i32 %index
 %run=select i1 %on,i1 %test,i1 false
 br i1 %run,label %call,label %done
call:
 %function=extractelement <2 x ptr> %functions,i32 %index
 %r=call i32 %function(i32 %value)
 ret i32 %r
done:ret i32 0
}
