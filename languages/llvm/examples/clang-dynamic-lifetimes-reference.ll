; ModuleID = 'languages/llvm/examples/dynamic-lifetimes-reference.c'
source_filename = "languages/llvm/examples/dynamic-lifetimes-reference.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local i32 @lifetime_last_reference(i32 noundef %input, i32 noundef %value) local_unnamed_addr #0 {
entry:
  %and = and i32 %input, 3
  %add = add nuw nsw i32 %and, 1
  %add1 = add i32 %add, %value
  ret i32 %add1
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local i32 @lifetime_loop_reference(i32 noundef %value, i32 noundef %input) local_unnamed_addr #0 {
entry:
  %and = and i32 %input, 3
  %0 = add nsw i32 %and, -1
  %1 = zext i32 %0 to i33
  %.mask = and i32 %input, 3
  %2 = zext nneg i32 %.mask to i33
  %3 = mul i33 %1, %2
  %4 = lshr i33 %3, 1
  %5 = trunc nuw i33 %4 to i32
  %6 = add i32 %value, 1
  %7 = mul i32 %6, %and
  %8 = add i32 %value, %7
  %9 = add i32 %8, %5
  ret i32 %9
}

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
