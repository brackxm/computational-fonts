; ModuleID = 'languages/llvm/examples/indirect-vectors.c'
source_filename = "languages/llvm/examples/indirect-vectors.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

@callbacks = internal unnamed_addr constant [4 x ptr] [ptr @add3, ptr @mul5, ptr @xor7, ptr @sub2], align 16

; Function Attrs: nofree norecurse nosync nounwind memory(none) uwtable
define dso_local i32 @gather_sum(i32 noundef %0, i32 noundef %1, i32 noundef %2, i32 noundef %3, i32 noundef %4, i32 noundef %5) local_unnamed_addr #0 {
  %7 = alloca [4 x i32], align 16
  %8 = alloca [4 x i32], align 16
  call void @llvm.lifetime.start.p0(i64 16, ptr nonnull %7) #8
  store i32 %0, ptr %7, align 16, !tbaa !5
  %9 = getelementptr inbounds i8, ptr %7, i64 4
  store i32 %1, ptr %9, align 4, !tbaa !5
  %10 = getelementptr inbounds i8, ptr %7, i64 8
  store i32 %2, ptr %10, align 8, !tbaa !5
  %11 = getelementptr inbounds i8, ptr %7, i64 12
  store i32 %3, ptr %11, align 4, !tbaa !5
  call void @llvm.lifetime.start.p0(i64 16, ptr nonnull %8) #8
  %12 = lshr i32 %4, 8
  %13 = lshr i32 %4, 16
  %14 = lshr i32 %4, 24
  %15 = insertelement <4 x i32> poison, i32 %4, i64 0
  %16 = insertelement <4 x i32> %15, i32 %12, i64 1
  %17 = insertelement <4 x i32> %16, i32 %13, i64 2
  %18 = insertelement <4 x i32> %17, i32 %14, i64 3
  %19 = and <4 x i32> %18, <i32 3, i32 3, i32 3, i32 3>
  store <4 x i32> %19, ptr %8, align 16, !tbaa !5
  %20 = urem i32 %5, 5
  %21 = call fastcc i32 @helper(ptr noundef nonnull %7, ptr noundef nonnull %8, i32 noundef %20)
  call void @llvm.lifetime.end.p0(i64 16, ptr nonnull %8) #8
  call void @llvm.lifetime.end.p0(i64 16, ptr nonnull %7) #8
  ret i32 %21
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.start.p0(i64 immarg, ptr nocapture) #1

; Function Attrs: nofree noinline norecurse nosync nounwind memory(argmem: read) uwtable
define internal fastcc i32 @helper(ptr nocapture noundef readonly %0, ptr nocapture noundef readonly %1, i32 noundef %2) unnamed_addr #2 {
  %4 = zext i32 %2 to i64
  %5 = insertelement <4 x i64> poison, i64 %4, i64 0
  %6 = shufflevector <4 x i64> %5, <4 x i64> poison, <4 x i32> zeroinitializer
  %7 = icmp ugt <4 x i64> %6, <i64 0, i64 1, i64 2, i64 3>
  %8 = tail call <4 x i32> @llvm.masked.load.v4i32.p0(ptr %1, i32 4, <4 x i1> %7, <4 x i32> poison), !tbaa !5
  %9 = and <4 x i32> %8, <i32 3, i32 3, i32 3, i32 3>
  %10 = zext nneg <4 x i32> %9 to <4 x i64>
  %11 = getelementptr inbounds i32, ptr %0, <4 x i64> %10
  %12 = tail call <4 x i32> @llvm.masked.gather.v4i32.v4p0(<4 x ptr> %11, i32 4, <4 x i1> %7, <4 x i32> zeroinitializer), !tbaa !5
  %13 = tail call i32 @llvm.vector.reduce.add.v4i32(<4 x i32> %12)
  ret i32 %13
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.end.p0(i64 immarg, ptr nocapture) #1

; Function Attrs: nounwind uwtable
define dso_local i32 @gathered_call(i32 noundef %0, i32 noundef %1, i32 noundef %2, i32 noundef %3) local_unnamed_addr #3 {
  %5 = and i32 %3, 3
  %6 = shl nuw nsw i32 1, %5
  %7 = and i32 %6, %2
  %8 = icmp eq i32 %7, 0
  br i1 %8, label %17, label %9

9:                                                ; preds = %4
  %10 = shl nuw nsw i32 %5, 3
  %11 = lshr i32 %1, %10
  %12 = and i32 %11, 3
  %13 = zext nneg i32 %12 to i64
  %14 = getelementptr inbounds [4 x ptr], ptr @callbacks, i64 0, i64 %13
  %15 = load ptr, ptr %14, align 8, !tbaa !9
  %16 = tail call i32 %15(i32 noundef %0) #8
  br label %17

17:                                               ; preds = %4, %9
  %18 = phi i32 [ %16, %9 ], [ 0, %4 ]
  ret i32 %18
}

; Function Attrs: nounwind uwtable
define dso_local i32 @compressed_call(i32 noundef %0, i32 noundef %1, i32 noundef %2) local_unnamed_addr #3 {
  %4 = alloca [4 x ptr], align 16
  call void @llvm.lifetime.start.p0(i64 32, ptr nonnull %4) #8
  %5 = and i32 %1, 1
  %6 = icmp eq i32 %5, 0
  br i1 %6, label %8, label %7

7:                                                ; preds = %3
  store ptr @add3, ptr %4, align 16, !tbaa !9
  br label %8

8:                                                ; preds = %3, %7
  %9 = phi i32 [ 1, %7 ], [ 0, %3 ]
  %10 = and i32 %1, 2
  %11 = icmp eq i32 %10, 0
  br i1 %11, label %16, label %12

