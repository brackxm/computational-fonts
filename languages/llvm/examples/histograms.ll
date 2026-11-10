; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Masked scalar histogram counters, with repeated indices and wrapping additions.

@byte_counts=global [4 x i8] zeroinitializer,align 16
declare void @llvm.experimental.vector.histogram.add.v4p0.i8(<4 x ptr>,i8,<4 x i1>)
define [4 x i8] @histogram_counts(i8 %a,i8 %b,i8 %c,i8 %d,<4 x i32> %indices,i8 %increment,<4 x i1> %mask){
%v0=insertvalue [4 x i8] poison,i8 %a,0
%v1=insertvalue [4 x i8] %v0,i8 %b,1
%v2=insertvalue [4 x i8] %v1,i8 %c,2
%values=insertvalue [4 x i8] %v2,i8 %d,3
store [4 x i8] %values,ptr @byte_counts,align 16
%p=getelementptr i8,ptr @byte_counts,<4 x i32> %indices
call void @llvm.experimental.vector.histogram.add.v4p0.i8(<4 x ptr>  %p,i8 %increment,<4 x i1> %mask)
%r=load [4 x i8],ptr @byte_counts,align 16
ret [4 x i8] %r}

@tiny_counts=global [4 x i3] zeroinitializer,align 16
declare void @llvm.experimental.vector.histogram.add.v4p0.i3(<4 x ptr>,i3,<4 x i1>)
define [4 x i3] @histogram_wrap(i3 %a,i3 %b,i3 %c,i3 %d,<4 x i32> %indices,i3 %increment,<4 x i1> %mask){
%v0=insertvalue [4 x i3] poison,i3 %a,0
%v1=insertvalue [4 x i3] %v0,i3 %b,1
%v2=insertvalue [4 x i3] %v1,i3 %c,2
%values=insertvalue [4 x i3] %v2,i3 %d,3
store [4 x i3] %values,ptr @tiny_counts,align 16
%p=getelementptr i3,ptr @tiny_counts,<4 x i32> %indices
call void @llvm.experimental.vector.histogram.add.v4p0.i3(<4 x ptr>  %p,i3 %increment,<4 x i1> %mask)
%r=load [4 x i3],ptr @tiny_counts,align 16
ret [4 x i3] %r}