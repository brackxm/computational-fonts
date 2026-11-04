; ModuleID = 'languages/llvm/examples/vp-strided.c'
source_filename = "languages/llvm/examples/vp-strided.c"
target datalayout = "e-m:o-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx15.0.0"

@callbacks = internal unnamed_addr constant [4 x ptr] [ptr @add3, ptr @mul5, ptr @xor7, ptr @sub2], align 8

; Function Attrs: mustprogress nofree norecurse nosync nounwind ssp willreturn memory(none) uwtable(sync)
define i32 @strided_sum(i64 noundef %0, i32 noundef %1, i32 noundef %2, i32 noundef %3) local_unnamed_addr #0 {
  %5 = urem i32 %3, 5
  %6 = and i32 %1, 1
  %7 = icmp eq i32 %6, 0
  %8 = icmp eq i32 %5, 0
  br i1 %8, label %47, label %9

9:                                                ; preds = %4
  %10 = and i32 %2, 1
  %11 = icmp eq i32 %10, 0
  %12 = select i1 %7, i64 0, i64 56
  %13 = lshr i64 %0, %12
  %14 = trunc i64 %13 to i32
  %15 = and i32 %14, 255
  %16 = select i1 %11, i32 0, i32 %15
  %17 = icmp eq i32 %5, 1
  br i1 %17, label %47, label %18

18:                                               ; preds = %9
  %19 = and i32 %2, 2
  %20 = icmp eq i32 %19, 0
  %21 = select i1 %7, i64 16, i64 40
  %22 = lshr i64 %0, %21
  %23 = trunc i64 %22 to i32
  %24 = and i32 %23, 255
  %25 = select i1 %20, i32 0, i32 %24
  %26 = add nuw nsw i32 %16, %25
  %27 = icmp ugt i32 %5, 2
  br i1 %27, label %28, label %47

28:                                               ; preds = %18
  %29 = and i32 %2, 4
  %30 = icmp eq i32 %29, 0
  %31 = select i1 %7, i64 32, i64 24
  %32 = lshr i64 %0, %31
  %33 = trunc i64 %32 to i32
  %34 = and i32 %33, 255
  %35 = select i1 %30, i32 0, i32 %34
  %36 = add nuw nsw i32 %26, %35
  %37 = icmp eq i32 %5, 3
  %38 = and i32 %2, 8
  %39 = icmp eq i32 %38, 0
  %40 = or i1 %37, %39
  br i1 %40, label %47, label %41

41:                                               ; preds = %28
  %42 = select i1 %7, i64 48, i64 8
  %43 = lshr i64 %0, %42
  %44 = trunc i64 %43 to i32
  %45 = and i32 %44, 255
  %46 = add nuw nsw i32 %45, %36
  br label %47

47:                                               ; preds = %4, %9, %18, %41, %28
  %48 = phi i32 [ %46, %41 ], [ %36, %28 ], [ %26, %18 ], [ %16, %9 ], [ 0, %4 ]
  ret i32 %48
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.start.p0(i64 immarg, ptr nocapture) #1

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.end.p0(i64 immarg, ptr nocapture) #1

; Function Attrs: mustprogress nofree norecurse nosync nounwind ssp willreturn memory(none) uwtable(sync)
define i32 @strided_store(i32 noundef %0, i32 noundef %1, i32 noundef %2, i32 noundef %3) local_unnamed_addr #0 {
  %5 = alloca [4 x i8], align 4
  call void @llvm.lifetime.start.p0(i64 4, ptr nonnull %5) #3
  store i32 0, ptr %5, align 4
  %6 = urem i32 %3, 5
  %7 = urem i32 %1, 3
  %8 = icmp eq i32 %7, 1
  %9 = icmp eq i32 %7, 2
  %10 = icmp eq i32 %6, 0
  br i1 %10, label %52, label %11

11:                                               ; preds = %4
  %12 = and i32 %2, 1
  %13 = icmp eq i32 %12, 0
  br i1 %13, label %19, label %14

14:                                               ; preds = %11
  %15 = zext i1 %9 to i64
  %16 = select i1 %8, i64 3, i64 %15
  %17 = trunc i32 %0 to i8
  %18 = getelementptr inbounds [4 x i8], ptr %5, i64 0, i64 %16
  store i8 %17, ptr %18, align 1, !tbaa !6
  br label %19

19:                                               ; preds = %11, %14
  %20 = icmp eq i32 %6, 1
  br i1 %20, label %52, label %21