12:                                               ; preds = %8
  %13 = add nuw nsw i32 %9, 1
  %14 = zext nneg i32 %9 to i64
  %15 = getelementptr inbounds [4 x ptr], ptr %4, i64 0, i64 %14
  store ptr @mul5, ptr %15, align 8, !tbaa !9
  br label %16

16:                                               ; preds = %12, %8
  %17 = phi i32 [ %13, %12 ], [ %9, %8 ]
  %18 = and i32 %1, 4
  %19 = icmp eq i32 %18, 0
  br i1 %19, label %24, label %20

20:                                               ; preds = %16
  %21 = add nuw nsw i32 %17, 1
  %22 = zext nneg i32 %17 to i64
  %23 = getelementptr inbounds [4 x ptr], ptr %4, i64 0, i64 %22
  store ptr @xor7, ptr %23, align 8, !tbaa !9
  br label %24

24:                                               ; preds = %20, %16
  %25 = phi i32 [ %21, %20 ], [ %17, %16 ]
  %26 = and i32 %1, 8
  %27 = icmp eq i32 %26, 0
  br i1 %27, label %32, label %28

28:                                               ; preds = %24
  %29 = add nuw nsw i32 %25, 1
  %30 = zext nneg i32 %25 to i64
  %31 = getelementptr inbounds [4 x ptr], ptr %4, i64 0, i64 %30
  store ptr @sub2, ptr %31, align 8, !tbaa !9
  br label %32

32:                                               ; preds = %28, %24
  %33 = phi i32 [ %29, %28 ], [ %25, %24 ]
  %34 = and i32 %2, 3
  %35 = icmp ult i32 %34, %33
  br i1 %35, label %36, label %41

36:                                               ; preds = %32
  %37 = zext nneg i32 %34 to i64
  %38 = getelementptr inbounds [4 x ptr], ptr %4, i64 0, i64 %37
  %39 = load ptr, ptr %38, align 8, !tbaa !9
  %40 = tail call i32 %39(i32 noundef %0) #8
  br label %41

41:                                               ; preds = %32, %36
  %42 = phi i32 [ %40, %36 ], [ 0, %32 ]
  call void @llvm.lifetime.end.p0(i64 32, ptr nonnull %4) #8
  ret i32 %42
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define internal noundef i32 @add3(i32 noundef %0) #4 {
  %2 = add i32 %0, 3
  ret i32 %2
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define internal noundef i32 @mul5(i32 noundef %0) #4 {
  %2 = mul i32 %0, 5
  ret i32 %2
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define internal noundef i32 @xor7(i32 noundef %0) #4 {
  %2 = xor i32 %0, 7
  ret i32 %2
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define internal noundef i32 @sub2(i32 noundef %0) #4 {
  %2 = add i32 %0, -2
  ret i32 %2
}

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(argmem: read)
declare <4 x i32> @llvm.masked.load.v4i32.p0(ptr nocapture, i32 immarg, <4 x i1>, <4 x i32>) #5

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(read)
declare <4 x i32> @llvm.masked.gather.v4i32.v4p0(<4 x ptr>, i32 immarg, <4 x i1>, <4 x i32>) #6

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i32 @llvm.vector.reduce.add.v4i32(<4 x i32>) #7

attributes #0 = { nofree norecurse nosync nounwind memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="skylake" "target-features"="+adx,+aes,+avx,+avx2,+bmi,+bmi2,+clflushopt,+cmov,+crc32,+cx16,+cx8,+f16c,+fma,+fsgsbase,+fxsr,+invpcid,+lzcnt,+mmx,+movbe,+pclmul,+popcnt,+prfchw,+rdrnd,+rdseed,+sahf,+sgx,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+x87,+xsave,+xsavec,+xsaveopt,+xsaves" }
attributes #1 = { mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #2 = { nofree noinline norecurse nosync nounwind memory(argmem: read) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="skylake" "target-features"="+adx,+aes,+avx,+avx2,+bmi,+bmi2,+clflushopt,+cmov,+crc32,+cx16,+cx8,+f16c,+fma,+fsgsbase,+fxsr,+invpcid,+lzcnt,+mmx,+movbe,+pclmul,+popcnt,+prfchw,+rdrnd,+rdseed,+sahf,+sgx,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+x87,+xsave,+xsavec,+xsaveopt,+xsaves" }
attributes #3 = { nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="skylake" "target-features"="+adx,+aes,+avx,+avx2,+bmi,+bmi2,+clflushopt,+cmov,+crc32,+cx16,+cx8,+f16c,+fma,+fsgsbase,+fxsr,+invpcid,+lzcnt,+mmx,+movbe,+pclmul,+popcnt,+prfchw,+rdrnd,+rdseed,+sahf,+sgx,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+x87,+xsave,+xsavec,+xsaveopt,+xsaves" }
attributes #4 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="skylake" "target-features"="+adx,+aes,+avx,+avx2,+bmi,+bmi2,+clflushopt,+cmov,+crc32,+cx16,+cx8,+f16c,+fma,+fsgsbase,+fxsr,+invpcid,+lzcnt,+mmx,+movbe,+pclmul,+popcnt,+prfchw,+rdrnd,+rdseed,+sahf,+sgx,+sse,+sse2,+sse3,+sse4.1,+sse4.2,+ssse3,+x87,+xsave,+xsavec,+xsaveopt,+xsaves" }
attributes #5 = { nocallback nofree nosync nounwind willreturn memory(argmem: read) }
attributes #6 = { nocallback nofree nosync nounwind willreturn memory(read) }
attributes #7 = { nocallback nofree nosync nounwind speculatable willreturn memory(none) }
attributes #8 = { nounwind }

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
!9 = !{!10, !10, i64 0}
!10 = !{!"any pointer", !7, i64 0}
