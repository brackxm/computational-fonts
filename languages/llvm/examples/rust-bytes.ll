; ModuleID = 'bytes.d82bdce6bd181557-cgu.0'
source_filename = "bytes.d82bdce6bd181557-cgu.0"
target datalayout = "e-m:o-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx11.0.0"

; bytes::equal
; Function Attrs: mustprogress nofree noinline nounwind willreturn memory(argmem: read)
define internal fastcc noundef zeroext i1 @_ZN5bytes5equal17h3c8673f6aaec9202E(ptr noalias nocapture noundef nonnull readonly align 1 %a.0, i64 noundef range(i64 0, 9) %a.1, ptr noalias nocapture noundef nonnull readonly align 1 %b.0, i64 noundef range(i64 0, 9) %b.1) unnamed_addr #0 {
start:
  %_3.not.i = icmp eq i64 %a.1, %b.1
  br i1 %_3.not.i, label %bb2.i, label %"_ZN73_$LT$$u5b$A$u5d$$u20$as$u20$core..slice..cmp..SlicePartialEq$LT$B$GT$$GT$5equal17h3e011fafea660c77E.exit"

bb2.i:                                            ; preds = %start
  %0 = tail call i32 @memcmp(ptr nonnull readonly align 1 %a.0, ptr nonnull readonly align 1 %b.0, i64 range(i64 0, 9) %a.1), !alias.scope !2
  %1 = icmp eq i32 %0, 0
  br label %"_ZN73_$LT$$u5b$A$u5d$$u20$as$u20$core..slice..cmp..SlicePartialEq$LT$B$GT$$GT$5equal17h3e011fafea660c77E.exit"

"_ZN73_$LT$$u5b$A$u5d$$u20$as$u20$core..slice..cmp..SlicePartialEq$LT$B$GT$$GT$5equal17h3e011fafea660c77E.exit": ; preds = %start, %bb2.i
  %_0.sroa.0.0.off0.i = phi i1 [ %1, %bb2.i ], [ false, %start ]
  ret i1 %_0.sroa.0.0.off0.i
}

; bytes::order
; Function Attrs: mustprogress nofree noinline nounwind willreturn memory(argmem: read)
define internal fastcc noundef range(i32 -128, 128) i32 @_ZN5bytes5order17hfc2e95dc395e9f51E(ptr noalias nocapture noundef nonnull readonly align 1 %a.0, i64 noundef range(i64 0, 9) %a.1, ptr noalias nocapture noundef nonnull readonly align 1 %b.0, i64 noundef range(i64 0, 9) %b.1) unnamed_addr #0 {
start:
  %a.1.b.1 = tail call i64 @llvm.umin.i64(i64 %a.1, i64 %b.1)
  %_5 = sub nsw i64 %a.1, %b.1
  %0 = tail call i32 @memcmp(ptr nonnull %a.0, ptr nonnull %b.0, i64 %a.1.b.1)
  %1 = sext i32 %0 to i64
  %2 = icmp eq i32 %0, 0
  %spec.store.select = select i1 %2, i64 %_5, i64 %1
  %_3 = tail call i8 @llvm.scmp.i8.i64(i64 %spec.store.select, i64 0)
  %_0 = sext i8 %_3 to i32
  ret i32 %_0
}

; Function Attrs: mustprogress nofree nosync nounwind willreturn memory(none)
define noundef range(i32 0, 2) i32 @rust_byte_equal(i64 noundef %a, i64 noundef %b, i32 noundef %n) unnamed_addr #1 {
start:
  %_12 = alloca [8 x i8], align 8
  %_9 = alloca [8 x i8], align 8
  %_5 = urem i32 %n, 9
  %n1 = zext nneg i32 %_5 to i64
  call void @llvm.lifetime.start.p0(i64 8, ptr nonnull %_9)
  store i64 %a, ptr %_9, align 8
  call void @llvm.lifetime.start.p0(i64 8, ptr nonnull %_12)
  store i64 %b, ptr %_12, align 8
; call bytes::equal
  %_6 = call fastcc noundef zeroext i1 @_ZN5bytes5equal17h3c8673f6aaec9202E(ptr noalias noundef nonnull readonly align 1 %_9, i64 noundef %n1, ptr noalias noundef nonnull readonly align 1 %_12, i64 noundef %n1) #8
  %_0 = zext i1 %_6 to i32
  call void @llvm.lifetime.end.p0(i64 8, ptr nonnull %_12)
  call void @llvm.lifetime.end.p0(i64 8, ptr nonnull %_9)
  ret i32 %_0
}

