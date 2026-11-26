; ModuleID = 'languages/llvm/examples/floating-reduce-extrema.c'
source_filename = "languages/llvm/examples/floating-reduce-extrema.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local i32 @floating_reduce_extrema(i32 noundef %0, i32 noundef %1, i32 noundef %2, i32 noundef %3) local_unnamed_addr #0 {
  %5 = insertelement <3 x i32> poison, i32 %0, i64 0
  %6 = insertelement <3 x i32> %5, i32 %1, i64 1
  %7 = insertelement <3 x i32> %6, i32 %2, i64 2
  %8 = bitcast <3 x i32> %7 to <3 x float>
  %9 = and i32 %3, 3
  switch i32 %9, label %16 [
    i32 0, label %10
    i32 1, label %12
    i32 2, label %14
    i32 3, label %17
  ]

10:                                               ; preds = %4
  %11 = tail call float @llvm.vector.reduce.fmin.v3f32(<3 x float> %8)
  br label %19

12:                                               ; preds = %4
  %13 = tail call float @llvm.vector.reduce.fmax.v3f32(<3 x float> %8)
  br label %19

14:                                               ; preds = %4
  %15 = tail call float @llvm.vector.reduce.fminimum.v3f32(<3 x float> %8)
  br label %19

16:                                               ; preds = %4
  unreachable

17:                                               ; preds = %4
  %18 = tail call float @llvm.vector.reduce.fmaximum.v3f32(<3 x float> %8)
  br label %19

19:                                               ; preds = %17, %14, %12, %10
  %20 = phi float [ %11, %10 ], [ %13, %12 ], [ %15, %14 ], [ %18, %17 ]
  %21 = bitcast float %20 to i32
  ret i32 %21
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare float @llvm.vector.reduce.fmin.v3f32(<3 x float>) #1

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare float @llvm.vector.reduce.fmax.v3f32(<3 x float>) #1

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare float @llvm.vector.reduce.fminimum.v3f32(<3 x float>) #1

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare float @llvm.vector.reduce.fmaximum.v3f32(<3 x float>) #1

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none) }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
