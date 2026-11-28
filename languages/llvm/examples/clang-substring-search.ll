; ModuleID = 'languages/llvm/examples/substring-search.c'
source_filename = "languages/llvm/examples/substring-search.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

@.str = private unnamed_addr constant [3 x i8] c"ab\00", align 1

; Function Attrs: nounwind uwtable
define dso_local i32 @substring_search(i32 noundef %0, i32 noundef %1, i32 noundef %2) local_unnamed_addr #0 {
  %4 = alloca [5 x i8], align 1
  %5 = alloca [2 x i8], align 1
  %6 = trunc i32 %0 to i8
  store i8 %6, ptr %4, align 1, !tbaa !5
  %7 = getelementptr inbounds nuw i8, ptr %4, i64 1
  %8 = lshr i32 %0, 8
  %9 = trunc i32 %8 to i8
  store i8 %9, ptr %7, align 1, !tbaa !5
  %10 = getelementptr inbounds nuw i8, ptr %4, i64 2
  %11 = lshr i32 %0, 16
  %12 = trunc i32 %11 to i8
  store i8 %12, ptr %10, align 1, !tbaa !5
  %13 = getelementptr inbounds nuw i8, ptr %4, i64 3
  %14 = lshr i32 %0, 24
  %15 = trunc nuw i32 %14 to i8
  store i8 %15, ptr %13, align 1, !tbaa !5
  %16 = getelementptr inbounds nuw i8, ptr %4, i64 4
  store i8 0, ptr %16, align 1, !tbaa !5
  %17 = trunc i32 %1 to i8
  store i8 %17, ptr %5, align 1, !tbaa !5
  %18 = getelementptr inbounds nuw i8, ptr %5, i64 1
  %19 = lshr i32 %1, 8
  %20 = trunc i32 %19 to i8
  store i8 %20, ptr %18, align 1, !tbaa !5
  %21 = call ptr @memrchr(ptr noundef nonnull dereferenceable(4) %4, i32 noundef %2, i64 noundef 4)
  %22 = icmp eq ptr %21, null
  %23 = ptrtoint ptr %21 to i64
  %24 = ptrtoint ptr %4 to i64
  %25 = sub i64 %23, %24
  %26 = trunc i64 %25 to i32
  %27 = add i32 %26, 1
  %28 = select i1 %22, i32 0, i32 %27
  %29 = call ptr @strchrnul(ptr noundef nonnull %4, i32 noundef %2) #3
  %30 = icmp eq ptr %29, null
  %31 = ptrtoint ptr %29 to i64
  %32 = sub i64 %31, %24
  %33 = trunc i64 %32 to i32
  %34 = call ptr @strstr(ptr noundef nonnull dereferenceable(1) %4, ptr noundef nonnull dereferenceable(1) @.str) #3
  %35 = icmp eq ptr %34, null
  %36 = ptrtoint ptr %34 to i64
  %37 = sub i64 %36, %24
  %38 = trunc i64 %37 to i32
  %39 = call ptr @memmem(ptr noundef nonnull %4, i64 noundef 4, ptr noundef nonnull %5, i64 noundef 2) #3
  %40 = icmp eq ptr %39, null
  %41 = ptrtoint ptr %39 to i64
  %42 = sub i64 %41, %24
  %43 = trunc i64 %42 to i32
  %44 = shl i32 %33, 8
  %45 = add i32 %44, 256
  %46 = select i1 %30, i32 0, i32 %45
  %47 = or i32 %46, %28
  %48 = shl i32 %38, 16
  %49 = add i32 %48, 65536
  %50 = select i1 %35, i32 0, i32 %49
  %51 = or i32 %47, %50
  %52 = shl i32 %43, 24
  %53 = add i32 %52, 16777216
  %54 = select i1 %40, i32 0, i32 %53
  %55 = or i32 %51, %54
  ret i32 %55
}

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: read)
declare ptr @memrchr(ptr noundef, i32 noundef, i64 noundef) local_unnamed_addr #1

declare ptr @strchrnul(ptr noundef, i32 noundef) local_unnamed_addr #2

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: read)
declare ptr @strstr(ptr noundef, ptr noundef captures(none)) local_unnamed_addr #1

declare ptr @memmem(ptr noundef, i64 noundef, ptr noundef, i64 noundef) local_unnamed_addr #2

attributes #0 = { nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { mustprogress nocallback nofree nounwind willreturn memory(argmem: read) "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #2 = { "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #3 = { nounwind }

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
