; ModuleID = 'masked.eb65607330e94b7e-cgu.0'
source_filename = "masked.eb65607330e94b7e-cgu.0"
target datalayout = "e-m:o-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx11.0.0"

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef i32 @rust_packed_word(i32 noundef %word, i32 noundef %mask) unnamed_addr #0 {
start:
  %output = alloca [4 x i8], align 4
  %source.sroa.4.0.extract.shift = lshr i32 %word, 8
  %source.sroa.4.0.extract.trunc = trunc i32 %source.sroa.4.0.extract.shift to i8
  %source.sroa.5.0.extract.shift = lshr i32 %word, 16
  %source.sroa.5.0.extract.trunc = trunc i32 %source.sroa.5.0.extract.shift to i8
  %source.sroa.6.0.extract.shift = lshr i32 %word, 24
  %source.sroa.6.0.extract.trunc = trunc nuw i32 %source.sroa.6.0.extract.shift to i8
  call void @llvm.lifetime.start.p0(i64 4, ptr nonnull %output)
  store i32 0, ptr %output, align 4
  %0 = and i32 %mask, 1
  %1 = icmp eq i32 %0, 0
  br i1 %1, label %bb5, label %bb3

bb5:                                              ; preds = %start, %bb3
  %j.sroa.0.1.sroa.phi = phi ptr [ %output, %start ], [ %j.sroa.0.1.sroa.gep5, %bb3 ]
  %j.sroa.0.1 = phi i64 [ 0, %start ], [ 1, %bb3 ]
  %2 = and i32 %mask, 2
  %3 = icmp eq i32 %2, 0
  br i1 %3, label %bb5.1, label %bb3.1

bb3.1:                                            ; preds = %bb5
  store i8 %source.sroa.4.0.extract.trunc, ptr %j.sroa.0.1.sroa.phi, align 1
  %4 = add nuw nsw i64 %j.sroa.0.1, 1
  br label %bb5.1

bb5.1:                                            ; preds = %bb3.1, %bb5
  %j.sroa.0.1.1 = phi i64 [ %j.sroa.0.1, %bb5 ], [ %4, %bb3.1 ]
  %5 = and i32 %mask, 4
  %6 = icmp eq i32 %5, 0
  br i1 %6, label %bb5.2, label %bb3.2

bb3.2:                                            ; preds = %bb5.1
  %_20.2 = getelementptr inbounds nuw i8, ptr %output, i64 %j.sroa.0.1.1
  store i8 %source.sroa.5.0.extract.trunc, ptr %_20.2, align 1
  %7 = add nuw nsw i64 %j.sroa.0.1.1, 1
  br label %bb5.2

bb5.2:                                            ; preds = %bb3.2, %bb5.1
  %j.sroa.0.1.2 = phi i64 [ %j.sroa.0.1.1, %bb5.1 ], [ %7, %bb3.2 ]
  %8 = and i32 %mask, 8
  %9 = icmp eq i32 %8, 0
  br i1 %9, label %bb5.3, label %bb3.3

bb3.3:                                            ; preds = %bb5.2
  %_20.3 = getelementptr inbounds nuw i8, ptr %output, i64 %j.sroa.0.1.2
  store i8 %source.sroa.6.0.extract.trunc, ptr %_20.3, align 1
  br label %bb5.3

bb5.3:                                            ; preds = %bb3.3, %bb5.2
  %_15.sroa.0.0.copyload = load i32, ptr %output, align 4
  call void @llvm.lifetime.end.p0(i64 4, ptr nonnull %output)
  ret i32 %_15.sroa.0.0.copyload

bb3:                                              ; preds = %start
  %j.sroa.0.1.sroa.gep5 = getelementptr inbounds nuw i8, ptr %output, i64 1
  %source.sroa.0.0.extract.trunc = trunc i32 %word to i8
  store i8 %source.sroa.0.0.extract.trunc, ptr %output, align 4
  br label %bb5
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef i32 @rust_expanded_word(i32 noundef %word, i32 noundef %mask, i32 noundef %fallback) unnamed_addr #0 {
start:
  %source = alloca [4 x i8], align 4
  call void @llvm.lifetime.start.p0(i64 4, ptr nonnull %source)
  store i32 %word, ptr %source, align 4
  %_6 = trunc i32 %fallback to i8
  %0 = and i32 %mask, 1
  %j.sroa.0.1 = zext nneg i32 %0 to i64
  %1 = and i32 %mask, 2
  %2 = icmp eq i32 %1, 0
  br i1 %2, label %bb5.1, label %bb2.1

