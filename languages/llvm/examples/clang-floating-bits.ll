; ModuleID = 'languages/llvm/examples/floating-bits.c'
source_filename = "languages/llvm/examples/floating-bits.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local noundef i32 @floating_sign(i32 noundef %magnitude, i32 noundef %sign) local_unnamed_addr #0 {
entry:
  %0 = bitcast i32 %magnitude to float
  %1 = bitcast i32 %sign to float
  %2 = tail call float @llvm.copysign.f32(float %0, float %1)
  %3 = bitcast float %2 to i32
  ret i32 %3
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare float @llvm.copysign.f32(float, float) #1

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local range(i32 0, 8) i32 @floating_class(i64 noundef %bits) local_unnamed_addr #0 {
entry:
  %0 = bitcast i64 %bits to double
  %1 = tail call i1 @llvm.is.fpclass.f64(double %0, i32 297)
  %2 = zext i1 %1 to i32
  %3 = tail call i1 @llvm.is.fpclass.f64(double %0, i32 144)
  %shl = select i1 %3, i32 2, i32 0
  %or = or disjoint i32 %shl, %2
  %4 = tail call i1 @llvm.is.fpclass.f64(double %0, i32 582)
  %shl1 = select i1 %4, i32 4, i32 0
  %or2 = or disjoint i32 %or, %shl1
  ret i32 %or2
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i1 @llvm.is.fpclass.f64(double, i32 immarg) #1

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none) }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
