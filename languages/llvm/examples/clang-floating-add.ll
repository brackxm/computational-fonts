; ModuleID = 'languages/llvm/examples/floating-add.c'
source_filename = "languages/llvm/examples/floating-add.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local noundef i32 @floating_addsub(i32 noundef %left, i32 noundef %right, i32 noundef %subtract) local_unnamed_addr #0 {
entry:
  %0 = bitcast i32 %left to float
  %1 = bitcast i32 %right to float
  %tobool.not = icmp eq i32 %subtract, 0
  %2 = fneg float %1
  %cond.p = select i1 %tobool.not, float %1, float %2
  %cond = fadd float %cond.p, %0
  %3 = bitcast float %cond to i32
  ret i32 %3
}

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
