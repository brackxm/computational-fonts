; ModuleID = 'languages/llvm/examples/string-spans.c'
source_filename = "languages/llvm/examples/string-spans.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

@.str = private unnamed_addr constant [3 x i8] c"ab\00", align 1
@.str.1 = private unnamed_addr constant [3 x i8] c"bX\00", align 1

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local i32 @string_spans(i32 noundef %0) local_unnamed_addr #0 {
  %2 = alloca [3 x i8], align 1
  %3 = trunc i32 %0 to i8
  store i8 %3, ptr %2, align 1, !tbaa !5
  %4 = getelementptr inbounds nuw i8, ptr %2, i64 1
  %5 = lshr i32 %0, 8
  %6 = trunc i32 %5 to i8
  store i8 %6, ptr %4, align 1, !tbaa !5
  %7 = getelementptr inbounds nuw i8, ptr %2, i64 2
  store i8 0, ptr %7, align 1, !tbaa !5
  %8 = call i64 @strspn(ptr noundef nonnull %2, ptr noundef nonnull @.str) #2
  %9 = call i64 @strcspn(ptr noundef nonnull %2, ptr noundef nonnull @.str.1)
  %10 = call ptr @strpbrk(ptr noundef nonnull %2, ptr noundef nonnull @.str.1) #2
  %11 = icmp eq ptr %10, %2
  %12 = icmp eq ptr %10, %4
  %13 = select i1 %12, i32 131072, i32 0
  %14 = select i1 %11, i32 65536, i32 %13
  %15 = trunc i64 %8 to i32
  %16 = trunc i64 %9 to i32
  %17 = shl i32 %16, 8
  %18 = or i32 %17, %15
  %19 = or i32 %18, %14
  ret i32 %19
}

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: read)
declare i64 @strspn(ptr noundef captures(none), ptr noundef captures(none)) local_unnamed_addr #1

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: read)
declare i64 @strcspn(ptr noundef captures(none), ptr noundef captures(none)) local_unnamed_addr #1

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: read)
declare ptr @strpbrk(ptr noundef, ptr noundef captures(none)) local_unnamed_addr #1

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { mustprogress nocallback nofree nounwind willreturn memory(argmem: read) "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #2 = { nounwind }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
!5 = !{!6, !6, i64 0}
!6 = !{!"omnipotent char", !7, i64 0}
!7 = !{!"Simple C/C++ TBAA"}