bb2.1:                                            ; preds = %start
  %j.sroa.0.1.sroa.phi.idx = zext nneg i32 %0 to i64
  %j.sroa.0.1.sroa.phi = getelementptr inbounds nuw i8, ptr %source, i64 %j.sroa.0.1.sroa.phi.idx
  %_12.1 = load i8, ptr %j.sroa.0.1.sroa.phi, align 1, !noundef !2
  %3 = add nuw nsw i64 %j.sroa.0.1, 1
  br label %bb5.1

bb5.1:                                            ; preds = %bb2.1, %start
  %output.sroa.5.0 = phi i8 [ %_6, %start ], [ %_12.1, %bb2.1 ]
  %j.sroa.0.1.1 = phi i64 [ %j.sroa.0.1, %start ], [ %3, %bb2.1 ]
  %4 = and i32 %mask, 4
  %5 = icmp eq i32 %4, 0
  br i1 %5, label %bb5.2, label %bb2.2

bb2.2:                                            ; preds = %bb5.1
  %_22.2 = getelementptr inbounds nuw i8, ptr %source, i64 %j.sroa.0.1.1
  %_12.2 = load i8, ptr %_22.2, align 1, !noundef !2
  %6 = add nuw nsw i64 %j.sroa.0.1.1, 1
  br label %bb5.2

bb5.2:                                            ; preds = %bb2.2, %bb5.1
  %output.sroa.6.0 = phi i8 [ %_6, %bb5.1 ], [ %_12.2, %bb2.2 ]
  %j.sroa.0.1.2 = phi i64 [ %j.sroa.0.1.1, %bb5.1 ], [ %6, %bb2.2 ]
  %7 = and i32 %mask, 8
  %8 = icmp eq i32 %7, 0
  br i1 %8, label %bb5.3, label %bb2.3

bb2.3:                                            ; preds = %bb5.2
  %_22.3 = getelementptr inbounds nuw i8, ptr %source, i64 %j.sroa.0.1.2
  %_12.3 = load i8, ptr %_22.3, align 1, !noundef !2
  br label %bb5.3

bb5.3:                                            ; preds = %bb2.3, %bb5.2
  %output.sroa.7.0 = phi i8 [ %_6, %bb5.2 ], [ %_12.3, %bb2.3 ]
  %.not.not = icmp eq i32 %0, 0
  %output.sroa.0.0 = select i1 %.not.not, i32 %fallback, i32 %word
  %output.sroa.7.0.insert.ext = zext i8 %output.sroa.7.0 to i32
  %output.sroa.7.0.insert.shift = shl nuw i32 %output.sroa.7.0.insert.ext, 24
  %output.sroa.6.0.insert.ext = zext i8 %output.sroa.6.0 to i32
  %output.sroa.6.0.insert.shift = shl nuw nsw i32 %output.sroa.6.0.insert.ext, 16
  %output.sroa.6.0.insert.insert = or disjoint i32 %output.sroa.7.0.insert.shift, %output.sroa.6.0.insert.shift
  %output.sroa.5.0.insert.ext = zext i8 %output.sroa.5.0 to i32
  %output.sroa.5.0.insert.shift = shl nuw nsw i32 %output.sroa.5.0.insert.ext, 8
  %output.sroa.5.0.insert.insert = or disjoint i32 %output.sroa.6.0.insert.insert, %output.sroa.5.0.insert.shift
  %output.sroa.0.0.insert.ext = and i32 %output.sroa.0.0, 255
  %output.sroa.0.0.insert.insert = or disjoint i32 %output.sroa.5.0.insert.insert, %output.sroa.0.0.insert.ext
  call void @llvm.lifetime.end.p0(i64 4, ptr nonnull %source)
  ret i32 %output.sroa.0.0.insert.insert
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.start.p0(i64 immarg, ptr nocapture) #1

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.end.p0(i64 immarg, ptr nocapture) #1

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #1 = { mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }

!llvm.module.flags = !{!0}
!llvm.ident = !{!1}

!0 = !{i32 8, !"PIC Level", i32 2}
!1 = !{!"rustc version 1.90.0 (1159e78c4 2025-09-14)"}
!2 = !{}
