; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; The ABI completion byte is observable; private runtime bytes are not outputs.
@guards=internal global [2 x i64] zeroinitializer,align 8
declare i32 @__cxa_guard_acquire(ptr)
declare void @__cxa_guard_release(ptr)
declare void @__cxa_guard_abort(ptr)
define i32 @guard_retry(i1 %which,i1 %retry) {
  %index=zext i1 %which to i64
  %other=xor i64 %index,1
  %p=getelementptr [2 x i64],ptr @guards,i64 0,i64 %index
  %q=getelementptr [2 x i64],ptr @guards,i64 0,i64 %other
  %first=call i32 @__cxa_guard_acquire(ptr %p)
  %during=load i8,ptr %p,align 8
  br i1 %retry,label %abort,label %release
abort:
  call void @__cxa_guard_abort(ptr %p)
  br label %again
release:
  call void @__cxa_guard_release(ptr %p)
  br label %again
again:
  %second=call i32 @__cxa_guard_acquire(ptr %p)
  %needs=icmp ne i32 %second,0
  br i1 %needs,label %finish,label %done
finish:
  call void @__cxa_guard_release(ptr %p)
  br label %done
done:
  %third=call i32 @__cxa_guard_acquire(ptr %q)
  call void @__cxa_guard_release(ptr %q)
  %fourth=call i32 @__cxa_guard_acquire(ptr %p)
  %a=load i8,ptr %p,align 8
  %b=load i8,ptr %q,align 8
  %s=shl i32 %second,1
  %t=shl i32 %third,2
  %f=shl i32 %fourth,3
  %d=zext i8 %during to i32
  %ds=shl i32 %d,8
  %az=zext i8 %a to i32
  %as=shl i32 %az,16
  %bz=zext i8 %b to i32
  %bs=shl i32 %bz,24
  %r0=or i32 %first,%s
  %r1=or i32 %r0,%t
  %r2=or i32 %r1,%f
  %r3=or i32 %r2,%ds
  %r4=or i32 %r3,%as
  %r=or i32 %r4,%bs
  ret i32 %r
}
