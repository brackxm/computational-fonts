; ModuleID = 'languages/llvm/examples/bytes.c'
source_filename = "languages/llvm/examples/bytes.c"
target datalayout = "e-m:o-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx15.0.0"

; Function Attrs: mustprogress nofree nosync nounwind ssp willreturn memory(none) uwtable(sync)
define range(i32 -1, 2) i32 @byte_order(i64 noundef %0, i64 noundef %1, i32 noundef %2) local_unnamed_addr #0 {
  %4 = alloca i64, align 8
  %5 = alloca i64, align 8
  store i64 %0, ptr %4, align 8, !tbaa !6
  store i64 %1, ptr %5, align 8, !tbaa !6
  %6 = urem i32 %2, 9
  %7 = zext nneg i32 %6 to i64
  %8 = call fastcc i32 @compare(ptr noundef nonnull %4, ptr noundef nonnull %5, i64 noundef %7)
  %9 = ashr i32 %8, 31
  %10 = icmp ne i32 %8, 0
  %11 = zext i1 %10 to i32
  %12 = or i32 %9, %11
  ret i32 %12
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.start.p0(i64 immarg, ptr nocapture) #1

; Function Attrs: mustprogress nofree noinline nounwind ssp willreturn memory(argmem: read) uwtable(sync)
define internal fastcc i32 @compare(ptr nocapture noundef readonly %0, ptr nocapture noundef readonly %1, i64 noundef %2) unnamed_addr #2 {
  %4 = tail call i32 @memcmp(ptr noundef %0, ptr noundef %1, i64 noundef %2)
  ret i32 %4
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.end.p0(i64 immarg, ptr nocapture) #1

; Function Attrs: mustprogress nofree nosync nounwind ssp willreturn memory(none) uwtable(sync)
define range(i32 0, 2) i32 @byte_equal(i64 noundef %0, i64 noundef %1, i32 noundef %2) local_unnamed_addr #0 {
  %4 = alloca i64, align 8
  %5 = alloca i64, align 8
  store i64 %0, ptr %4, align 8, !tbaa !6
  store i64 %1, ptr %5, align 8, !tbaa !6
  %6 = urem i32 %2, 9
  %7 = zext nneg i32 %6 to i64
  %8 = call fastcc i32 @compare(ptr noundef nonnull %4, ptr noundef nonnull %5, i64 noundef %7)
  %9 = icmp eq i32 %8, 0
  %10 = zext i1 %9 to i32
  ret i32 %10
}

; Function Attrs: mustprogress nofree nounwind ssp willreturn memory(read, inaccessiblemem: none) uwtable(sync)
define range(i32 0, 257) i32 @byte_find(i64 noundef %0, i32 noundef %1, i32 noundef %2) local_unnamed_addr #3 {
  %4 = alloca i64, align 8
  store i64 %0, ptr %4, align 8, !tbaa !6
  %5 = urem i32 %2, 9
  %6 = zext nneg i32 %5 to i64
  %7 = call fastcc ptr @find(ptr noundef nonnull %4, i32 noundef %1, i64 noundef %6)
  %8 = icmp eq ptr %7, null
  br i1 %8, label %12, label %9

9:                                                ; preds = %3
  %10 = load i8, ptr %7, align 1, !tbaa !10
  %11 = zext i8 %10 to i32
  br label %12

12:                                               ; preds = %3, %9
  %13 = phi i32 [ %11, %9 ], [ 256, %3 ]
  ret i32 %13
}

; Function Attrs: mustprogress nofree noinline nounwind ssp willreturn memory(argmem: read) uwtable(sync)
define internal fastcc ptr @find(ptr noundef readonly %0, i32 noundef %1, i64 noundef %2) unnamed_addr #2 {
  %4 = tail call ptr @memchr(ptr noundef %0, i32 noundef %1, i64 noundef %2) #5
  ret ptr %4
}

