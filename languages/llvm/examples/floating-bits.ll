; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Exact sign operations and class queries behind integer bitcast wrappers.
declare float @llvm.fabs.f32(float)
declare float @llvm.copysign.f32(float,float)
declare i1 @llvm.is.fpclass.f32(float,i32 immarg)
define {i32,i32,i32,i16} @floating_bits32(i32 %bits,i32 %sign) {
entry:
  %x=bitcast i32 %bits to float
  %y=bitcast i32 %sign to float
  %a=call float @llvm.fabs.f32(float %x)
  %b=call float @llvm.copysign.f32(float %x,float %y)
  %c=fneg float %x
  %abs=bitcast float %a to i32
  %copied=bitcast float %b to i32
  %negative=bitcast float %c to i32
  %test0=call i1 @llvm.is.fpclass.f32(float %x,i32 1)
  %extend0=zext i1 %test0 to i16
  %flag0=shl i16 %extend0,0
  %test1=call i1 @llvm.is.fpclass.f32(float %x,i32 2)
  %extend1=zext i1 %test1 to i16
  %flag1=shl i16 %extend1,1
  %flags1=or i16 %flag0,%flag1
  %test2=call i1 @llvm.is.fpclass.f32(float %x,i32 4)
  %extend2=zext i1 %test2 to i16
  %flag2=shl i16 %extend2,2
  %flags2=or i16 %flags1,%flag2
  %test3=call i1 @llvm.is.fpclass.f32(float %x,i32 8)
  %extend3=zext i1 %test3 to i16
  %flag3=shl i16 %extend3,3
  %flags3=or i16 %flags2,%flag3
  %test4=call i1 @llvm.is.fpclass.f32(float %x,i32 16)
  %extend4=zext i1 %test4 to i16
  %flag4=shl i16 %extend4,4
  %flags4=or i16 %flags3,%flag4
  %test5=call i1 @llvm.is.fpclass.f32(float %x,i32 32)
  %extend5=zext i1 %test5 to i16
  %flag5=shl i16 %extend5,5
  %flags5=or i16 %flags4,%flag5
  %test6=call i1 @llvm.is.fpclass.f32(float %x,i32 64)
  %extend6=zext i1 %test6 to i16
  %flag6=shl i16 %extend6,6
  %flags6=or i16 %flags5,%flag6
  %test7=call i1 @llvm.is.fpclass.f32(float %x,i32 128)
  %extend7=zext i1 %test7 to i16
  %flag7=shl i16 %extend7,7
  %flags7=or i16 %flags6,%flag7
  %test8=call i1 @llvm.is.fpclass.f32(float %x,i32 256)
  %extend8=zext i1 %test8 to i16
  %flag8=shl i16 %extend8,8
  %flags8=or i16 %flags7,%flag8
  %test9=call i1 @llvm.is.fpclass.f32(float %x,i32 512)
  %extend9=zext i1 %test9 to i16
  %flag9=shl i16 %extend9,9
  %flags9=or i16 %flags8,%flag9
  %r0=insertvalue {i32,i32,i32,i16} poison,i32 %abs,0
  %r1=insertvalue {i32,i32,i32,i16} %r0,i32 %copied,1
  %r2=insertvalue {i32,i32,i32,i16} %r1,i32 %negative,2
  %r3=insertvalue {i32,i32,i32,i16} %r2,i16 %flags9,3
  ret {i32,i32,i32,i16} %r3
}
declare double @llvm.fabs.f64(double)
declare double @llvm.copysign.f64(double,double)
declare i1 @llvm.is.fpclass.f64(double,i32 immarg)
define {i64,i64,i64,i16} @floating_bits64(i64 %bits,i64 %sign) {
entry:
  %x=bitcast i64 %bits to double
  %y=bitcast i64 %sign to double
  %a=call double @llvm.fabs.f64(double %x)
  %b=call double @llvm.copysign.f64(double %x,double %y)
  %c=fneg double %x
  %abs=bitcast double %a to i64
  %copied=bitcast double %b to i64
  %negative=bitcast double %c to i64
  %test0=call i1 @llvm.is.fpclass.f64(double %x,i32 1)
  %extend0=zext i1 %test0 to i16
  %flag0=shl i16 %extend0,0
  %test1=call i1 @llvm.is.fpclass.f64(double %x,i32 2)
  %extend1=zext i1 %test1 to i16
  %flag1=shl i16 %extend1,1
  %flags1=or i16 %flag0,%flag1
  %test2=call i1 @llvm.is.fpclass.f64(double %x,i32 4)
  %extend2=zext i1 %test2 to i16
  %flag2=shl i16 %extend2,2
  %flags2=or i16 %flags1,%flag2
  %test3=call i1 @llvm.is.fpclass.f64(double %x,i32 8)
  %extend3=zext i1 %test3 to i16
  %flag3=shl i16 %extend3,3
  %flags3=or i16 %flags2,%flag3
  %test4=call i1 @llvm.is.fpclass.f64(double %x,i32 16)
  %extend4=zext i1 %test4 to i16
  %flag4=shl i16 %extend4,4
  %flags4=or i16 %flags3,%flag4
  %test5=call i1 @llvm.is.fpclass.f64(double %x,i32 32)
  %extend5=zext i1 %test5 to i16
  %flag5=shl i16 %extend5,5
  %flags5=or i16 %flags4,%flag5
  %test6=call i1 @llvm.is.fpclass.f64(double %x,i32 64)
  %extend6=zext i1 %test6 to i16
  %flag6=shl i16 %extend6,6
  %flags6=or i16 %flags5,%flag6
  %test7=call i1 @llvm.is.fpclass.f64(double %x,i32 128)
  %extend7=zext i1 %test7 to i16
  %flag7=shl i16 %extend7,7
  %flags7=or i16 %flags6,%flag7
  %test8=call i1 @llvm.is.fpclass.f64(double %x,i32 256)
  %extend8=zext i1 %test8 to i16
  %flag8=shl i16 %extend8,8
  %flags8=or i16 %flags7,%flag8
  %test9=call i1 @llvm.is.fpclass.f64(double %x,i32 512)
  %extend9=zext i1 %test9 to i16
  %flag9=shl i16 %extend9,9
  %flags9=or i16 %flags8,%flag9
  %r0=insertvalue {i64,i64,i64,i16} poison,i64 %abs,0
  %r1=insertvalue {i64,i64,i64,i16} %r0,i64 %copied,1
  %r2=insertvalue {i64,i64,i64,i16} %r1,i64 %negative,2
  %r3=insertvalue {i64,i64,i64,i16} %r2,i16 %flags9,3
  ret {i64,i64,i64,i16} %r3
}

; Mixed typed storage and scalar/vector reshaping preserve all payload bits.
define i64 @floating_storage(i64 %bits,i1 %flip) {
entry:
  %v=bitcast i64 %bits to <2 x float>
  %p=alloca <2 x float>,align 8
  store <2 x float> %v,ptr %p,align 8
  %loaded=load <2 x float>,ptr %p,align 8
  %neg=fneg <2 x float> %loaded
  %selected=select i1 %flip,<2 x float> %neg,<2 x float> %loaded
  %r=bitcast <2 x float> %selected to i64
  ret i64 %r
}