; Function Attrs: mustprogress nofree nosync nounwind willreturn memory(none)
define noundef range(i32 -128, 128) i32 @rust_byte_order(i64 noundef %a, i64 noundef %b, i32 noundef %n) unnamed_addr #1 {
start:
  %_11 = alloca [8 x i8], align 8
  %_8 = alloca [8 x i8], align 8
  %_5 = urem i32 %n, 9
  %n1 = zext nneg i32 %_5 to i64
  call void @llvm.lifetime.start.p0(i64 8, ptr nonnull %_8)
  store i64 %a, ptr %_8, align 8
  call void @llvm.lifetime.start.p0(i64 8, ptr nonnull %_11)
  store i64 %b, ptr %_11, align 8
; call bytes::order
  %_0 = call fastcc noundef i32 @_ZN5bytes5order17hfc2e95dc395e9f51E(ptr noalias noundef nonnull readonly align 1 %_8, i64 noundef %n1, ptr noalias noundef nonnull readonly align 1 %_11, i64 noundef %n1) #8
  call void @llvm.lifetime.end.p0(i64 8, ptr nonnull %_11)
  call void @llvm.lifetime.end.p0(i64 8, ptr nonnull %_8)
  ret i32 %_0
}

; Function Attrs: nofree norecurse nosync nounwind memory(none)
define noundef range(i32 0, 257) i32 @rust_byte_find(i64 noundef %word, i32 noundef %needle, i32 noundef %n) unnamed_addr #2 {
start:
  %bytes = alloca [8 x i8], align 8
  call void @llvm.lifetime.start.p0(i64 8, ptr nonnull %bytes)
  store i64 %word, ptr %bytes, align 8
  %_8 = urem i32 %n, 9
  %_65.not = icmp eq i32 %_8, 0
  br i1 %_65.not, label %bb8, label %bb3.lr.ph

bb3.lr.ph:                                        ; preds = %start
  %_14 = trunc i32 %needle to i8
  %wide.trip.count = zext nneg i32 %_8 to i64
  br label %bb3

bb1:                                              ; preds = %bb3
  %indvars.iv.next = add nuw nsw i64 %indvars.iv, 1
  %exitcond.not = icmp eq i64 %indvars.iv.next, %wide.trip.count
  br i1 %exitcond.not, label %bb8, label %bb3

bb8:                                              ; preds = %bb1, %start, %bb5
  %_0.sroa.0.0 = phi i32 [ %1, %bb5 ], [ 256, %start ], [ 256, %bb1 ]
  call void @llvm.lifetime.end.p0(i64 8, ptr nonnull %bytes)
  ret i32 %_0.sroa.0.0

bb3:                                              ; preds = %bb3.lr.ph, %bb1
  %indvars.iv = phi i64 [ 0, %bb3.lr.ph ], [ %indvars.iv.next, %bb1 ]
  %0 = getelementptr inbounds nuw i8, ptr %bytes, i64 %indvars.iv
  %_10 = load i8, ptr %0, align 1, !noundef !6
  %_9 = icmp eq i8 %_10, %_14
  br i1 %_9, label %bb5, label %bb1

bb5:                                              ; preds = %bb3
  %1 = and i32 %needle, 255
  br label %bb8
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef range(i32 0, 9) i32 @rust_byte_length(i64 noundef %word) unnamed_addr #3 {
start:
  %0 = and i64 %word, 255
  %1 = icmp eq i64 %0, 0
  br i1 %1, label %bb5, label %bb1.1

bb1.1:                                            ; preds = %start
  %2 = and i64 %word, 65280
  %3 = icmp eq i64 %2, 0
  br i1 %3, label %bb5, label %bb1.2

bb1.2:                                            ; preds = %bb1.1
  %4 = and i64 %word, 16711680
  %5 = icmp eq i64 %4, 0
  br i1 %5, label %bb5, label %bb1.3

bb1.3:                                            ; preds = %bb1.2
  %6 = and i64 %word, 4278190080
  %7 = icmp eq i64 %6, 0
  br i1 %7, label %bb5, label %bb1.4

bb1.4:                                            ; preds = %bb1.3
  %8 = and i64 %word, 1095216660480
  %9 = icmp eq i64 %8, 0
  br i1 %9, label %bb5, label %bb1.5

bb1.5:                                            ; preds = %bb1.4
  %10 = and i64 %word, 280375465082880
  %11 = icmp eq i64 %10, 0
  br i1 %11, label %bb5, label %bb1.6

bb1.6:                                            ; preds = %bb1.5
  %12 = and i64 %word, 71776119061217280
  %13 = icmp eq i64 %12, 0
  br i1 %13, label %bb5, label %bb1.7

bb1.7:                                            ; preds = %bb1.6
  %14 = icmp ult i64 %word, 72057594037927936
  %spec.select = select i1 %14, i32 7, i32 8
  br label %bb5

