; ModuleID = 'vp_strided.3717c8207d50098-cgu.0'
source_filename = "vp_strided.3717c8207d50098-cgu.0"
target datalayout = "e-m:o-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx11.0.0"

@_ZN10vp_strided9CALLBACKS17h7b8615a53a86e030E = internal unnamed_addr constant <{ ptr, ptr, ptr, ptr }> <{ ptr @_ZN10vp_strided4add317h9238985fac61807aE, ptr @_ZN10vp_strided4mul517hedc2bb7e3b61e72aE, ptr @_ZN10vp_strided4xor717h5dbdfe86eda65cadE, ptr @_ZN10vp_strided4sub217h05c1711d913eff39E }>, align 8

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef range(i32 0, 1021) i32 @rust_strided_sum(i64 noundef %word, i32 noundef %reverse, i32 noundef %mask, i32 noundef %n) unnamed_addr #0 {
start:
  %_11 = urem i32 %n, 5
  %_17 = and i32 %reverse, 1
  %0 = icmp eq i32 %_17, 0
  %_9.not = icmp eq i32 %_11, 0
  br i1 %_9.not, label %bb10.3, label %bb2

bb2:                                              ; preds = %start
  %data.sroa.10.0.extract.shift = lshr i64 %word, 56
  %1 = and i32 %mask, 1
  %2 = icmp eq i32 %1, 0
  %_15.sroa.speculated.v = select i1 %0, i64 %word, i64 %data.sroa.10.0.extract.shift
  %_15.sroa.speculated = trunc i64 %_15.sroa.speculated.v to i32
  %_14 = and i32 %_15.sroa.speculated, 255
  %sum.sroa.0.1 = select i1 %2, i32 0, i32 %_14
  %_9.1.not = icmp eq i32 %_11, 1
  br i1 %_9.1.not, label %bb10.3, label %bb2.1

bb2.1:                                            ; preds = %bb2
  %3 = and i32 %mask, 2
  %4 = icmp eq i32 %3, 0
  %_15.1.sroa.speculated.v.v = select i1 %0, i64 16, i64 40
  %_15.1.sroa.speculated.v = lshr i64 %word, %_15.1.sroa.speculated.v.v
  %_15.1.sroa.speculated = trunc i64 %_15.1.sroa.speculated.v to i32
  %_14.1 = and i32 %_15.1.sroa.speculated, 255
  %5 = select i1 %4, i32 0, i32 %_14.1
  %sum.sroa.0.1.1 = add nuw nsw i32 %sum.sroa.0.1, %5
  %_9.2 = icmp samesign ugt i32 %_11, 2
  br i1 %_9.2, label %bb2.2, label %bb10.3

bb2.2:                                            ; preds = %bb2.1
  %6 = and i32 %mask, 4
  %7 = icmp eq i32 %6, 0
  %_15.2.sroa.speculated.v.v = select i1 %0, i64 32, i64 24
  %_15.2.sroa.speculated.v = lshr i64 %word, %_15.2.sroa.speculated.v.v
  %_15.2.sroa.speculated = trunc i64 %_15.2.sroa.speculated.v to i32
  %_14.2 = and i32 %_15.2.sroa.speculated, 255
  %8 = select i1 %7, i32 0, i32 %_14.2
  %sum.sroa.0.1.2 = add nuw nsw i32 %sum.sroa.0.1.1, %8
  %_9.3 = icmp eq i32 %_11, 3
  %9 = and i32 %mask, 8
  %10 = icmp eq i32 %9, 0
  %or.cond = or i1 %_9.3, %10
  br i1 %or.cond, label %bb10.3, label %bb3.3

bb3.3:                                            ; preds = %bb2.2
  %_15.3.sroa.speculated.v.v = select i1 %0, i64 48, i64 8
  %_15.3.sroa.speculated.v = lshr i64 %word, %_15.3.sroa.speculated.v.v
  %_15.3.sroa.speculated = trunc i64 %_15.3.sroa.speculated.v to i32
  %_14.3 = and i32 %_15.3.sroa.speculated, 255
  %11 = add nuw nsw i32 %sum.sroa.0.1.2, %_14.3
  br label %bb10.3

