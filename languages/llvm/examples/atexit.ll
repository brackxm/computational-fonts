; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
declare i32 @atexit(ptr)
declare void @__cxa_finalize(ptr)
@state=global i32 0
@a=global i32 0
@b=global i32 0
define void @first(){%x=load i32,ptr @a
%old=load i32,ptr @state
%y=mul i32 %old,10
%next=add i32 %y,%x
store i32 %next,ptr @state
ret void}
define void @second(){%x=load i32,ptr @b
%old=load i32,ptr @state
%y=mul i32 %old,10
%next=add i32 %y,%x
store i32 %next,ptr @state
ret void}
define i32 @exit_order(i32 %a,i32 %b){
store i32 %a,ptr @a
store i32 %b,ptr @b
%r0=call i32 @atexit(ptr @first)
%r1=call i32 @atexit(ptr @second)
call void @__cxa_finalize(ptr null)
%v=load i32,ptr @state
ret i32 %v}