21:                                               ; preds = %19
  %22 = and i32 %2, 2
  %23 = icmp eq i32 %22, 0
  br i1 %23, label %29, label %24

24:                                               ; preds = %21
  %25 = lshr i32 %0, 8
  %26 = trunc i32 %25 to i8
  %27 = select i1 %8, i64 2, i64 1
  %28 = getelementptr inbounds i8, ptr %5, i64 %27
  store i8 %26, ptr %28, align 1, !tbaa !6
  br label %29

29:                                               ; preds = %24, %21
  %30 = icmp ugt i32 %6, 2
  br i1 %30, label %31, label %52

31:                                               ; preds = %29
  %32 = and i32 %2, 4
  %33 = icmp eq i32 %32, 0
  br i1 %33, label %41, label %34

34:                                               ; preds = %31
  %35 = add nsw i32 %7, -1
  %36 = icmp ult i32 %35, 2
  %37 = lshr i32 %0, 16
  %38 = trunc i32 %37 to i8
  %39 = select i1 %36, i64 1, i64 2
  %40 = getelementptr inbounds i8, ptr %5, i64 %39
  store i8 %38, ptr %40, align 1, !tbaa !6
  br label %41

41:                                               ; preds = %34, %31
  %42 = icmp eq i32 %6, 3
  %43 = and i32 %2, 8
  %44 = icmp eq i32 %43, 0
  %45 = or i1 %42, %44
  br i1 %45, label %52, label %46

46:                                               ; preds = %41
  %47 = select i1 %9, i64 1, i64 3
  %48 = select i1 %8, i64 0, i64 %47
  %49 = lshr i32 %0, 24
  %50 = trunc nuw i32 %49 to i8
  %51 = getelementptr inbounds [4 x i8], ptr %5, i64 0, i64 %48
  store i8 %50, ptr %51, align 1, !tbaa !6
  br label %52

52:                                               ; preds = %4, %19, %29, %46, %41
  %53 = load i32, ptr %5, align 4
  call void @llvm.lifetime.end.p0(i64 4, ptr nonnull %5) #3
  ret i32 %53
}

; Function Attrs: nounwind ssp uwtable(sync)
define i32 @strided_call(i32 noundef %0, i32 noundef %1, i32 noundef %2) local_unnamed_addr #2 {
  %4 = and i32 %2, 3
  %5 = and i32 %1, 1
  %6 = icmp eq i32 %5, 0
  %7 = xor i32 %4, 3
  %8 = select i1 %6, i32 %4, i32 %7
  %9 = zext nneg i32 %8 to i64
  %10 = getelementptr inbounds [4 x ptr], ptr @callbacks, i64 0, i64 %9
  %11 = load ptr, ptr %10, align 8, !tbaa !9
  %12 = tail call i32 %11(i32 noundef %0) #3
  ret i32 %12
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind ssp willreturn memory(none) uwtable(sync)
define internal noundef i32 @add3(i32 noundef %0) #0 {
  %2 = add i32 %0, 3
  ret i32 %2
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind ssp willreturn memory(none) uwtable(sync)
define internal noundef i32 @mul5(i32 noundef %0) #0 {
  %2 = mul i32 %0, 5
  ret i32 %2
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind ssp willreturn memory(none) uwtable(sync)
define internal noundef i32 @xor7(i32 noundef %0) #0 {
  %2 = xor i32 %0, 7
  ret i32 %2
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind ssp willreturn memory(none) uwtable(sync)
define internal noundef i32 @sub2(i32 noundef %0) #0 {
  %2 = add i32 %0, -2
  ret i32 %2
}

attributes #0 = { mustprogress nofree norecurse nosync nounwind ssp willreturn memory(none) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #1 = { mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #2 = { nounwind ssp uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #3 = { nounwind }

!llvm.module.flags = !{!0, !1, !2, !3, !4}
!llvm.ident = !{!5}

!0 = !{i32 2, !"SDK Version", [2 x i32] [i32 26, i32 2]}
!1 = !{i32 1, !"wchar_size", i32 4}
!2 = !{i32 8, !"PIC Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 1}
!4 = !{i32 7, !"frame-pointer", i32 1}
!5 = !{!"Apple clang version 17.0.0 (clang-1700.6.4.2)"}
!6 = !{!7, !7, i64 0}
!7 = !{!"omnipotent char", !8, i64 0}
!8 = !{!"Simple C/C++ TBAA"}
!9 = !{!10, !10, i64 0}
!10 = !{!"any pointer", !7, i64 0}
