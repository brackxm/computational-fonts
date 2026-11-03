; ModuleID = 'languages/llvm/examples/checks.c'
source_filename = "languages/llvm/examples/checks.c"
target datalayout = "e-m:o-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx15.0.0"

; Function Attrs: nounwind ssp uwtable(sync)
define noundef i32 @checked_sum(i32 noundef %0, i32 noundef %1) local_unnamed_addr #0 {
  %3 = tail call { i32, i1 } @llvm.sadd.with.overflow.i32(i32 %0, i32 %1), !nosanitize !6
  %4 = extractvalue { i32, i1 } %3, 1, !nosanitize !6
  br i1 %4, label %5, label %6, !nosanitize !6

5:                                                ; preds = %2
  tail call void @llvm.ubsantrap(i8 0) #10, !nosanitize !6
  unreachable, !nosanitize !6

6:                                                ; preds = %2
  %7 = extractvalue { i32, i1 } %3, 0, !nosanitize !6
  ret i32 %7
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare { i32, i1 } @llvm.sadd.with.overflow.i32(i32, i32) #1

; Function Attrs: cold noreturn nounwind
declare void @llvm.ubsantrap(i8 immarg) #2

; Function Attrs: nounwind ssp uwtable(sync)
define i32 @checked_shift(i32 noundef %0, i32 noundef %1) local_unnamed_addr #0 {
  %3 = icmp ult i32 %1, 32
  %4 = sub nuw nsw i32 31, %1
  %5 = lshr i32 %0, %4
  %6 = icmp eq i32 %5, 0
  %7 = select i1 %3, i1 %6, i1 false
  br i1 %7, label %9, label %8, !nosanitize !6

8:                                                ; preds = %2
  tail call void @llvm.ubsantrap(i8 20) #10, !nosanitize !6
  unreachable, !nosanitize !6

9:                                                ; preds = %2
  %10 = shl i32 %0, %1
  ret i32 %10
}

; Function Attrs: nounwind ssp uwtable(sync)
define noundef i32 @checked_divide(i32 noundef %0, i32 noundef %1) local_unnamed_addr #0 {
  %3 = icmp ne i32 %1, 0, !nosanitize !6
  %4 = icmp ne i32 %0, -2147483648, !nosanitize !6
  %5 = icmp ne i32 %1, -1, !nosanitize !6
  %6 = or i1 %4, %5, !nosanitize !6
  %7 = and i1 %3, %6, !nosanitize !6
  br i1 %7, label %9, label %8, !nosanitize !6

8:                                                ; preds = %2
  tail call void @llvm.ubsantrap(i8 3) #10, !nosanitize !6
  unreachable, !nosanitize !6

9:                                                ; preds = %2
  %10 = sdiv i32 %0, %1
  ret i32 %10
}

; Function Attrs: noinline nounwind ssp memory(inaccessiblemem: write) uwtable(sync)
define noundef i32 @guarded_mix(i32 noundef %0, i32 noundef %1) local_unnamed_addr #3 {
  %3 = icmp ugt i32 %0, %1
  br i1 %3, label %4, label %5

4:                                                ; preds = %2
  tail call void @llvm.trap()
  unreachable

5:                                                ; preds = %2
  %6 = mul i32 %0, 3
  %7 = add i32 %6, 7
  ret i32 %7
}

; Function Attrs: cold noreturn nounwind memory(inaccessiblemem: write)
declare void @llvm.trap() #4

; Function Attrs: mustprogress nofree noinline norecurse nosync nounwind ssp willreturn memory(none) uwtable(sync)
define noundef i32 @plain_mix(i32 noundef %0, i32 noundef %1) local_unnamed_addr #5 {
  %3 = add i32 %1, %0
  ret i32 %3
}

