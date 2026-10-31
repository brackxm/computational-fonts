; ModuleID = 'wide.3ae6af0a259cd6d7-cgu.0'
source_filename = "wide.3ae6af0a259cd6d7-cgu.0"
target datalayout = "e-m:o-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx11.0.0"

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef i128 @rust_wide_add(i128 noundef %a, i128 noundef %b) unnamed_addr #0 {
start:
  %_0.i = add i128 %b, %a
  ret i128 %_0.i
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef i128 @rust_wide_rotate(i128 noundef %value, i32 noundef %count) unnamed_addr #0 {
start:
  %0 = zext i32 %count to i128
  %1 = tail call noundef i128 @llvm.fshl.i128(i128 %value, i128 %value, i128 %0)
  ret i128 %1
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef i128 @rust_wide_saturate(i128 noundef %a, i128 noundef %b) unnamed_addr #0 {
start:
  %0 = tail call noundef i128 @llvm.uadd.sat.i128(i128 %a, i128 %b)
  ret i128 %0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define [2 x i64] @reference_add(i64 noundef %alo, i64 noundef %ahi, i64 noundef %blo, i64 noundef %bhi) unnamed_addr #0 {
start:
  %_4.i = zext i64 %ahi to i128
  %_3.i = shl nuw i128 %_4.i, 64
  %_5.i = zext i64 %alo to i128
  %_5.i3 = zext i64 %blo to i128
  %_0.i4 = or disjoint i128 %_3.i, %_5.i
  %_0.i = add i128 %_0.i4, %_5.i3
  %_2.i = trunc i128 %_0.i to i64
  %0 = lshr i128 %_0.i, 64
  %.tr = trunc nuw i128 %0 to i64
  %.narrow = add i64 %bhi, %.tr
  %.fca.0.insert = insertvalue [2 x i64] poison, i64 %_2.i, 0
  %.fca.1.insert = insertvalue [2 x i64] %.fca.0.insert, i64 %.narrow, 1
  ret [2 x i64] %.fca.1.insert
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define [2 x i64] @reference_rotate(i64 noundef %lo, i64 noundef %hi, i32 noundef %count) unnamed_addr #0 {
start:
  %_4.i = zext i64 %hi to i128
  %_3.i = shl nuw i128 %_4.i, 64
  %_5.i = zext i64 %lo to i128
  %_0.i = or disjoint i128 %_3.i, %_5.i
  %0 = zext i32 %count to i128
  %1 = tail call noundef i128 @llvm.fshl.i128(i128 %_0.i, i128 %_0.i, i128 %0)
  %_2.i = trunc i128 %1 to i64
  %_4.i1 = lshr i128 %1, 64
  %_3.i2 = trunc nuw i128 %_4.i1 to i64
  %.fca.0.insert = insertvalue [2 x i64] poison, i64 %_2.i, 0
  %.fca.1.insert = insertvalue [2 x i64] %.fca.0.insert, i64 %_3.i2, 1
  ret [2 x i64] %.fca.1.insert
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define [2 x i64] @reference_saturate(i64 noundef %alo, i64 noundef %ahi, i64 noundef %blo, i64 noundef %bhi) unnamed_addr #0 {
start:
  %_4.i = zext i64 %ahi to i128
  %_3.i = shl nuw i128 %_4.i, 64
  %_5.i = zext i64 %alo to i128
  %_0.i = or disjoint i128 %_3.i, %_5.i
  %_4.i1 = zext i64 %bhi to i128
  %_3.i2 = shl nuw i128 %_4.i1, 64
  %_5.i3 = zext i64 %blo to i128
  %_0.i4 = or disjoint i128 %_3.i2, %_5.i3
  %0 = tail call noundef i128 @llvm.uadd.sat.i128(i128 %_0.i, i128 %_0.i4)
  %_2.i = trunc i128 %0 to i64
  %_4.i5 = lshr i128 %0, 64
  %_3.i6 = trunc nuw i128 %_4.i5 to i64
  %.fca.0.insert = insertvalue [2 x i64] poison, i64 %_2.i, 0
  %.fca.1.insert = insertvalue [2 x i64] %.fca.0.insert, i64 %_3.i6, 1
  ret [2 x i64] %.fca.1.insert
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i128 @llvm.fshl.i128(i128, i128, i128) #1

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i128 @llvm.uadd.sat.i128(i128, i128) #1

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #1 = { mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none) }

!llvm.module.flags = !{!0}
!llvm.ident = !{!1}

!0 = !{i32 8, !"PIC Level", i32 2}
!1 = !{!"rustc version 1.90.0 (1159e78c4 2025-09-14)"}