bb10.3:                                           ; preds = %start, %bb2, %bb2.1, %bb3.3, %bb2.2
  %sum.sroa.0.1.3 = phi i32 [ %11, %bb3.3 ], [ %sum.sroa.0.1.2, %bb2.2 ], [ %sum.sroa.0.1.1, %bb2.1 ], [ %sum.sroa.0.1, %bb2 ], [ 0, %start ]
  ret i32 %sum.sroa.0.1.3
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef i32 @rust_strided_store(i32 noundef %word, i32 noundef %mode, i32 noundef %mask, i32 noundef %n) unnamed_addr #0 {
start:
  %data.sroa.0 = alloca i8, align 1
  %data.sroa.6 = alloca i8, align 1
  %data.sroa.12 = alloca i8, align 1
  %data.sroa.14 = alloca i8, align 1
  %values.sroa.0.0.extract.trunc = trunc i32 %word to i8
  %values.sroa.4.0.extract.shift = lshr i32 %word, 8
  %values.sroa.4.0.extract.trunc = trunc i32 %values.sroa.4.0.extract.shift to i8
  %values.sroa.5.0.extract.shift = lshr i32 %word, 16
  %values.sroa.5.0.extract.trunc = trunc i32 %values.sroa.5.0.extract.shift to i8
  %values.sroa.6.0.extract.shift = lshr i32 %word, 24
  %values.sroa.6.0.extract.trunc = trunc nuw i32 %values.sroa.6.0.extract.shift to i8
  call void @llvm.lifetime.start.p0(i64 1, ptr nonnull %data.sroa.0)
  call void @llvm.lifetime.start.p0(i64 1, ptr nonnull %data.sroa.6)
  call void @llvm.lifetime.start.p0(i64 1, ptr nonnull %data.sroa.12)
  call void @llvm.lifetime.start.p0(i64 1, ptr nonnull %data.sroa.14)
  store i8 0, ptr %data.sroa.0, align 1
  store i8 0, ptr %data.sroa.6, align 1
  store i8 0, ptr %data.sroa.12, align 1
  store i8 0, ptr %data.sroa.14, align 1
  %_11 = urem i32 %n, 5
  %_15 = urem i32 %mode, 3
  %_9.not = icmp eq i32 %_11, 0
  br i1 %_9.not, label %bb14.3, label %bb2

bb2:                                              ; preds = %start
  %0 = and i32 %mask, 1
  %1 = icmp eq i32 %0, 0
  br i1 %1, label %bb14, label %bb3

bb14:                                             ; preds = %bb2, %bb11
  %_9.1.not = icmp eq i32 %_11, 1
  br i1 %_9.1.not, label %bb14.3, label %bb2.1

bb2.1:                                            ; preds = %bb14
  %2 = and i32 %mask, 2
  %3 = icmp eq i32 %2, 0
  br i1 %3, label %bb14.1, label %bb3.1

bb3.1:                                            ; preds = %bb2.1
  %cond = icmp eq i32 %_15, 1
  %spec.select = select i1 %cond, ptr %data.sroa.12, ptr %data.sroa.6
  store i8 %values.sroa.4.0.extract.trunc, ptr %spec.select, align 1
  br label %bb14.1

bb14.1:                                           ; preds = %bb3.1, %bb2.1
  %_9.2 = icmp samesign ugt i32 %_11, 2
  br i1 %_9.2, label %bb2.2, label %bb14.3

bb2.2:                                            ; preds = %bb14.1
  %4 = and i32 %mask, 4
  %5 = icmp eq i32 %4, 0
  br i1 %5, label %bb14.2, label %bb3.2

bb3.2:                                            ; preds = %bb2.2
  %_15.off = add nsw i32 %_15, -1
  %switch = icmp ult i32 %_15.off, 2
  %spec.select15 = select i1 %switch, ptr %data.sroa.6, ptr %data.sroa.12
  store i8 %values.sroa.5.0.extract.trunc, ptr %spec.select15, align 1
  br label %bb14.2

bb14.2:                                           ; preds = %bb3.2, %bb2.2
  %_9.3 = icmp eq i32 %_11, 3
  %6 = and i32 %mask, 8
  %7 = icmp eq i32 %6, 0
  %or.cond = or i1 %_9.3, %7
  br i1 %or.cond, label %bb14.3, label %bb3.3

bb3.3:                                            ; preds = %bb14.2
  switch i32 %_15, label %bb7.3 [
    i32 1, label %bb4.3
    i32 2, label %bb11.3
  ]

bb4.3:                                            ; preds = %bb3.3
  br label %bb11.3

bb7.3:                                            ; preds = %bb3.3
  br label %bb11.3

bb11.3:                                           ; preds = %bb7.3, %bb4.3, %bb3.3
  %index.sroa.0.0.3.sroa.phi = phi ptr [ %data.sroa.14, %bb7.3 ], [ %data.sroa.0, %bb4.3 ], [ %data.sroa.6, %bb3.3 ]
  store i8 %values.sroa.6.0.extract.trunc, ptr %index.sroa.0.0.3.sroa.phi, align 1
  br label %bb14.3

