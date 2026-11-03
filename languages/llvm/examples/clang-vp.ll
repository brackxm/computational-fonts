; ModuleID = 'languages/llvm/examples/vp.c'
source_filename = "languages/llvm/examples/vp.c"
target datalayout = "e-m:o-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx15.0.0"

; Function Attrs: mustprogress nofree norecurse nosync nounwind ssp willreturn memory(none) uwtable(sync)
define i32 @dot(i32 noundef %0, i32 noundef %1, i32 noundef %2, i32 noundef %3, i32 noundef %4) local_unnamed_addr #0 {
  %6 = urem i32 %3, 5
  %7 = icmp eq i32 %6, 0
  br i1 %7, label %51, label %8

8:                                                ; preds = %5
  %9 = and i32 %2, 1
  %10 = icmp eq i32 %9, 0
  %11 = and i32 %0, 255
  %12 = and i32 %1, 255
  %13 = mul nuw nsw i32 %11, %12
  %14 = select i1 %10, i32 0, i32 %13
  %15 = add i32 %14, %4
  %16 = icmp eq i32 %6, 1
  br i1 %16, label %51, label %17

17:                                               ; preds = %8
  %18 = and i32 %2, 2
  %19 = icmp eq i32 %18, 0
  br i1 %19, label %27, label %20

20:                                               ; preds = %17
  %21 = lshr i32 %0, 8
  %22 = and i32 %21, 255
  %23 = lshr i32 %1, 8
  %24 = and i32 %23, 255
  %25 = mul nuw nsw i32 %22, %24
  %26 = add i32 %25, %15
  br label %27

27:                                               ; preds = %20, %17
  %28 = phi i32 [ %26, %20 ], [ %15, %17 ]
  %29 = icmp ugt i32 %6, 2
  br i1 %29, label %30, label %51

30:                                               ; preds = %27
  %31 = and i32 %2, 4
  %32 = icmp eq i32 %31, 0
  br i1 %32, label %40, label %33

33:                                               ; preds = %30
  %34 = lshr i32 %0, 16
  %35 = and i32 %34, 255
  %36 = lshr i32 %1, 16
  %37 = and i32 %36, 255
  %38 = mul nuw nsw i32 %35, %37
  %39 = add i32 %38, %28
  br label %40

40:                                               ; preds = %33, %30
  %41 = phi i32 [ %39, %33 ], [ %28, %30 ]
  %42 = icmp eq i32 %6, 3
  %43 = and i32 %2, 8
  %44 = icmp eq i32 %43, 0
  %45 = or i1 %42, %44
  br i1 %45, label %51, label %46

46:                                               ; preds = %40
  %47 = lshr i32 %0, 24
  %48 = lshr i32 %1, 24
  %49 = mul nuw nsw i32 %47, %48
  %50 = add i32 %49, %41
  br label %51

51:                                               ; preds = %5, %8, %27, %46, %40
  %52 = phi i32 [ %50, %46 ], [ %41, %40 ], [ %28, %27 ], [ %15, %8 ], [ %4, %5 ]
  ret i32 %52
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind ssp willreturn memory(none) uwtable(sync)
define i32 @divsum(i32 noundef %0, i32 noundef %1, i32 noundef %2, i32 noundef %3, i32 noundef %4) local_unnamed_addr #0 {
  %6 = urem i32 %3, 5
  %7 = icmp eq i32 %6, 0
  br i1 %7, label %59, label %8

8:                                                ; preds = %5
  %9 = and i32 %2, 1
  %10 = icmp eq i32 %9, 0
  br i1 %10, label %17, label %11

11:                                               ; preds = %8
  %12 = trunc i32 %0 to i8
  %13 = trunc i32 %1 to i8
  %14 = udiv i8 %12, %13
  %15 = zext i8 %14 to i32
  %16 = add i32 %15, %4
  br label %17

17:                                               ; preds = %8, %11
  %18 = phi i32 [ %16, %11 ], [ %4, %8 ]
  %19 = icmp eq i32 %6, 1
  br i1 %19, label %59, label %20

20:                                               ; preds = %17
  %21 = and i32 %2, 2
  %22 = icmp eq i32 %21, 0
  br i1 %22, label %31, label %23