; Function Attrs: mustprogress nofree nosync nounwind ssp willreturn memory(none) uwtable(sync)
define i32 @byte_length(i64 noundef %0) local_unnamed_addr #0 {
  %2 = alloca [2 x i64], align 8
  call void @llvm.lifetime.start.p0(i64 16, ptr nonnull %2) #5
  store i64 %0, ptr %2, align 8, !tbaa !6
  %3 = getelementptr inbounds i8, ptr %2, i64 8
  store i64 0, ptr %3, align 8, !tbaa !6
  %4 = call fastcc i64 @length(ptr noundef nonnull %2)
  %5 = trunc i64 %4 to i32
  call void @llvm.lifetime.end.p0(i64 16, ptr nonnull %2) #5
  ret i32 %5
}

; Function Attrs: mustprogress nofree noinline nounwind ssp willreturn memory(argmem: read) uwtable(sync)
define internal fastcc i64 @length(ptr nocapture noundef readonly %0) unnamed_addr #2 {
  %2 = tail call i64 @strlen(ptr noundef nonnull dereferenceable(1) %0) #5
  ret i64 %2
}

; Function Attrs: mustprogress nofree nosync nounwind ssp willreturn memory(none) uwtable(sync)
define i32 @byte_bounded_length(i64 noundef %0, i32 noundef %1) local_unnamed_addr #0 {
  %3 = alloca [2 x i64], align 8
  call void @llvm.lifetime.start.p0(i64 16, ptr nonnull %3) #5
  store i64 %0, ptr %3, align 8, !tbaa !6
  %4 = getelementptr inbounds i8, ptr %3, i64 8
  store i64 0, ptr %4, align 8, !tbaa !6
  %5 = urem i32 %1, 10
  %6 = zext nneg i32 %5 to i64
  %7 = call fastcc i64 @bounded_length(ptr noundef nonnull %3, i64 noundef %6)
  %8 = trunc i64 %7 to i32
  call void @llvm.lifetime.end.p0(i64 16, ptr nonnull %3) #5
  ret i32 %8
}

; Function Attrs: mustprogress nofree noinline nounwind ssp willreturn memory(argmem: read) uwtable(sync)
define internal fastcc i64 @bounded_length(ptr nocapture noundef readonly %0, i64 noundef %1) unnamed_addr #2 {
  %3 = tail call i64 @strnlen(ptr noundef %0, i64 noundef %1)
  ret i64 %3
}

; Function Attrs: mustprogress nofree nosync nounwind ssp willreturn memory(none) uwtable(sync)
define range(i32 -1, 2) i32 @string_order(i64 noundef %0, i64 noundef %1) local_unnamed_addr #0 {
  %3 = alloca [2 x i64], align 8
  %4 = alloca [2 x i64], align 8
  call void @llvm.lifetime.start.p0(i64 16, ptr nonnull %3) #5
  store i64 %0, ptr %3, align 8, !tbaa !6
  %5 = getelementptr inbounds i8, ptr %3, i64 8
  store i64 0, ptr %5, align 8, !tbaa !6
  call void @llvm.lifetime.start.p0(i64 16, ptr nonnull %4) #5
  store i64 %1, ptr %4, align 8, !tbaa !6
  %6 = getelementptr inbounds i8, ptr %4, i64 8
  store i64 0, ptr %6, align 8, !tbaa !6
  %7 = call fastcc i32 @string_compare(ptr noundef nonnull %3, ptr noundef nonnull %4)
  %8 = ashr i32 %7, 31
  %9 = icmp ne i32 %7, 0
  %10 = zext i1 %9 to i32
  %11 = or i32 %8, %10
  call void @llvm.lifetime.end.p0(i64 16, ptr nonnull %4) #5
  call void @llvm.lifetime.end.p0(i64 16, ptr nonnull %3) #5
  ret i32 %11
}

; Function Attrs: mustprogress nofree noinline nounwind ssp willreturn memory(argmem: read) uwtable(sync)
define internal fastcc i32 @string_compare(ptr nocapture noundef readonly %0, ptr nocapture noundef readonly %1) unnamed_addr #2 {
  %3 = tail call i32 @strcmp(ptr noundef nonnull dereferenceable(1) %0, ptr noundef nonnull dereferenceable(1) %1) #5
  ret i32 %3
}

