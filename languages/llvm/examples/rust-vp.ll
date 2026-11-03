; ModuleID = 'vp.826bb567af6f7d41-cgu.0'
source_filename = "vp.826bb567af6f7d41-cgu.0"
target datalayout = "e-m:o-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx11.0.0"

; Function Attrs: nofree norecurse nosync nounwind memory(inaccessiblemem: write)
define noundef i32 @rust_dot(i32 noundef %a, i32 noundef %b, i32 noundef %mask, i32 noundef %n, i32 noundef %0) unnamed_addr #0 personality ptr @rust_eh_personality {
bb9.i.i.i.lr.ph:
  %_19 = urem i32 %n, 5
  %_17.not = icmp eq i32 %_19, 0
  %1 = and i32 %mask, 1
  %2 = icmp eq i32 %1, 0
  %or.cond = or i1 %_17.not, %2
  %_25 = and i32 %a, 255
  %_26 = and i32 %b, 255
  %_24 = mul nuw nsw i32 %_26, %_25
  %_22 = add i32 %_24, %0
  %start1.sroa.0.1 = select i1 %or.cond, i32 %0, i32 %_22
  %iter.sroa.2.17.extract.shift = lshr i32 %a, 8
  %iter.sroa.9.41.extract.shift = lshr i32 %b, 8
  %_17.1 = icmp samesign ule i32 %_19, 1
  %3 = and i32 %mask, 2
  %4 = icmp eq i32 %3, 0
  %or.cond28 = or i1 %_17.1, %4
  %_25.1 = and i32 %iter.sroa.2.17.extract.shift, 255
  %_26.1 = and i32 %iter.sroa.9.41.extract.shift, 255
  %_24.1 = mul nuw nsw i32 %_26.1, %_25.1
  %_22.1 = add i32 %_24.1, %start1.sroa.0.1
  %start1.sroa.0.1.1 = select i1 %or.cond28, i32 %start1.sroa.0.1, i32 %_22.1
  %iter.sroa.2.18.extract.shift = lshr i32 %a, 16
  %iter.sroa.9.42.extract.shift = lshr i32 %b, 16
  %_17.2 = icmp samesign ule i32 %_19, 2
  %5 = and i32 %mask, 4
  %6 = icmp eq i32 %5, 0
  %or.cond30 = or i1 %_17.2, %6
  %_25.2 = and i32 %iter.sroa.2.18.extract.shift, 255
  %_26.2 = and i32 %iter.sroa.9.42.extract.shift, 255
  %_24.2 = mul nuw nsw i32 %_26.2, %_25.2
  %_22.2 = add i32 %_24.2, %start1.sroa.0.1.1
  %start1.sroa.0.1.2 = select i1 %or.cond30, i32 %start1.sroa.0.1.1, i32 %_22.2
  %iter.sroa.2.19.extract.shift = lshr i32 %a, 24
  %iter.sroa.9.43.extract.shift = lshr i32 %b, 24
  %_17.3 = icmp samesign ule i32 %_19, 3
  %7 = and i32 %mask, 8
  %8 = icmp eq i32 %7, 0
  %or.cond32 = or i1 %_17.3, %8
  %_24.3 = mul nuw nsw i32 %iter.sroa.9.43.extract.shift, %iter.sroa.2.19.extract.shift
  %_22.3 = add i32 %_24.3, %start1.sroa.0.1.2
  %start1.sroa.0.1.3 = select i1 %or.cond32, i32 %start1.sroa.0.1.2, i32 %_22.3
  ret i32 %start1.sroa.0.1.3
}

; Function Attrs: nofree norecurse nosync nounwind memory(inaccessiblemem: write)
define noundef i32 @rust_divsum(i32 noundef %a, i32 noundef %b, i32 noundef %mask, i32 noundef %n, i32 noundef %0) unnamed_addr #0 personality ptr @rust_eh_personality {
bb9.i.i.i.lr.ph:
  %_19 = urem i32 %n, 5
  %iter.sroa.2.16.extract.trunc = trunc i32 %a to i8
  %iter.sroa.9.40.extract.trunc = trunc i32 %b to i8
  %_17.not = icmp eq i32 %_19, 0
  %1 = and i32 %mask, 1
  %2 = icmp eq i32 %1, 0
  %or.cond = or i1 %_17.not, %2
  br i1 %or.cond, label %bb5.1, label %bb8