23:                                               ; preds = %20
  %24 = lshr i32 %0, 8
  %25 = lshr i32 %1, 8
  %26 = trunc i32 %24 to i8
  %27 = trunc i32 %25 to i8
  %28 = udiv i8 %26, %27
  %29 = zext i8 %28 to i32
  %30 = add i32 %18, %29
  br label %31

31:                                               ; preds = %23, %20
  %32 = phi i32 [ %30, %23 ], [ %18, %20 ]
  %33 = icmp ugt i32 %6, 2
  br i1 %33, label %34, label %59

34:                                               ; preds = %31
  %35 = and i32 %2, 4
  %36 = icmp eq i32 %35, 0
  br i1 %36, label %45, label %37

37:                                               ; preds = %34
  %38 = lshr i32 %0, 16
  %39 = lshr i32 %1, 16
  %40 = trunc i32 %38 to i8
  %41 = trunc i32 %39 to i8
  %42 = udiv i8 %40, %41
  %43 = zext i8 %42 to i32
  %44 = add i32 %32, %43
  br label %45

45:                                               ; preds = %37, %34
  %46 = phi i32 [ %44, %37 ], [ %32, %34 ]
  %47 = icmp eq i32 %6, 3
  %48 = and i32 %2, 8
  %49 = icmp eq i32 %48, 0
  %50 = or i1 %47, %49
  br i1 %50, label %59, label %51

51:                                               ; preds = %45
  %52 = lshr i32 %0, 24
  %53 = lshr i32 %1, 24
  %54 = trunc nuw i32 %52 to i8
  %55 = trunc nuw i32 %53 to i8
  %56 = udiv i8 %54, %55
  %57 = zext i8 %56 to i32
  %58 = add i32 %46, %57
  br label %59

59:                                               ; preds = %5, %17, %31, %51, %45
  %60 = phi i32 [ %58, %51 ], [ %46, %45 ], [ %32, %31 ], [ %18, %17 ], [ %4, %5 ]
  ret i32 %60
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind ssp willreturn memory(none) uwtable(sync)
define i32 @choose(i32 noundef %0, i32 noundef %1, i32 noundef %2, i32 noundef %3) local_unnamed_addr #0 {
  %5 = urem i32 %3, 5
  %6 = icmp eq i32 %5, 0
  %7 = and i32 %2, 1
  %8 = icmp eq i32 %7, 0
  %9 = or i1 %6, %8
  %10 = select i1 %9, i32 %1, i32 %0
  %11 = icmp ult i32 %5, 2
  %12 = and i32 %2, 2
  %13 = icmp eq i32 %12, 0
  %14 = or i1 %11, %13
  %15 = select i1 %14, i32 %1, i32 %0
  %16 = icmp ult i32 %5, 3
  %17 = and i32 %2, 4
  %18 = icmp eq i32 %17, 0
  %19 = or i1 %16, %18
  %20 = select i1 %19, i32 %1, i32 %0
  %21 = icmp ult i32 %5, 4
  %22 = and i32 %2, 8
  %23 = icmp eq i32 %22, 0
  %24 = or i1 %21, %23
  %25 = select i1 %24, i32 %1, i32 %0
  %26 = and i32 %20, 16711680
  %27 = and i32 %15, 65280
  %28 = and i32 %10, 255
  %29 = or disjoint i32 %27, %28
  %30 = or disjoint i32 %26, %29
  %31 = and i32 %25, -16777216
  %32 = or disjoint i32 %31, %30
  ret i32 %32
}

attributes #0 = { mustprogress nofree norecurse nosync nounwind ssp willreturn memory(none) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }

!llvm.module.flags = !{!0, !1, !2, !3, !4}
!llvm.ident = !{!5}

!0 = !{i32 2, !"SDK Version", [2 x i32] [i32 26, i32 2]}
!1 = !{i32 1, !"wchar_size", i32 4}
!2 = !{i32 8, !"PIC Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 1}
!4 = !{i32 7, !"frame-pointer", i32 1}
!5 = !{!"Apple clang version 17.0.0 (clang-1700.6.4.2)"}
