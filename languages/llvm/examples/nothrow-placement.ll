; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Imported standard operators; no host C++ runtime executes in the font.
@_ZSt7nothrow=external global i8
@allocators=constant [2 x ptr] [ptr @_ZnwmPv,ptr @_ZnamPv]
@releases=constant [2 x ptr] [ptr @_ZdlPvS_,ptr @_ZdaPvS_]
declare ptr @_ZnwmPv(i64,ptr)
declare ptr @_ZnamPv(i64,ptr)
declare void @_ZdlPvS_(ptr,ptr)
declare void @_ZdaPvS_(ptr,ptr)
declare ptr @_ZnwmSt11align_val_tRKSt9nothrow_t(i64,i64,ptr)
declare void @_ZdlPvSt11align_val_t(ptr,i64)
define i32 @placement_callback(i32 %value,i32 %which){
 %p=alloca i32,align 4
 %index=and i32 %which,1
 %a=getelementptr [2 x ptr],ptr @allocators,i64 0,i32 %index
 %allocate=load ptr,ptr %a
 %q=call ptr %allocate(i64 4,ptr %p)
 store i32 %value,ptr %q
 %d=getelementptr [2 x ptr],ptr @releases,i64 0,i32 %index
 %release=load ptr,ptr %d
 call void %release(ptr %q,ptr %p)
 %r=load i32,ptr %p
 ret i32 %r
}
define i32 @nothrow_alignment(i32 %value,i64 %alignment){
 %p=call ptr @_ZnwmSt11align_val_tRKSt9nothrow_t(i64 4,i64 %alignment,ptr @_ZSt7nothrow)
 %null=icmp eq ptr %p,null
 br i1 %null,label %failed,label %success
failed: ret i32 7
success:
 store i32 %value,ptr %p
 %r=load i32,ptr %p
 call void @_ZdlPvSt11align_val_t(ptr %p,i64 %alignment)
 ret i32 %r
}
