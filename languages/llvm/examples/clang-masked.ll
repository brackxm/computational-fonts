; ModuleID = 'languages/llvm/examples/masked.c'
source_filename = "languages/llvm/examples/masked.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: nofree norecurse nosync nounwind memory(none) uwtable
define dso_local i32 @masked_sum(i32 noundef %0, i32 noundef %1, i32 noundef %2, i32 noundef %3, i32 noundef %4) local_unnamed_addr #0 {
  %6 = alloca [4 x i32], align 16
  call void @llvm.lifetime.start.p0(i64 16, ptr nonnull %6) #6
  store i32 %0, ptr %6, align 16, !tbaa !5
  %7 = getelementptr inbounds i8, ptr %6, i64 4
  store i32 %1, ptr %7, align 4, !tbaa !5
  %8 = getelementptr inbounds i8, ptr %6, i64 8
  store i32 %2, ptr %8, align 8, !tbaa !5
  %9 = getelementptr inbounds i8, ptr %6, i64 12
  store i32 %3, ptr %9, align 4, !tbaa !5
  %10 = urem i32 %4, 5
  %11 = call fastcc i32 @helper(ptr noundef nonnull %6, i32 noundef %10)
  call void @llvm.lifetime.end.p0(i64 16, ptr nonnull %6) #6
  ret i32 %11
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.start.p0(i64 immarg, ptr nocapture) #1

; Function Attrs: nofree noinline norecurse nosync nounwind memory(argmem: read) uwtable
define internal fastcc i32 @helper(ptr nocapture noundef readonly %0, i32 noundef %1) unnamed_addr #2 {
  %3 = zext i32 %1 to i64
  %4 = insertelement <4 x i64> poison, i64 %3, i64 0
  %5 = shufflevector <4 x i64> %4, <4 x i64> poison, <4 x i32> zeroinitializer
  %6 = icmp ugt <4 x i64> %5, <i64 0, i64 1, i64 2, i64 3>
  %7 = tail call <4 x i32> @llvm.masked.load.v4i32.p0(ptr %0, i32 4, <4 x i1> %6, <4 x i32> zeroinitializer), !tbaa !5
  %8 = tail call i32 @llvm.vector.reduce.add.v4i32(<4 x i32> %7)
  ret i32 %8
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.end.p0(i64 immarg, ptr nocapture) #1

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local i32 @packed_word(i32 noundef %0, i32 noundef %1) local_unnamed_addr #3 {
  %3 = and i32 %1, 1
  %4 = icmp eq i32 %3, 0
  %5 = and i32 %0, 255
  %6 = select i1 %4, i32 0, i32 %5
  %7 = and i32 %1, 2
  %8 = icmp eq i32 %7, 0
  br i1 %8, label %16, label %9

9:                                                ; preds = %2
  %10 = lshr i32 %0, 8
  %11 = and i32 %10, 255
  %12 = shl nuw nsw i32 %3, 3
  %13 = shl nuw nsw i32 %11, %12
  %14 = or i32 %13, %6
  %15 = add nuw nsw i32 %3, 1
  br label %16

16:                                               ; preds = %9, %2
  %17 = phi i32 [ %14, %9 ], [ %6, %2 ]
  %18 = phi i32 [ %15, %9 ], [ %3, %2 ]
  %19 = and i32 %1, 4
  %20 = icmp eq i32 %19, 0
  br i1 %20, label %28, label %21

21:                                               ; preds = %16
  %22 = lshr i32 %0, 16
  %23 = and i32 %22, 255
  %24 = shl nuw nsw i32 %18, 3
  %25 = shl nuw nsw i32 %23, %24
  %26 = or i32 %25, %17
  %27 = add nuw nsw i32 %18, 1
  br label %28

28:                                               ; preds = %21, %16
  %29 = phi i32 [ %26, %21 ], [ %17, %16 ]
  %30 = phi i32 [ %27, %21 ], [ %18, %16 ]
  %31 = and i32 %1, 8
  %32 = icmp eq i32 %31, 0
  %33 = lshr i32 %0, 24
  %34 = shl nuw nsw i32 %30, 3
  %35 = shl nuw i32 %33, %34
  %36 = select i1 %32, i32 0, i32 %35
  %37 = or i32 %29, %36
  ret i32 %37
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local i32 @expanded_word(i32 noundef %0, i32 noundef %1, i32 noundef %2) local_unnamed_addr #3 {
  %4 = and i32 %1, 1
  %5 = icmp eq i32 %4, 0
  %6 = select i1 %5, i32 %2, i32 %0
  %7 = and i32 %6, 255
  %8 = and i32 %1, 2
  %9 = icmp eq i32 %8, 0
  %10 = shl nuw nsw i32 %4, 3
  %11 = lshr i32 %0, %10
  %12 = lshr exact i32 %8, 1
  %13 = add nuw nsw i32 %4, %12
  %14 = select i1 %9, i32 %2, i32 %11
  %15 = shl i32 %14, 8
  %16 = and i32 %15, 65280
  %17 = or disjoint i32 %16, %7
  %18 = and i32 %1, 4
  %19 = icmp eq i32 %18, 0
  %20 = shl nuw nsw i32 %13, 3
  %21 = lshr i32 %0, %20
  %22 = lshr exact i32 %18, 2
  %23 = add nuw nsw i32 %13, %22
  %24 = select i1 %19, i32 %2, i32 %21
  %25 = shl i32 %24, 16
  %26 = and i32 %25, 16711680
  %27 = or disjoint i32 %26, %17
  %28 = and i32 %1, 8
  %29 = icmp eq i32 %28, 0
  %30 = shl nuw nsw i32 %23, 3
  %31 = lshr i32 %0, %30
  %32 = select i1 %29, i32 %2, i32 %31
  %33 = shl i32 %32, 24
  %34 = or disjoint i32 %33, %27
  ret i32 %34
}

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(argmem: read)
declare <4 x i32> @llvm.masked.load.v4i32.p0(ptr nocapture, i32 immarg, <4 x i1>, <4 x i32>) #4

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i32 @llvm.vector.reduce.add.v4i32(<4 x i32>) #5

attributes #0 = { nofree norecurse nosync nounwind memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+avx,+avx2,+cmov,+crc32,+cx8,+fxsr,+mmx,+popcnt,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+x87,+xsave" "tune-cpu"="generic" }
attributes #1 = { mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #2 = { nofree noinline norecurse nosync nounwind memory(argmem: read) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+avx,+avx2,+cmov,+crc32,+cx8,+fxsr,+mmx,+popcnt,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+x87,+xsave" "tune-cpu"="generic" }
attributes #3 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+avx,+avx2,+cmov,+crc32,+cx8,+fxsr,+mmx,+popcnt,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+x87,+xsave" "tune-cpu"="generic" }
attributes #4 = { nocallback nofree nosync nounwind willreturn memory(argmem: read) }
attributes #5 = { nocallback nofree nosync nounwind speculatable willreturn memory(none) }
attributes #6 = { nounwind }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"Apple clang version 17.0.0 (clang-1700.6.4.2)"}
!5 = !{!6, !6, i64 0}
!6 = !{!"int", !7, i64 0}
!7 = !{!"omnipotent char", !8, i64 0}
!8 = !{!"Simple C/C++ TBAA"}
