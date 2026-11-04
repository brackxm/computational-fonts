; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Virtual pointer casts with per-lane mask, length and allocation authority.
@bytes=internal constant [8 x i8] zeroinitializer,align 8
declare <2 x i64> @llvm.vp.ptrtoint.v2i64.v2p0(<2 x ptr>,<2 x i1>,i32)
declare <2 x ptr> @llvm.vp.inttoptr.v2p0.v2i64(<2 x i64>,<2 x i1>,i32)
declare <2 x i64> @llvm.vp.add.v2i64(<2 x i64>,<2 x i64>,<2 x i1>,i32)
declare <2 x i32> @llvm.vp.gather.v2i32.v2p0(<2 x ptr>,<2 x i1>,i32)
declare i32 @llvm.vp.reduce.add.v2i32(i32,<2 x i32>,<2 x i1>,i32)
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
define i32 @pointer_roundtrip(i32 %x,i32 %y,i32 %bits,i32 %evl){
 %a=alloca i32,align 4
 %b=alloca i32,align 4
 store i32 %x,ptr %a
 store i32 %y,ptr %b
 %v0=insertelement <2 x ptr> poison,ptr %a,i32 0
 %v=insertelement <2 x ptr> %v0,ptr %b,i32 1
 %m=call <2 x i1> @mask(i32 %bits)
 %addresses=call <2 x i64> @llvm.vp.ptrtoint.v2i64.v2p0(<2 x ptr> %v,<2 x i1> %m,i32 %evl)
 %pointers=call <2 x ptr> @llvm.vp.inttoptr.v2p0.v2i64(<2 x i64> %addresses,<2 x i1> %m,i32 %evl)
 %values=call <2 x i32> @llvm.vp.gather.v2i32.v2p0(<2 x ptr> %pointers,<2 x i1> %m,i32 %evl)
 %r=call i32 @llvm.vp.reduce.add.v2i32(i32 0,<2 x i32> %values,<2 x i1> %m,i32 %evl)
 ret i32 %r
}
define i32 @pointer_offset(i32 %x,i64 %offset,i32 %bits,i32 %evl){
 %a=alloca i32,align 4
 %b=alloca i32,align 4
 store i32 %x,ptr %a
 store i32 19,ptr %b
 %v0=insertelement <2 x ptr> poison,ptr %a,i32 0
 %v=insertelement <2 x ptr> %v0,ptr %b,i32 1
 %o=insertelement <2 x i64> zeroinitializer,i64 %offset,i32 0
 %m=call <2 x i1> @mask(i32 %bits)
 %addresses=call <2 x i64> @llvm.vp.ptrtoint.v2i64.v2p0(<2 x ptr> %v,<2 x i1> %m,i32 %evl)
 %changed=call <2 x i64> @llvm.vp.add.v2i64(<2 x i64> %addresses,<2 x i64> %o,<2 x i1> %m,i32 %evl)
 %pointers=call <2 x ptr> @llvm.vp.inttoptr.v2p0.v2i64(<2 x i64> %changed,<2 x i1> %m,i32 %evl)
 %values=call <2 x i32> @llvm.vp.gather.v2i32.v2p0(<2 x ptr> %pointers,<2 x i1> %m,i32 %evl)
 %r=call i32 @llvm.vp.reduce.add.v2i32(i32 0,<2 x i32> %values,<2 x i1> %m,i32 %evl)
 ret i32 %r
}
define i32 @pointer_ordered(i32 %left,i32 %right,i32 %bits,i32 %evl){
 %a=getelementptr [8 x i8],ptr @bytes,i64 0,i32 %left
 %b=getelementptr [8 x i8],ptr @bytes,i64 0,i32 %right
 %v0=insertelement <2 x ptr> poison,ptr %a,i32 0
 %v=insertelement <2 x ptr> %v0,ptr %b,i32 1
 %w0=insertelement <2 x ptr> poison,ptr %b,i32 0
 %w=insertelement <2 x ptr> %w0,ptr %a,i32 1
 %m=call <2 x i1> @mask(i32 %bits)
 %compared=call <2 x i1> @llvm.vp.icmp.v2p0(<2 x ptr> %v,<2 x ptr> %w,metadata !"ult",<2 x i1> %m,i32 %evl)
 %on=call <2 x i1> @enabled(<2 x i1> %m,i32 %evl)
 %safe=select <2 x i1> %on,<2 x i1> %compared,<2 x i1> zeroinitializer
 %packed=bitcast <2 x i1> %safe to i2
 %r=zext i2 %packed to i32
 ret i32 %r
}
define i32 @pointer_poison_tail(i32 %x,i32 %bits,i32 %evl){
 %a=alloca i32,align 4
 store i32 %x,ptr %a
 %v=insertelement <2 x ptr> poison,ptr %a,i32 0
 %m=call <2 x i1> @mask(i32 %bits)
 %addresses=call <2 x i64> @llvm.vp.ptrtoint.v2i64.v2p0(<2 x ptr> %v,<2 x i1> %m,i32 %evl)
 %pointers=call <2 x ptr> @llvm.vp.inttoptr.v2p0.v2i64(<2 x i64> %addresses,<2 x i1> %m,i32 %evl)
 %values=call <2 x i32> @llvm.vp.gather.v2i32.v2p0(<2 x ptr> %pointers,<2 x i1> %m,i32 %evl)
 %r=call i32 @llvm.vp.reduce.add.v2i32(i32 0,<2 x i32> %values,<2 x i1> %m,i32 %evl)
 ret i32 %r
}
