; ModuleID = 'languages/llvm/examples/vectors.c'
source_filename = "languages/llvm/examples/vectors.c"
target datalayout = "e-m:o-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx15.0.0"

; Function Attrs: mustprogress nofree norecurse nosync nounwind ssp willreturn memory(none) uwtable(sync)
define i32 @vector_mix(i32 noundef %0, i32 noundef %1, i32 noundef %2, i32 noundef %3, i32 noundef %4) local_unnamed_addr #0 {
  %6 = insertelement <4 x i32> poison, i32 %0, i64 0
  %7 = insertelement <4 x i32> %6, i32 %1, i64 1
  %8 = insertelement <4 x i32> %7, i32 %2, i64 2
  %9 = insertelement <4 x i32> %8, i32 %3, i64 3
  %10 = add <4 x i32> %9, <i32 3, i32 5, i32 7, i32 11>
  %11 = shufflevector <4 x i32> %9, <4 x i32> <i32 poison, i32 5, i32 poison, i32 poison>, <4 x i32> <i32 3, i32 0, i32 5, i32 2>
  %12 = xor <4 x i32> %10, %11
  %13 = and i32 %4, 3
  %14 = extractelement <4 x i32> %12, i32 %13
  ret i32 %14
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.start.p0(i64 immarg, ptr nocapture) #1

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.end.p0(i64 immarg, ptr nocapture) #1

; Function Attrs: mustprogress nofree norecurse nosync nounwind ssp willreturn memory(none) uwtable(sync)
define i32 @vector_reduce(i32 noundef %0, i32 noundef %1, i32 noundef %2, i32 noundef %3) local_unnamed_addr #0 {
  %5 = insertelement <4 x i32> poison, i32 %0, i64 0
  %6 = insertelement <4 x i32> %5, i32 %1, i64 1
  %7 = insertelement <4 x i32> %6, i32 %2, i64 2
  %8 = insertelement <4 x i32> %7, i32 %3, i64 3
  %9 = tail call i32 @llvm.vector.reduce.add.v4i32(<4 x i32> %8)
  ret i32 %9
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i32 @llvm.vector.reduce.add.v4i32(<4 x i32>) #2

; Function Attrs: nofree norecurse nosync nounwind ssp memory(none) uwtable(sync)
define i32 @vector_loop(i32 noundef %0, i32 noundef %1, i32 noundef %2, i32 noundef %3) local_unnamed_addr #3 {
  %5 = alloca [4 x i32], align 4
  %6 = alloca [4 x i32], align 16
  call void @llvm.lifetime.start.p0(i64 16, ptr nonnull %5) #4
  store i32 %0, ptr %5, align 4, !tbaa !6
  %7 = getelementptr inbounds i8, ptr %5, i64 4
  store i32 %1, ptr %7, align 4, !tbaa !6
  %8 = getelementptr inbounds i8, ptr %5, i64 8
  store i32 %2, ptr %8, align 4, !tbaa !6
  %9 = getelementptr inbounds i8, ptr %5, i64 12
  store i32 %3, ptr %9, align 4, !tbaa !6
  call void @llvm.lifetime.start.p0(i64 16, ptr nonnull %6) #4
  br label %13

10:                                               ; preds = %13
  %11 = load <4 x i32>, ptr %6, align 16, !tbaa !6
  %12 = tail call i32 @llvm.vector.reduce.add.v4i32(<4 x i32> %11)
  call void @llvm.lifetime.end.p0(i64 16, ptr nonnull %6) #4
  call void @llvm.lifetime.end.p0(i64 16, ptr nonnull %5) #4
  ret i32 %12

13:                                               ; preds = %4, %13
  %14 = phi i64 [ 0, %4 ], [ %17, %13 ]
  %15 = getelementptr inbounds [4 x i32], ptr %5, i64 0, i64 %14
  %16 = load i32, ptr %15, align 4, !tbaa !6
  %17 = add nuw nsw i64 %14, 1
  %18 = and i64 %17, 3
  %19 = getelementptr inbounds [4 x i32], ptr %5, i64 0, i64 %18
  %20 = load i32, ptr %19, align 4, !tbaa !6
  %21 = lshr i32 %20, 3
  %22 = xor i32 %21, %16
  %23 = getelementptr inbounds [4 x i32], ptr %6, i64 0, i64 %14
  store i32 %22, ptr %23, align 4, !tbaa !6
  %24 = icmp eq i64 %17, 4
  br i1 %24, label %10, label %13, !llvm.loop !10
}

attributes #0 = { mustprogress nofree norecurse nosync nounwind ssp willreturn memory(none) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #1 = { mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #2 = { mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none) }
attributes #3 = { nofree norecurse nosync nounwind ssp memory(none) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #4 = { nounwind }

!llvm.module.flags = !{!0, !1, !2, !3, !4}
!llvm.ident = !{!5}

!0 = !{i32 2, !"SDK Version", [2 x i32] [i32 26, i32 2]}
!1 = !{i32 1, !"wchar_size", i32 4}
!2 = !{i32 8, !"PIC Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 1}
!4 = !{i32 7, !"frame-pointer", i32 1}
!5 = !{!"Apple clang version 17.0.0 (clang-1700.6.4.2)"}
!6 = !{!7, !7, i64 0}
!7 = !{!"int", !8, i64 0}
!8 = !{!"omnipotent char", !9, i64 0}
!9 = !{!"Simple C/C++ TBAA"}
!10 = distinct !{!10, !11, !12, !13}
!11 = !{!"llvm.loop.mustprogress"}
!12 = !{!"llvm.loop.unroll.disable"}
!13 = !{!"llvm.loop.isvectorized", i32 1}