bb14:                                             ; preds = %bb5.3, %bb17.3, %bb8.3, %bb8.2, %bb8.1, %bb8
  %_0.sroa.0.0 = phi i32 [ 0, %bb8 ], [ 0, %bb8.1 ], [ 0, %bb8.2 ], [ 0, %bb8.3 ], [ %_24.3, %bb17.3 ], [ %start1.sroa.0.1.2, %bb5.3 ]
  ret i32 %_0.sroa.0.0

bb5.1:                                            ; preds = %bb17, %bb9.i.i.i.lr.ph
  %start1.sroa.0.1 = phi i32 [ %_24, %bb17 ], [ %0, %bb9.i.i.i.lr.ph ]
  %iter.sroa.2.17.extract.shift = lshr i32 %a, 8
  %iter.sroa.2.17.extract.trunc = trunc i32 %iter.sroa.2.17.extract.shift to i8
  %iter.sroa.9.41.extract.shift = lshr i32 %b, 8
  %iter.sroa.9.41.extract.trunc = trunc i32 %iter.sroa.9.41.extract.shift to i8
  %_17.1 = icmp samesign ule i32 %_19, 1
  %3 = and i32 %mask, 2
  %4 = icmp eq i32 %3, 0
  %or.cond30 = or i1 %_17.1, %4
  br i1 %or.cond30, label %bb5.2, label %bb8.1

bb8.1:                                            ; preds = %bb5.1
  %5 = icmp eq i8 %iter.sroa.9.41.extract.trunc, 0
  br i1 %5, label %bb14, label %bb17.1, !prof !2

bb17.1:                                           ; preds = %bb8.1
  %_29.1 = udiv i8 %iter.sroa.2.17.extract.trunc, %iter.sroa.9.41.extract.trunc
  %_26.1 = zext i8 %_29.1 to i32
  %_24.1 = add i32 %start1.sroa.0.1, %_26.1
  br label %bb5.2

bb5.2:                                            ; preds = %bb5.1, %bb17.1
  %start1.sroa.0.1.1 = phi i32 [ %_24.1, %bb17.1 ], [ %start1.sroa.0.1, %bb5.1 ]
  %iter.sroa.2.18.extract.shift = lshr i32 %a, 16
  %iter.sroa.2.18.extract.trunc = trunc i32 %iter.sroa.2.18.extract.shift to i8
  %iter.sroa.9.42.extract.shift = lshr i32 %b, 16
  %iter.sroa.9.42.extract.trunc = trunc i32 %iter.sroa.9.42.extract.shift to i8
  %_17.2 = icmp samesign ule i32 %_19, 2
  %6 = and i32 %mask, 4
  %7 = icmp eq i32 %6, 0
  %or.cond32 = or i1 %_17.2, %7
  br i1 %or.cond32, label %bb5.3, label %bb8.2

bb8.2:                                            ; preds = %bb5.2
  %8 = icmp eq i8 %iter.sroa.9.42.extract.trunc, 0
  br i1 %8, label %bb14, label %bb17.2, !prof !2

bb17.2:                                           ; preds = %bb8.2
  %_29.2 = udiv i8 %iter.sroa.2.18.extract.trunc, %iter.sroa.9.42.extract.trunc
  %_26.2 = zext i8 %_29.2 to i32
  %_24.2 = add i32 %start1.sroa.0.1.1, %_26.2
  br label %bb5.3

