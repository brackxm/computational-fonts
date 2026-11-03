; ModuleID = 'languages/llvm/examples/vp-memory.c'
source_filename = "languages/llvm/examples/vp-memory.c"
target datalayout = "e-m:o-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx15.0.0"

@callbacks = internal unnamed_addr constant [4 x ptr] [ptr @add3, ptr @mul5, ptr @xor7, ptr @sub2], align 8

; Function Attrs: mustprogress nofree norecurse nosync nounwind ssp willreturn memory(none) uwtable(sync)
define i32 @tail_sum(i32 noundef %0, i32 noundef %1, i32 noundef %2) local_unnamed_addr #0 {
  %4 = urem i32 %2, 5
  %5 = icmp eq i32 %4, 0
  br i1 %5, label %34, label %6

6:                                                ; preds = %3
  %7 = and i32 %1, 1
  %8 = icmp eq i32 %7, 0
  %9 = and i32 %0, 255
  %10 = select i1 %8, i32 0, i32 %9
  %11 = icmp eq i32 %4, 1
  br i1 %11, label %34, label %12

12:                                               ; preds = %6
  %13 = and i32 %1, 2
  %14 = icmp eq i32 %13, 0
  %15 = lshr i32 %0, 8
  %16 = and i32 %15, 255
  %17 = select i1 %14, i32 0, i32 %16
  %18 = add nuw nsw i32 %10, %17
  %19 = icmp ugt i32 %4, 2
  br i1 %19, label %20, label %34

20:                                               ; preds = %12
  %21 = and i32 %1, 4
  %22 = icmp eq i32 %21, 0
  %23 = lshr i32 %0, 16
  %24 = and i32 %23, 255
  %25 = select i1 %22, i32 0, i32 %24
  %26 = add nuw nsw i32 %18, %25
  %27 = icmp eq i32 %4, 3
  %28 = and i32 %1, 8
  %29 = icmp eq i32 %28, 0
  %30 = or i1 %27, %29
  br i1 %30, label %34, label %31

31:                                               ; preds = %20
  %32 = lshr i32 %0, 24
  %33 = add nuw nsw i32 %32, %26
  br label %34

34:                                               ; preds = %3, %6, %12, %31, %20
  %35 = phi i32 [ %33, %31 ], [ %26, %20 ], [ %18, %12 ], [ %10, %6 ], [ 0, %3 ]
  ret i32 %35
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.start.p0(i64 immarg, ptr nocapture) #1

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.end.p0(i64 immarg, ptr nocapture) #1

; Function Attrs: mustprogress nofree norecurse nosync nounwind ssp willreturn memory(none) uwtable(sync)
define i32 @scatter_word(i32 noundef %0, i32 noundef %1, i32 noundef %2, i32 noundef %3) local_unnamed_addr #0 {
  %5 = alloca [4 x i8], align 4
  call void @llvm.lifetime.start.p0(i64 4, ptr nonnull %5) #3
  store i32 0, ptr %5, align 4
  %6 = urem i32 %3, 5
  %7 = icmp eq i32 %6, 0
  br i1 %7, label %52, label %8

8:                                                ; preds = %4
  %9 = and i32 %2, 1
  %10 = icmp eq i32 %9, 0
  br i1 %10, label %16, label %11

11:                                               ; preds = %8
  %12 = trunc i32 %0 to i8
  %13 = and i32 %1, 3
  %14 = zext nneg i32 %13 to i64
  %15 = getelementptr inbounds [4 x i8], ptr %5, i64 0, i64 %14
  store i8 %12, ptr %15, align 1, !tbaa !6
  br label %16

16:                                               ; preds = %8, %11
  %17 = icmp eq i32 %6, 1
  br i1 %17, label %52, label %18

18:                                               ; preds = %16
  %19 = and i32 %2, 2
  %20 = icmp eq i32 %19, 0
  br i1 %20, label %28, label %21

21:                                               ; preds = %18
  %22 = lshr i32 %0, 8
  %23 = trunc i32 %22 to i8
  %24 = lshr i32 %1, 8
  %25 = and i32 %24, 3
  %26 = zext nneg i32 %25 to i64
  %27 = getelementptr inbounds [4 x i8], ptr %5, i64 0, i64 %26
  store i8 %23, ptr %27, align 1, !tbaa !6
  br label %28

28:                                               ; preds = %21, %18
  %29 = icmp ugt i32 %6, 2
  br i1 %29, label %30, label %52

30:                                               ; preds = %28
  %31 = and i32 %2, 4
  %32 = icmp eq i32 %31, 0
  br i1 %32, label %40, label %33

33:                                               ; preds = %30
  %34 = lshr i32 %0, 16
  %35 = trunc i32 %34 to i8
  %36 = lshr i32 %1, 16
  %37 = and i32 %36, 3
  %38 = zext nneg i32 %37 to i64
  %39 = getelementptr inbounds [4 x i8], ptr %5, i64 0, i64 %38
  store i8 %35, ptr %39, align 1, !tbaa !6
  br label %40

40:                                               ; preds = %33, %30
  %41 = icmp eq i32 %6, 3
  %42 = and i32 %2, 8
  %43 = icmp eq i32 %42, 0
  %44 = or i1 %41, %43
  br i1 %44, label %52, label %45

45:                                               ; preds = %40
  %46 = lshr i32 %0, 24
  %47 = trunc nuw i32 %46 to i8
  %48 = lshr i32 %1, 24
  %49 = and i32 %48, 3
  %50 = zext nneg i32 %49 to i64
  %51 = getelementptr inbounds [4 x i8], ptr %5, i64 0, i64 %50
  store i8 %47, ptr %51, align 1, !tbaa !6
  br label %52

52:                                               ; preds = %4, %16, %28, %45, %40
  %53 = load i32, ptr %5, align 4
  call void @llvm.lifetime.end.p0(i64 4, ptr nonnull %5) #3
  ret i32 %53
}

; Function Attrs: nounwind ssp uwtable(sync)
define i32 @gathered_call(i32 noundef %0, i32 noundef %1, i32 noundef %2, i32 noundef %3, i32 noundef %4) local_unnamed_addr #2 {
  %6 = and i32 %4, 3
  %7 = urem i32 %3, 5
  %8 = icmp ult i32 %6, %7
  br i1 %8, label %9, label %21

9:                                                ; preds = %5
  %10 = shl nuw nsw i32 1, %6
  %11 = and i32 %10, %2
  %12 = icmp eq i32 %11, 0
  br i1 %12, label %21, label %13

13:                                               ; preds = %9
  %14 = shl nuw nsw i32 %6, 3
  %15 = lshr i32 %1, %14
  %16 = and i32 %15, 3
  %17 = zext nneg i32 %16 to i64
  %18 = getelementptr inbounds [4 x ptr], ptr @callbacks, i64 0, i64 %17
  %19 = load ptr, ptr %18, align 8, !tbaa !9
  %20 = tail call i32 %19(i32 noundef %0) #3
  br label %21

21:                                               ; preds = %5, %9, %13
  %22 = phi i32 [ %20, %13 ], [ 0, %9 ], [ 0, %5 ]
  ret i32 %22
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
