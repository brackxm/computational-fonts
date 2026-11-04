; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Numeric alignment is checked in virtual pointer mode.
declare ptr @_Znwm(i64)
declare ptr @_Znam(i64)
declare void @_ZdlPv(ptr)
declare void @_ZdaPv(ptr)
declare ptr @_ZnwmSt11align_val_t(i64,i64)
declare void @_ZdlPvSt11align_val_t(ptr,i64)
define i1 @new_zero(){
 %a=call ptr @_Znwm(i64 0)
 %b=call ptr @_Znam(i64 0)
 %aok=icmp ne ptr %a,null
 %bok=icmp ne ptr %b,null
 %distinct=icmp ne ptr %a,%b
 %both=and i1 %aok,%bok
 %r=and i1 %both,%distinct
 call void @_ZdlPv(ptr %a)
 call void @_ZdaPv(ptr %b)
 ret i1 %r
}
define i32 @new_alignment(i32 %value,i64 %alignment){
 %p=call ptr @_ZnwmSt11align_val_t(i64 4,i64 %alignment)
 store i32 %value,ptr %p
 %address=ptrtoint ptr %p to i64
 %mask=add i64 %alignment,-1
 %bits=and i64 %address,%mask
 %low=trunc i64 %bits to i32
 %v=load i32,ptr %p
 %r=xor i32 %v,%low
 call void @_ZdlPvSt11align_val_t(ptr %p,i64 %alignment)
 ret i32 %r
}
define i8 @new_access(i32 %value,i64 %offset,i1 %early_delete){
 %p=call ptr @_Znwm(i64 4)
 store i32 %value,ptr %p
 br i1 %early_delete,label %early,label %read
early:
 call void @_ZdlPv(ptr %p)
 br label %read
read:
 %q=getelementptr i8,ptr %p,i64 %offset
 %r=load i8,ptr %q
 br i1 %early_delete,label %done,label %release
release:
 call void @_ZdlPv(ptr %p)
 br label %done
done:
 ret i8 %r
}
