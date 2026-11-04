; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Constructor state is observed before descending-priority module cleanup.
declare void @llvm.trap()
@state=global i32 0
@alias=alias void(),ptr @second
@llvm.global_ctors=appending global [1 x {i32,ptr,ptr}] [{i32,ptr,ptr} {i32 101,ptr @ctor,ptr null}]
@llvm.global_dtors=appending global [3 x {i32,ptr,ptr}] [
 {i32,ptr,ptr} {i32 101,ptr @verify,ptr null},
 {i32,ptr,ptr} {i32 202,ptr @alias,ptr null},
 {i32,ptr,ptr} {i32 303,ptr @first,ptr null}]
define void @ctor(){store i32 1,ptr @state
ret void}
define void @first(){%x=load i32,ptr @state
%y=mul i32 %x,10
%z=add i32 %y,3
store i32 %z,ptr @state
ret void}
define void @second(){%x=load i32,ptr @state
%y=mul i32 %x,10
%z=add i32 %y,2
store i32 %z,ptr @state
ret void}
define void @verify(){%x=load i32,ptr @state
%ok=icmp eq i32 %x,132
br i1 %ok,label %done,label %bad
bad: call void @llvm.trap()
br label %done
done: ret void}
define i32 @dtor_order(i32 %x){%v=load i32,ptr @state
%r=add i32 %v,%x
ret i32 %r}
