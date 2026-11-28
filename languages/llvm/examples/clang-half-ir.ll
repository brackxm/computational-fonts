; ModuleID = 'languages/llvm/examples/half-ir.c'
source_filename = "languages/llvm/examples/half-ir.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: noinline nounwind optnone uwtable
define dso_local i64 @half_ir_roundtrip(i64 noundef %0, i16 noundef zeroext %1, i1 noundef zeroext %2) #0 {
  %4 = alloca i64, align 8
  %5 = alloca i16, align 2
  %6 = alloca i8, align 1
  %7 = alloca [2 x half], align 2
  %8 = alloca double, align 8
  store i64 %0, ptr %4, align 8
  store i16 %1, ptr %5, align 2
  %9 = zext i1 %2 to i8
  store i8 %9, ptr %6, align 1
  %10 = load double, ptr %4, align 8
  %11 = fptrunc double %10 to half
  store half %11, ptr %7, align 2
  %12 = getelementptr inbounds half, ptr %7, i64 1
  %13 = load half, ptr %5, align 2
  store half %13, ptr %12, align 2
  %14 = load i8, ptr %6, align 1
  %15 = trunc i8 %14 to i1
  %16 = zext i1 %15 to i64
  %17 = getelementptr inbounds nuw [2 x half], ptr %7, i64 0, i64 %16
  %18 = load half, ptr %17, align 2
  %19 = fpext half %18 to double
  store double %19, ptr %8, align 8
  %20 = load i64, ptr %8, align 8
  ret i64 %20
}

attributes #0 = { noinline nounwind optnone uwtable "frame-pointer"="all" "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }

!llvm.module.flags = !{!0, !1, !2, !3, !4}
!llvm.ident = !{!5}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{i32 7, !"frame-pointer", i32 2}
!5 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