; Function Attrs: mustprogress nofree nosync nounwind ssp willreturn memory(none) uwtable(sync)
define range(i32 -1, 2) i32 @string_prefix_order(i64 noundef %0, i64 noundef %1, i32 noundef %2) local_unnamed_addr #0 {
  %4 = alloca [2 x i64], align 8
  %5 = alloca [2 x i64], align 8
  call void @llvm.lifetime.start.p0(i64 16, ptr nonnull %4) #5
  store i64 %0, ptr %4, align 8, !tbaa !6
  %6 = getelementptr inbounds i8, ptr %4, i64 8
  store i64 0, ptr %6, align 8, !tbaa !6
  call void @llvm.lifetime.start.p0(i64 16, ptr nonnull %5) #5
  store i64 %1, ptr %5, align 8, !tbaa !6
  %7 = getelementptr inbounds i8, ptr %5, i64 8
  store i64 0, ptr %7, align 8, !tbaa !6
  %8 = urem i32 %2, 10
  %9 = zext nneg i32 %8 to i64
  %10 = call fastcc i32 @bounded_compare(ptr noundef nonnull %4, ptr noundef nonnull %5, i64 noundef %9)
  %11 = ashr i32 %10, 31
  %12 = icmp ne i32 %10, 0
  %13 = zext i1 %12 to i32
  %14 = or i32 %11, %13
  call void @llvm.lifetime.end.p0(i64 16, ptr nonnull %5) #5
  call void @llvm.lifetime.end.p0(i64 16, ptr nonnull %4) #5
  ret i32 %14
}

; Function Attrs: mustprogress nofree noinline nounwind ssp willreturn memory(argmem: read) uwtable(sync)
define internal fastcc i32 @bounded_compare(ptr nocapture noundef readonly %0, ptr nocapture noundef readonly %1, i64 noundef %2) unnamed_addr #2 {
  %4 = tail call i32 @strncmp(ptr noundef %0, ptr noundef %1, i64 noundef %2) #5
  ret i32 %4
}

; Function Attrs: mustprogress nofree nounwind willreturn memory(argmem: read)
declare i32 @memcmp(ptr nocapture noundef, ptr nocapture noundef, i64 noundef) local_unnamed_addr #4

; Function Attrs: mustprogress nofree nounwind willreturn memory(argmem: read)
declare ptr @memchr(ptr noundef, i32 noundef, i64 noundef) local_unnamed_addr #4

; Function Attrs: mustprogress nofree nounwind willreturn memory(argmem: read)
declare i64 @strlen(ptr nocapture noundef) local_unnamed_addr #4

; Function Attrs: mustprogress nofree nounwind willreturn memory(argmem: read)
declare i64 @strnlen(ptr nocapture noundef, i64 noundef) local_unnamed_addr #4

; Function Attrs: mustprogress nofree nounwind willreturn memory(argmem: read)
declare i32 @strcmp(ptr nocapture noundef, ptr nocapture noundef) local_unnamed_addr #4

; Function Attrs: mustprogress nofree nounwind willreturn memory(argmem: read)
declare i32 @strncmp(ptr nocapture noundef, ptr nocapture noundef, i64 noundef) local_unnamed_addr #4

attributes #0 = { mustprogress nofree nosync nounwind ssp willreturn memory(none) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #1 = { mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #2 = { mustprogress nofree noinline nounwind ssp willreturn memory(argmem: read) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #3 = { mustprogress nofree nounwind ssp willreturn memory(read, inaccessiblemem: none) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #4 = { mustprogress nofree nounwind willreturn memory(argmem: read) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #5 = { nounwind }

!llvm.module.flags = !{!0, !1, !2, !3, !4}
!llvm.ident = !{!5}

!0 = !{i32 2, !"SDK Version", [2 x i32] [i32 26, i32 2]}
!1 = !{i32 1, !"wchar_size", i32 4}
!2 = !{i32 8, !"PIC Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 1}
!4 = !{i32 7, !"frame-pointer", i32 1}
!5 = !{!"Apple clang version 17.0.0 (clang-1700.6.4.2)"}
!6 = !{!7, !7, i64 0}
!7 = !{!"long long", !8, i64 0}
!8 = !{!"omnipotent char", !9, i64 0}
!9 = !{!"Simple C/C++ TBAA"}
!10 = !{!8, !8, i64 0}