; Function Attrs: nounwind ssp uwtable(sync)
define i32 @checked_call(i32 noundef %0, i32 noundef %1, i32 noundef %2) local_unnamed_addr #0 {
  %4 = and i32 %0, 1
  %5 = icmp eq i32 %4, 0
  %6 = select i1 %5, ptr @plain_mix, ptr @guarded_mix
  %7 = tail call i32 %6(i32 noundef %1, i32 noundef %2) #11, !callees !7
  %8 = add i32 %7, 9
  ret i32 %8
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.start.p0(i64 immarg, ptr nocapture) #6

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.end.p0(i64 immarg, ptr nocapture) #6

; Function Attrs: mustprogress nofree norecurse nosync nounwind ssp willreturn memory(inaccessiblemem: readwrite) uwtable(sync)
define i32 @prefetched(i32 noundef %0, i32 noundef %1) local_unnamed_addr #7 {
  %3 = alloca [4 x i32], align 4
  call void @llvm.lifetime.start.p0(i64 16, ptr nonnull %3) #11
  store i32 %1, ptr %3, align 4, !tbaa !8
  %4 = getelementptr inbounds i8, ptr %3, i64 4
  %5 = add i32 %1, 3
  store i32 %5, ptr %4, align 4, !tbaa !8
  %6 = getelementptr inbounds i8, ptr %3, i64 8
  %7 = add i32 %1, 7
  store i32 %7, ptr %6, align 4, !tbaa !8
  %8 = getelementptr inbounds i8, ptr %3, i64 12
  %9 = add i32 %1, 11
  store i32 %9, ptr %8, align 4, !tbaa !8
  %10 = and i32 %0, 3
  %11 = zext nneg i32 %10 to i64
  %12 = getelementptr inbounds [4 x i32], ptr %3, i64 0, i64 %11
  call void @llvm.prefetch.p0(ptr nonnull %12, i32 0, i32 3, i32 1)
  %13 = load i32, ptr %12, align 4, !tbaa !8
  call void @llvm.lifetime.end.p0(i64 16, ptr nonnull %3) #11
  ret i32 %13
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite, inaccessiblemem: readwrite)
declare void @llvm.prefetch.p0(ptr nocapture readonly, i32 immarg, i32 immarg, i32 immarg) #8

; Function Attrs: nounwind ssp uwtable(sync)
define noundef i32 @abort_guard(i32 noundef %0, i32 noundef %1) local_unnamed_addr #0 {
  %3 = icmp ugt i32 %0, %1
  br i1 %3, label %4, label %5

4:                                                ; preds = %2
  tail call void @abort() #10
  unreachable

5:                                                ; preds = %2
  %6 = mul i32 %0, 3
  %7 = add i32 %6, %1
  ret i32 %7
}

; Function Attrs: noreturn nounwind
declare void @abort() local_unnamed_addr #9

attributes #0 = { nounwind ssp uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #1 = { mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none) }
attributes #2 = { cold noreturn nounwind }
attributes #3 = { noinline nounwind ssp memory(inaccessiblemem: write) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #4 = { cold noreturn nounwind memory(inaccessiblemem: write) }
attributes #5 = { mustprogress nofree noinline norecurse nosync nounwind ssp willreturn memory(none) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #6 = { mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #7 = { mustprogress nofree norecurse nosync nounwind ssp willreturn memory(inaccessiblemem: readwrite) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #8 = { mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite, inaccessiblemem: readwrite) }
attributes #9 = { noreturn nounwind "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #10 = { noreturn nounwind }
attributes #11 = { nounwind }

!llvm.module.flags = !{!0, !1, !2, !3, !4}
!llvm.ident = !{!5}

!0 = !{i32 2, !"SDK Version", [2 x i32] [i32 26, i32 2]}
!1 = !{i32 1, !"wchar_size", i32 4}
!2 = !{i32 8, !"PIC Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 1}
!4 = !{i32 7, !"frame-pointer", i32 1}
!5 = !{!"Apple clang version 17.0.0 (clang-1700.6.4.2)"}
!6 = !{}
!7 = !{ptr @guarded_mix, ptr @plain_mix}
!8 = !{!9, !9, i64 0}
!9 = !{!"int", !10, i64 0}
!10 = !{!"omnipotent char", !11, i64 0}
!11 = !{!"Simple C/C++ TBAA"}
