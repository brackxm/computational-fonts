; ModuleID = 'languages/llvm/examples/floating-frexp.c'
source_filename = "languages/llvm/examples/floating-frexp.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local { i64, i32 } @floating_frexp(i64 noundef %0) local_unnamed_addr #0 {
  %2 = bitcast i64 %0 to double
  %3 = tail call { double, i32 } @llvm.frexp.f64.i32(double %2)
  %4 = extractvalue { double, i32 } %3, 1
  %5 = extractvalue { double, i32 } %3, 0
  %6 = bitcast double %5 to i64
  %7 = insertvalue { i64, i32 } poison, i64 %6, 0
  %8 = insertvalue { i64, i32 } %7, i32 %4, 1
  ret { i64, i32 } %8
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare { double, i32 } @llvm.frexp.f64.i32(double) #1

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none) }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