bb5.3:                                            ; preds = %bb5.2, %bb17.2
  %start1.sroa.0.1.2 = phi i32 [ %_24.2, %bb17.2 ], [ %start1.sroa.0.1.1, %bb5.2 ]
  %iter.sroa.2.19.extract.shift = lshr i32 %a, 24
  %iter.sroa.2.19.extract.trunc = trunc nuw i32 %iter.sroa.2.19.extract.shift to i8
  %iter.sroa.9.43.extract.shift = lshr i32 %b, 24
  %iter.sroa.9.43.extract.trunc = trunc nuw i32 %iter.sroa.9.43.extract.shift to i8
  %_17.3 = icmp samesign ule i32 %_19, 3
  %9 = and i32 %mask, 8
  %10 = icmp eq i32 %9, 0
  %or.cond34 = or i1 %_17.3, %10
  br i1 %or.cond34, label %bb14, label %bb8.3

bb8.3:                                            ; preds = %bb5.3
  %11 = icmp ult i32 %b, 16777216
  br i1 %11, label %bb14, label %bb17.3, !prof !2

bb17.3:                                           ; preds = %bb8.3
  %_29.3 = udiv i8 %iter.sroa.2.19.extract.trunc, %iter.sroa.9.43.extract.trunc
  %_26.3 = zext i8 %_29.3 to i32
  %_24.3 = add i32 %start1.sroa.0.1.2, %_26.3
  br label %bb14

bb8:                                              ; preds = %bb9.i.i.i.lr.ph
  %12 = icmp eq i8 %iter.sroa.9.40.extract.trunc, 0
  br i1 %12, label %bb14, label %bb17, !prof !2

bb17:                                             ; preds = %bb8
  %_29 = udiv i8 %iter.sroa.2.16.extract.trunc, %iter.sroa.9.40.extract.trunc
  %_26 = zext i8 %_29 to i32
  %_24 = add i32 %0, %_26
  br label %bb5.1
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef i32 @rust_choose(i32 noundef %a, i32 noundef %b, i32 noundef %mask, i32 noundef %n) unnamed_addr #1 {
start:
  %_10 = urem i32 %n, 5
  %_9.not = icmp eq i32 %_10, 0
  %0 = and i32 %mask, 1
  %1 = icmp eq i32 %0, 0
  %2 = or i1 %_9.not, %1
  %from.sroa.0.0 = select i1 %2, i32 %b, i32 %a
  %_14 = and i32 %from.sroa.0.0, 255
  %_9.1 = icmp samesign ugt i32 %_10, 1
  %3 = and i32 %mask, 2
  %4 = icmp eq i32 %3, 0
  %spec.select.1 = select i1 %4, i32 %b, i32 %a
  %from.sroa.0.0.1 = select i1 %_9.1, i32 %spec.select.1, i32 %b
  %_14.1 = and i32 %from.sroa.0.0.1, 65280
  %5 = or disjoint i32 %_14.1, %_14
  %_9.2 = icmp samesign ugt i32 %_10, 2
  %6 = and i32 %mask, 4
  %7 = icmp eq i32 %6, 0
  %spec.select.2 = select i1 %7, i32 %b, i32 %a
  %from.sroa.0.0.2 = select i1 %_9.2, i32 %spec.select.2, i32 %b
  %_14.2 = and i32 %from.sroa.0.0.2, 16711680
  %8 = or disjoint i32 %_14.2, %5
  %_9.3 = icmp samesign ugt i32 %_10, 3
  %9 = and i32 %mask, 8
  %10 = icmp eq i32 %9, 0
  %spec.select.3 = select i1 %10, i32 %b, i32 %a
  %from.sroa.0.0.3 = select i1 %_9.3, i32 %spec.select.3, i32 %b
  %_15.3 = and i32 %from.sroa.0.0.3, -16777216
  %11 = or disjoint i32 %_15.3, %8
  ret i32 %11
}

declare i32 @rust_eh_personality(...) unnamed_addr #2

attributes #0 = { nofree norecurse nosync nounwind memory(inaccessiblemem: write) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #1 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #2 = { "target-cpu"="apple-m1" }

!llvm.module.flags = !{!0}
!llvm.ident = !{!1}

!0 = !{i32 8, !"PIC Level", i32 2}
!1 = !{!"rustc version 1.90.0 (1159e78c4 2025-09-14)"}
!2 = !{!"branch_weights", !"expected", i32 1, i32 2000}
