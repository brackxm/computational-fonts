; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Bounded heap memory with observable bounds/lifetime diagnostics.
declare ptr @malloc(i64)
declare ptr @calloc(i64,i64)
declare ptr @realloc(ptr,i64)
declare void @free(ptr)
define i8 @heap_access(i32 %value,i64 %offset,i1 %early_free){
 %p=call ptr @malloc(i64 4)
 store i32 %value,ptr %p,align 4
 br i1 %early_free,label %early,label %read
early:
 call void @free(ptr %p)
 br label %read
read:
 %q=getelementptr i8,ptr %p,i64 %offset
 %r=load i8,ptr %q
 br i1 %early_free,label %done,label %release
release:
 call void @free(ptr %p)
 br label %done
done:
 ret i8 %r
}
define i1 @heap_overflow(i64 %count){
 %p=call ptr @calloc(i64 %count,i64 16)
 %null=icmp eq ptr %p,null
 call void @free(ptr %p)
 ret i1 %null
}
define i32 @heap_zero_size(){
 %a=call ptr @malloc(i64 0)
 %b=call ptr @calloc(i64 0,i64 7)
 %c=call ptr @realloc(ptr null,i64 0)
 %a0=icmp eq ptr %a,null
 %b0=icmp eq ptr %b,null
 %c0=icmp eq ptr %c,null
 %all=and i1 %a0,%b0
 %r=and i1 %all,%c0
 %out=zext i1 %r to i32
 ret i32 %out
}
