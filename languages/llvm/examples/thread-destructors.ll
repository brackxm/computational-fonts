; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; TLS exit callbacks are distinct from explicit DSO finalization.
@a=thread_local global i32 0,align 4
@b=thread_local global i32 0,align 4
@c=thread_local global i32 0,align 4
@log=global i32 0,align 4
@expected=global i32 0,align 4
@dso=global i8 0

declare i32 @__cxa_thread_atexit_impl(ptr,ptr,ptr)
declare i32 @__cxa_thread_atexit(ptr,ptr,ptr)
declare i32 @__cxa_atexit(ptr,ptr,ptr)
declare void @__cxa_finalize(ptr)
declare void @llvm.trap()

define internal void @record(ptr %p){
 %x=load i32,ptr %p
 %old=load i32,ptr @log
 %shift=mul i32 %old,10
 %next=add i32 %shift,%x
 store i32 %next,ptr @log
 ret void
}
define internal void @check(ptr %ignored){
 %actual=load i32,ptr @log
 %wanted=load i32,ptr @expected
 %same=icmp eq i32 %actual,%wanted
 br i1 %same,label %ok,label %bad
bad:call void @llvm.trap()
 unreachable
ok:ret void
}
define internal void @outer(ptr %p){
 call void @record(ptr %p)
 %r=call i32 @__cxa_thread_atexit_impl(ptr @record,ptr @c,ptr @dso)
 ret void
}
define i32 @tls_exit_order(i32 %x,i32 %choose){
entry:
 store i32 %x,ptr @a
 %y=add i32 %x,1
 store i32 %y,ptr @b
 %with_second=icmp ne i32 %choose,0
 %shift=mul i32 %y,10
 %both=add i32 %shift,%x
 %wanted=select i1 %with_second,i32 %both,i32 %x
 store i32 %wanted,ptr @expected
 %r0=call i32 @__cxa_thread_atexit_impl(ptr @record,ptr @a,ptr @dso)
 %ordinary=call i32 @__cxa_atexit(ptr @check,ptr null,ptr @dso)
 br i1 %with_second,label %second,label %done
second:
 %r1=call i32 @__cxa_thread_atexit(ptr @record,ptr @b,ptr @dso)
 br label %done
done:
 %result=add i32 %x,7
 ret i32 %result
}
define i32 @tls_finalize_scope(i32 %x){
 store i32 %x,ptr @a
 %t=call i32 @__cxa_thread_atexit_impl(ptr @record,ptr @a,ptr @dso)
 %v=call i32 @__cxa_atexit(ptr @check,ptr null,ptr @dso)
 call void @__cxa_finalize(ptr @dso)
 store i32 %x,ptr @expected
 %v2=call i32 @__cxa_atexit(ptr @check,ptr null,ptr @dso)
 %snapshot=load i32,ptr @log
 ret i32 %snapshot
}
define i32 @tls_nested_registration(i32 %x){
 store i32 %x,ptr @a
 %y=add i32 %x,1
 store i32 %y,ptr @b
 %z=add i32 %x,2
 store i32 %z,ptr @c
 %t0=mul i32 %y,10
 %t1=add i32 %t0,%z
 %t2=mul i32 %t1,10
 %wanted=add i32 %t2,%x
 store i32 %wanted,ptr @expected
 %r0=call i32 @__cxa_thread_atexit_impl(ptr @record,ptr @a,ptr @dso)
 %r1=call i32 @__cxa_thread_atexit_impl(ptr @outer,ptr @b,ptr @dso)
 %v=call i32 @__cxa_atexit(ptr @check,ptr null,ptr @dso)
 ret i32 %x
}
