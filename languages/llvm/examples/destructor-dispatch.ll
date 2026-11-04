; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
declare i32 @__cxa_atexit(ptr,ptr,ptr)
declare void @__cxa_finalize(ptr)
@state=global i32 0
@value=global i32 0
define void @record(ptr %p){%x=load i32,ptr %p
store i32 %x,ptr @state
ret void}
define i32 @ignore(ptr %f,ptr %p,ptr %dso){ret i32 0}
define i32 @register_cleanup(i32 %which,i32 %x){
store i32 %x,ptr @value
%yes=icmp ne i32 %which,0
%register=select i1 %yes,ptr @__cxa_atexit,ptr @ignore
%r=call i32 %register(ptr @record,ptr @value,ptr null)
call void @__cxa_finalize(ptr null)
%v=load i32,ptr @state
ret i32 %v}
