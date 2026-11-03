; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Fixed lane wiring and predicated tails. All operands remain runtime values.
declare <4 x i1> @llvm.get.active.lane.mask.v4i1.i32(i32,i32)
declare <4 x i32> @llvm.stepvector.v4i32()
declare <4 x i32> @llvm.masked.load.v4i32.p0(ptr,i32,<4 x i1>,<4 x i32>)
declare i32 @llvm.vector.reduce.add.v4i32(<4 x i32>)

define i32 @active_tail_sum(i32 %a,i32 %b,i32 %c,i32 %d,i32 %n) {
entry:
 %count=urem i32 %n,5
 %empty=icmp eq i32 %count,0
 br i1 %empty,label %zero,label %work
zero:
 ret i32 0
work:
 %v0=insertelement <4 x i32> poison,i32 %a,i32 0
 %v1=insertelement <4 x i32> %v0,i32 %b,i32 1
 %v2=insertelement <4 x i32> %v1,i32 %c,i32 2
 %v3=insertelement <4 x i32> %v2,i32 %d,i32 3
 %storage=alloca <4 x i32>,align 16
 store <4 x i32> %v3,ptr %storage,align 16
 %mask=call <4 x i1> @llvm.get.active.lane.mask.v4i1.i32(i32 0,i32 %count)
 %data=call <4 x i32> @llvm.masked.load.v4i32.p0(ptr %storage,i32 16,<4 x i1> %mask,<4 x i32> zeroinitializer)
 %indices=call <4 x i32> @llvm.stepvector.v4i32()
 %added=add <4 x i32> %data,%indices
 %selected=select <4 x i1> %mask,<4 x i32> %added,<4 x i32> zeroinitializer
 %sum=call i32 @llvm.vector.reduce.add.v4i32(<4 x i32> %selected)
 ret i32 %sum
}

declare <4 x i8> @llvm.vector.reverse.v4i8(<4 x i8>)
declare <4 x i8> @llvm.vector.splice.v4i8(<4 x i8>,<4 x i8>,i32)
declare {<2 x i8>,<2 x i8>} @llvm.vector.deinterleave2.v4i8(<4 x i8>)
declare <4 x i8> @llvm.vector.interleave2.v4i8(<2 x i8>,<2 x i8>)
declare i8 @llvm.vector.reduce.add.v4i8(<4 x i8>)

define i8 @window_checksum(i32 %a,i32 %b) {
 %av=bitcast i32 %a to <4 x i8>
 %bv=bitcast i32 %b to <4 x i8>
 %reverse=call <4 x i8> @llvm.vector.reverse.v4i8(<4 x i8> %av)
 %window=call <4 x i8> @llvm.vector.splice.v4i8(<4 x i8> %reverse,<4 x i8> %bv,i32 -1)
 %split=call {<2 x i8>,<2 x i8>} @llvm.vector.deinterleave2.v4i8(<4 x i8> %window)
 %even=extractvalue {<2 x i8>,<2 x i8>} %split,0
 %odd=extractvalue {<2 x i8>,<2 x i8>} %split,1
 %joined=call <4 x i8> @llvm.vector.interleave2.v4i8(<2 x i8> %odd,<2 x i8> %even)
 %weighted=mul <4 x i8> %joined,<i8 1,i8 3,i8 5,i8 7>
 %sum=call i8 @llvm.vector.reduce.add.v4i8(<4 x i8> %weighted)
 ret i8 %sum
}
