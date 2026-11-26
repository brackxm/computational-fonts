; ModuleID = 'languages/llvm/examples/floating-reduce-ordered.c'
source_filename = "languages/llvm/examples/floating-reduce-ordered.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: nofree norecurse nosync nounwind memory(none) uwtable
define dso_local i32 @floating_reduce_sum(i32 noundef %0, i32 noundef %1, i32 noundef %2) local_unnamed_addr #0 {
  %4 = insertelement <2 x i32> poison, i32 %1, i64 0
  %5 = insertelement <2 x i32> %4, i32 %2, i64 1
  %6 = bitcast <2 x i32> %5 to <2 x float>
  %7 = bitcast i32 %0 to float
  %8 = insertelement <2 x float> <float poison, float -0.000000e+00>, float %7, i64 0
  %9 = fadd <2 x float> %8, %6
  %10 = tail call float @llvm.vector.reduce.fadd.v2f32(float -0.000000e+00, <2 x float> %9)
  %11 = bitcast float %10 to i32
  ret i32 %11
}

; Function Attrs: nofree norecurse nosync nounwind memory(none) uwtable
define dso_local i32 @floating_reduce_product(i32 noundef %0, i32 noundef %1, i32 noundef %2) local_unnamed_addr #0 {
  %4 = insertelement <2 x i32> poison, i32 %1, i64 0
  %5 = insertelement <2 x i32> %4, i32 %2, i64 1
  %6 = bitcast <2 x i32> %5 to <2 x float>
  %7 = bitcast i32 %0 to float
  %8 = insertelement <2 x float> <float poison, float 1.000000e+00>, float %7, i64 0
  %9 = fmul <2 x float> %8, %6
  %10 = tail call float @llvm.vector.reduce.fmul.v2f32(float 1.000000e+00, <2 x float> %9)
  %11 = bitcast float %10 to i32
  ret i32 %11
}

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare float @llvm.vector.reduce.fadd.v2f32(float, <2 x float>) #1

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare float @llvm.vector.reduce.fmul.v2f32(float, <2 x float>) #1

attributes #0 = { nofree norecurse nosync nounwind memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { nocallback nofree nosync nounwind speculatable willreturn memory(none) }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
