; ModuleID = 'languages/llvm/examples/partial-reduction-reference.c'
source_filename = "languages/llvm/examples/partial-reduction-reference.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local noundef i32 @partial_reference(i32 noundef %a, i32 noundef %b, i32 noundef %x0, i32 noundef %x1, i32 noundef %x2, i32 noundef %x3) local_unnamed_addr #0 {
entry:
  %add = add i32 %x0, %a
  %add1 = add i32 %x1, %b
  %add2 = add i32 %add, %x2
  %add3 = add i32 %add1, %x3
  %xor = xor i32 %add3, %add2
  ret i32 %xor
}

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
