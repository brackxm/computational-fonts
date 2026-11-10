; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Manifest constant queries are resolved from IR, independently of runtime bits.
@data=global i32 7,align 4
declare i1 @llvm.is.constant.i32(i32)
declare i1 @llvm.is.constant.p0(ptr)
declare i1 @llvm.is.constant.v2i32(<2 x i32>)
declare void @llvm.sideeffect()

define i32 @constant_flags(i32 %x){
 %a=call i1 @llvm.is.constant.i32(i32 7)
 %b=call i1 @llvm.is.constant.i32(i32 %x)
 %c=call i1 @llvm.is.constant.i32(i32 poison)
 %d=call i1 @llvm.is.constant.p0(ptr @data)
 %e=call i1 @llvm.is.constant.p0(ptr null)
 %f=call i1 @llvm.is.constant.v2i32(<2 x i32> <i32 undef,i32 poison>)
 %a0=zext i1 %a to i32
 %b0=zext i1 %b to i32
 %b1=shl i32 %b0,1
 %c0=zext i1 %c to i32
 %c1=shl i32 %c0,2
 %d0=zext i1 %d to i32
 %d1=shl i32 %d0,3
 %e0=zext i1 %e to i32
 %e1=shl i32 %e0,4
 %f0=zext i1 %f to i32
 %f1=shl i32 %f0,5
 %t0=or i32 %a0,%b1
 %t1=or i32 %t0,%c1
 %t2=or i32 %t1,%d1
 %t3=or i32 %t2,%e1
 %flags=or i32 %t3,%f1
 %r=xor i32 %flags,%x
 ret i32 %r
}
define i32 @constant_folded(i32 %x){
 %zero=xor i32 %x,%x
 %q=call i1 @llvm.is.constant.i32(i32 %zero)
 %bit=zext i1 %q to i32
 %r=add i32 %x,%bit
 ret i32 %r
}
define i32 @sideeffect_count(i32 %n){
entry:
 %bound=and i32 %n,7
 %empty=icmp eq i32 %bound,0
 br i1 %empty,label %done,label %loop
loop:
 %left=phi i32 [%bound,%entry],[%next,%loop]
 call void @llvm.sideeffect()
 %next=sub i32 %left,1
 %finished=icmp eq i32 %next,0
 br i1 %finished,label %done,label %loop
done:ret i32 7
}
define i32 @sideeffect_spin(i1 %run){
entry:br i1 %run,label %spin,label %done
spin:call void @llvm.sideeffect()
 br label %spin
done:ret i32 7
}