bb14.3:                                           ; preds = %start, %bb14, %bb14.1, %bb11.3, %bb14.2
  %data.sroa.0.0.data.sroa.0.0.data.sroa.0.0._20.sroa.0.0.copyload = load i8, ptr %data.sroa.0, align 1
  %data.sroa.6.0.data.sroa.6.0.data.sroa.6.0._20.sroa.0.0.copyload = load i8, ptr %data.sroa.6, align 1
  %data.sroa.12.0.data.sroa.12.0.data.sroa.12.0._20.sroa.0.0.copyload = load i8, ptr %data.sroa.12, align 1
  %data.sroa.14.0.data.sroa.14.0.data.sroa.14.0._20.sroa.0.0.copyload = load i8, ptr %data.sroa.14, align 1
  %data.sroa.14.0.insert.ext = zext i8 %data.sroa.14.0.data.sroa.14.0.data.sroa.14.0._20.sroa.0.0.copyload to i32
  %data.sroa.14.0.insert.shift = shl nuw i32 %data.sroa.14.0.insert.ext, 24
  %data.sroa.12.0.insert.ext = zext i8 %data.sroa.12.0.data.sroa.12.0.data.sroa.12.0._20.sroa.0.0.copyload to i32
  %data.sroa.12.0.insert.shift = shl nuw nsw i32 %data.sroa.12.0.insert.ext, 16
  %data.sroa.12.0.insert.insert = or disjoint i32 %data.sroa.14.0.insert.shift, %data.sroa.12.0.insert.shift
  %data.sroa.6.0.insert.ext = zext i8 %data.sroa.6.0.data.sroa.6.0.data.sroa.6.0._20.sroa.0.0.copyload to i32
  %data.sroa.6.0.insert.shift = shl nuw nsw i32 %data.sroa.6.0.insert.ext, 8
  %data.sroa.6.0.insert.insert = or disjoint i32 %data.sroa.12.0.insert.insert, %data.sroa.6.0.insert.shift
  %data.sroa.0.0.insert.ext = zext i8 %data.sroa.0.0.data.sroa.0.0.data.sroa.0.0._20.sroa.0.0.copyload to i32
  %data.sroa.0.0.insert.insert = or disjoint i32 %data.sroa.6.0.insert.insert, %data.sroa.0.0.insert.ext
  call void @llvm.lifetime.end.p0(i64 1, ptr nonnull %data.sroa.0)
  call void @llvm.lifetime.end.p0(i64 1, ptr nonnull %data.sroa.6)
  call void @llvm.lifetime.end.p0(i64 1, ptr nonnull %data.sroa.12)
  call void @llvm.lifetime.end.p0(i64 1, ptr nonnull %data.sroa.14)
  ret i32 %data.sroa.0.0.insert.insert

bb3:                                              ; preds = %bb2
  switch i32 %_15, label %bb7 [
    i32 1, label %bb4
    i32 2, label %bb11
  ]

bb4:                                              ; preds = %bb3
  br label %bb11

bb7:                                              ; preds = %bb3
  br label %bb11

bb11:                                             ; preds = %bb7, %bb4, %bb3
  %index.sroa.0.0.sroa.phi = phi ptr [ %data.sroa.0, %bb7 ], [ %data.sroa.14, %bb4 ], [ %data.sroa.6, %bb3 ]
  store i8 %values.sroa.0.0.extract.trunc, ptr %index.sroa.0.0.sroa.phi, align 1
  br label %bb14
}

; vp_strided::add3
; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define internal noundef i32 @_ZN10vp_strided4add317h9238985fac61807aE(i32 noundef %x) unnamed_addr #0 {
start:
  %_0 = add i32 %x, 3
  ret i32 %_0
}

; vp_strided::mul5
; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define internal noundef i32 @_ZN10vp_strided4mul517hedc2bb7e3b61e72aE(i32 noundef %x) unnamed_addr #0 {
start:
  %_0 = mul i32 %x, 5
  ret i32 %_0
}

; vp_strided::xor7
; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define internal noundef i32 @_ZN10vp_strided4xor717h5dbdfe86eda65cadE(i32 noundef %x) unnamed_addr #0 {
start:
  %_0 = xor i32 %x, 7
  ret i32 %_0
}

; vp_strided::sub2
; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define internal noundef i32 @_ZN10vp_strided4sub217h05c1711d913eff39E(i32 noundef %x) unnamed_addr #0 {
start:
  %_0 = add i32 %x, -2
  ret i32 %_0
}

; Function Attrs: nounwind
define noundef i32 @rust_strided_call(i32 noundef %value, i32 noundef %reverse, i32 noundef %slot) unnamed_addr #1 {
start:
  %_5 = and i32 %slot, 3
  %slot1 = zext nneg i32 %_5 to i64
  %_9 = and i32 %reverse, 1
  %0 = icmp eq i32 %_9, 0
  %1 = xor i64 %slot1, 3
  %_8.sroa.0.0 = select i1 %0, i64 %slot1, i64 %1
  %2 = getelementptr inbounds nuw ptr, ptr @_ZN10vp_strided9CALLBACKS17h7b8615a53a86e030E, i64 %_8.sroa.0.0
  %_6 = load ptr, ptr %2, align 8, !nonnull !2, !noundef !2
  %_0 = tail call noundef i32 %_6(i32 noundef %value) #3
  ret i32 %_0
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.start.p0(i64 immarg, ptr nocapture) #2

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.end.p0(i64 immarg, ptr nocapture) #2

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #1 = { nounwind "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #2 = { mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #3 = { nounwind }

!llvm.module.flags = !{!0}
!llvm.ident = !{!1}

!0 = !{i32 8, !"PIC Level", i32 2}
!1 = !{!"rustc version 1.90.0 (1159e78c4 2025-09-14)"}
!2 = !{}