bb5:                                              ; preds = %bb1.7, %start, %bb1.1, %bb1.2, %bb1.3, %bb1.4, %bb1.5, %bb1.6
  %_0.sroa.0.0 = phi i32 [ 0, %start ], [ 1, %bb1.1 ], [ 2, %bb1.2 ], [ 3, %bb1.3 ], [ 4, %bb1.4 ], [ 5, %bb1.5 ], [ 6, %bb1.6 ], [ %spec.select, %bb1.7 ]
  ret i32 %_0.sroa.0.0
}

; Function Attrs: nofree norecurse nosync nounwind memory(none)
define noundef i32 @rust_byte_bounded_length(i64 noundef %word, i32 noundef %n) unnamed_addr #2 {
start:
  %bytes = alloca [8 x i8], align 8
  call void @llvm.lifetime.start.p0(i64 8, ptr nonnull %bytes)
  store i64 %word, ptr %bytes, align 8
  %_9 = urem i32 %n, 10
  %or.cond8.not = icmp eq i32 %_9, 0
  br i1 %or.cond8.not, label %bb10, label %bb4.preheader

bb4.preheader:                                    ; preds = %start
  %invariant.umin = tail call i32 @llvm.umin.i32(i32 %_9, i32 8)
  %wide.trip.count = zext nneg i32 %invariant.umin to i64
  br label %bb4

bb10:                                             ; preds = %bb6, %start, %bb5
  %i.sroa.0.07 = phi i32 [ %2, %bb5 ], [ 0, %start ], [ %invariant.umin, %bb6 ]
  call void @llvm.lifetime.end.p0(i64 8, ptr nonnull %bytes)
  ret i32 %i.sroa.0.07

bb4:                                              ; preds = %bb4.preheader, %bb6
  %indvars.iv = phi i64 [ 0, %bb4.preheader ], [ %indvars.iv.next, %bb6 ]
  %0 = getelementptr inbounds nuw i8, ptr %bytes, i64 %indvars.iv
  %_10 = load i8, ptr %0, align 1, !noundef !6
  %1 = icmp eq i8 %_10, 0
  br i1 %1, label %bb5, label %bb6

bb5:                                              ; preds = %bb4
  %2 = trunc nuw nsw i64 %indvars.iv to i32
  br label %bb10

bb6:                                              ; preds = %bb4
  %indvars.iv.next = add nuw nsw i64 %indvars.iv, 1
  %exitcond.not = icmp eq i64 %indvars.iv.next, %wide.trip.count
  br i1 %exitcond.not, label %bb10, label %bb4
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.start.p0(i64 immarg, ptr nocapture) #4

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.end.p0(i64 immarg, ptr nocapture) #4

; Function Attrs: mustprogress nofree nounwind willreturn memory(argmem: read)
declare i32 @memcmp(ptr nocapture, ptr nocapture, i64) local_unnamed_addr #5

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i8 @llvm.scmp.i8.i64(i64, i64) #6

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i64 @llvm.umin.i64(i64, i64) #7

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i32 @llvm.umin.i32(i32, i32) #7

attributes #0 = { mustprogress nofree noinline nounwind willreturn memory(argmem: read) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #1 = { mustprogress nofree nosync nounwind willreturn memory(none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #2 = { nofree norecurse nosync nounwind memory(none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #3 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #4 = { mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #5 = { mustprogress nofree nounwind willreturn memory(argmem: read) }
attributes #6 = { mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none) }
attributes #7 = { nocallback nofree nosync nounwind speculatable willreturn memory(none) }
attributes #8 = { nounwind }

!llvm.module.flags = !{!0}
!llvm.ident = !{!1}

!0 = !{i32 8, !"PIC Level", i32 2}
!1 = !{!"rustc version 1.90.0 (1159e78c4 2025-09-14)"}
!2 = !{!3, !5}
!3 = distinct !{!3, !4, !"_ZN73_$LT$$u5b$A$u5d$$u20$as$u20$core..slice..cmp..SlicePartialEq$LT$B$GT$$GT$5equal17h3e011fafea660c77E: %self.0"}
!4 = distinct !{!4, !"_ZN73_$LT$$u5b$A$u5d$$u20$as$u20$core..slice..cmp..SlicePartialEq$LT$B$GT$$GT$5equal17h3e011fafea660c77E"}
!5 = distinct !{!5, !4, !"_ZN73_$LT$$u5b$A$u5d$$u20$as$u20$core..slice..cmp..SlicePartialEq$LT$B$GT$$GT$5equal17h3e011fafea660c77E: %other.0"}
!6 = !{}
