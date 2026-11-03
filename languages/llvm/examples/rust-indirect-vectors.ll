; ModuleID = 'indirect_vectors.ddd1837dbc095a9-cgu.0'
source_filename = "indirect_vectors.ddd1837dbc095a9-cgu.0"
target datalayout = "e-m:o-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx11.0.0"

@_ZN16indirect_vectors9CALLBACKS17ha4fc2d63bebe00d8E = internal unnamed_addr constant <{ ptr, ptr, ptr, ptr }> <{ ptr @_ZN16indirect_vectors4add317hb3763ceb938f35f0E, ptr @_ZN16indirect_vectors4mul517h5802d89d8261962cE, ptr @_ZN16indirect_vectors4xor717hc4f2a6fdd624af41E, ptr @_ZN16indirect_vectors4sub217h7aea8f50182a2708E }>, align 8

; indirect_vectors::helper
; Function Attrs: mustprogress nofree noinline norecurse nosync nounwind willreturn memory(argmem: read)
define internal fastcc noundef i32 @_ZN16indirect_vectors6helper17hd0ab3e4a1ec22342E(ptr noalias nocapture noundef nonnull readonly align 4 dereferenceable(16) %values, ptr noalias nocapture noundef nonnull readonly align 4 dereferenceable(16) %indices, i32 noundef range(i32 0, 5) %count) unnamed_addr #0 {
start:
  %_7.not = icmp eq i32 %count, 0
  br i1 %_7.not, label %bb6.3, label %bb6

bb6:                                              ; preds = %start
  %_14 = load i32, ptr %indices, align 4, !noundef !2
  %_13 = and i32 %_14, 3
  %_12 = zext nneg i32 %_13 to i64
  %0 = getelementptr inbounds nuw i32, ptr %values, i64 %_12
  %_11 = load i32, ptr %0, align 4, !noundef !2
  %_7.1.not = icmp eq i32 %count, 1
  br i1 %_7.1.not, label %bb6.3, label %bb6.1

bb6.1:                                            ; preds = %bb6
  %1 = getelementptr inbounds nuw i8, ptr %indices, i64 4
  %_14.1 = load i32, ptr %1, align 4, !noundef !2
  %_13.1 = and i32 %_14.1, 3
  %_12.1 = zext nneg i32 %_13.1 to i64
  %2 = getelementptr inbounds nuw i32, ptr %values, i64 %_12.1
  %_11.1 = load i32, ptr %2, align 4, !noundef !2
  %_9.1 = add i32 %_11.1, %_11
  %_7.2 = icmp samesign ugt i32 %count, 2
  br i1 %_7.2, label %bb6.2, label %bb6.3

bb6.2:                                            ; preds = %bb6.1
  %3 = getelementptr inbounds nuw i8, ptr %indices, i64 8
  %_14.2 = load i32, ptr %3, align 4, !noundef !2
  %_13.2 = and i32 %_14.2, 3
  %_12.2 = zext nneg i32 %_13.2 to i64
  %4 = getelementptr inbounds nuw i32, ptr %values, i64 %_12.2
  %_11.2 = load i32, ptr %4, align 4, !noundef !2
  %_9.2 = add i32 %_11.2, %_9.1
  %_7.3.not = icmp eq i32 %count, 3
  br i1 %_7.3.not, label %bb6.3, label %bb4.3

bb4.3:                                            ; preds = %bb6.2
  %5 = getelementptr inbounds nuw i8, ptr %indices, i64 12
  %_14.3 = load i32, ptr %5, align 4, !noundef !2
  %_13.3 = and i32 %_14.3, 3
  %_12.3 = zext nneg i32 %_13.3 to i64
  %6 = getelementptr inbounds nuw i32, ptr %values, i64 %_12.3
  %_11.3 = load i32, ptr %6, align 4, !noundef !2
  %_9.3 = add i32 %_11.3, %_9.2
  br label %bb6.3

bb6.3:                                            ; preds = %start, %bb6, %bb6.1, %bb4.3, %bb6.2
  %sum.sroa.0.1.3 = phi i32 [ %_9.3, %bb4.3 ], [ %_9.2, %bb6.2 ], [ %_9.1, %bb6.1 ], [ %_11, %bb6 ], [ 0, %start ]
  ret i32 %sum.sroa.0.1.3
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef i32 @rust_gather_sum(i32 noundef %a, i32 noundef %b, i32 noundef %c, i32 noundef %d, i32 noundef %word, i32 noundef %count) unnamed_addr #1 {
start:
  %_16 = alloca [16 x i8], align 4
  %indices = alloca [16 x i8], align 16
  call void @llvm.lifetime.start.p0(i64 16, ptr nonnull %indices)
  %_10 = lshr i32 %word, 8
  %0 = insertelement <2 x i32> poison, i32 %word, i64 0
  %1 = shufflevector <2 x i32> %0, <2 x i32> poison, <2 x i32> zeroinitializer
  %2 = lshr <2 x i32> %1, <i32 16, i32 24>
  %3 = insertelement <4 x i32> poison, i32 %word, i64 0
  %4 = insertelement <4 x i32> %3, i32 %_10, i64 1
  %5 = shufflevector <2 x i32> %2, <2 x i32> poison, <4 x i32> <i32 0, i32 1, i32 poison, i32 poison>
  %6 = shufflevector <4 x i32> %4, <4 x i32> %5, <4 x i32> <i32 0, i32 1, i32 4, i32 5>
  %7 = and <4 x i32> %6, splat (i32 3)
  store <4 x i32> %7, ptr %indices, align 16
  call void @llvm.lifetime.start.p0(i64 16, ptr nonnull %_16)
  store i32 %a, ptr %_16, align 4
  %8 = getelementptr inbounds nuw i8, ptr %_16, i64 4
  store i32 %b, ptr %8, align 4
  %9 = getelementptr inbounds nuw i8, ptr %_16, i64 8
  store i32 %c, ptr %9, align 4
  %10 = getelementptr inbounds nuw i8, ptr %_16, i64 12
  store i32 %d, ptr %10, align 4
  %_18 = urem i32 %count, 5
; call indirect_vectors::helper
  %_0 = call fastcc noundef i32 @_ZN16indirect_vectors6helper17hd0ab3e4a1ec22342E(ptr noalias noundef readonly align 4 dereferenceable(16) %_16, ptr noalias noundef readonly align 4 dereferenceable(16) %indices, i32 noundef %_18) #5
  call void @llvm.lifetime.end.p0(i64 16, ptr nonnull %indices)
  call void @llvm.lifetime.end.p0(i64 16, ptr nonnull %_16)
  ret i32 %_0
}

; indirect_vectors::add3
; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define internal noundef i32 @_ZN16indirect_vectors4add317hb3763ceb938f35f0E(i32 noundef %value) unnamed_addr #1 {
start:
  %_0 = add i32 %value, 3
  ret i32 %_0
}

; indirect_vectors::mul5
; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define internal noundef i32 @_ZN16indirect_vectors4mul517h5802d89d8261962cE(i32 noundef %value) unnamed_addr #1 {
start:
  %_0 = mul i32 %value, 5
  ret i32 %_0
}

; indirect_vectors::xor7
; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define internal noundef i32 @_ZN16indirect_vectors4xor717hc4f2a6fdd624af41E(i32 noundef %value) unnamed_addr #1 {
start:
  %_0 = xor i32 %value, 7
  ret i32 %_0
}

; indirect_vectors::sub2
; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define internal noundef i32 @_ZN16indirect_vectors4sub217h7aea8f50182a2708E(i32 noundef %value) unnamed_addr #1 {
start:
  %_0 = add i32 %value, -2
  ret i32 %_0
}

; Function Attrs: nounwind
define noundef i32 @rust_gathered_call(i32 noundef %value, i32 noundef %indices, i32 noundef %mask, i32 noundef %slot) unnamed_addr #2 {
start:
  %_6 = and i32 %slot, 3
  %0 = shl nuw nsw i32 1, %_6
  %1 = and i32 %0, %mask
  %2 = icmp eq i32 %1, 0
  br i1 %2, label %bb5, label %bb2

bb5:                                              ; preds = %start, %bb2
  %_0.sroa.0.0 = phi i32 [ %5, %bb2 ], [ 0, %start ]
  ret i32 %_0.sroa.0.0

bb2:                                              ; preds = %start
  %3 = shl nuw nsw i32 %_6, 3
  %_13 = lshr i32 %indices, %3
  %_12 = and i32 %_13, 3
  %_11 = zext nneg i32 %_12 to i64
  %4 = getelementptr inbounds nuw ptr, ptr @_ZN16indirect_vectors9CALLBACKS17ha4fc2d63bebe00d8E, i64 %_11
  %_9 = load ptr, ptr %4, align 8, !nonnull !2, !noundef !2
  %5 = tail call noundef i32 %_9(i32 noundef %value) #5
  br label %bb5
}

; Function Attrs: nounwind
define noundef i32 @rust_compressed_call(i32 noundef %value, i32 noundef %mask, i32 noundef %slot) unnamed_addr #2 {
start:
  %selected = alloca [32 x i8], align 8
  call void @llvm.lifetime.start.p0(i64 32, ptr nonnull %selected)
  call void @llvm.memset.p0.i64(ptr noundef nonnull align 8 dereferenceable(32) %selected, i8 0, i64 32, i1 false)
  %0 = and i32 %mask, 1
  %1 = icmp eq i32 %0, 0
  br i1 %1, label %bb6, label %bb4

bb9:                                              ; preds = %bb6.3
  %2 = tail call noundef i32 %12(i32 noundef %value) #5
  br label %bb10

bb10:                                             ; preds = %bb6.3, %bb9
  %_0.sroa.0.0 = phi i32 [ %2, %bb9 ], [ 0, %bb6.3 ]
  call void @llvm.lifetime.end.p0(i64 32, ptr nonnull %selected)
  ret i32 %_0.sroa.0.0

bb6:                                              ; preds = %start, %bb4
  %count.sroa.0.1.sroa.phi = phi ptr [ %selected, %start ], [ %count.sroa.0.1.sroa.gep7, %bb4 ]
  %count.sroa.0.1 = phi i64 [ 0, %start ], [ 1, %bb4 ]
  %3 = and i32 %mask, 2
  %4 = icmp eq i32 %3, 0
  br i1 %4, label %bb6.1, label %bb4.1

bb4.1:                                            ; preds = %bb6
  store ptr @_ZN16indirect_vectors4mul517h5802d89d8261962cE, ptr %count.sroa.0.1.sroa.phi, align 8
  %5 = add nuw nsw i64 %count.sroa.0.1, 1
  br label %bb6.1

bb6.1:                                            ; preds = %bb4.1, %bb6
  %count.sroa.0.1.1 = phi i64 [ %count.sroa.0.1, %bb6 ], [ %5, %bb4.1 ]
  %6 = and i32 %mask, 4
  %7 = icmp eq i32 %6, 0
  br i1 %7, label %bb6.2, label %bb4.2

bb4.2:                                            ; preds = %bb6.1
  %_26.2 = getelementptr inbounds nuw ptr, ptr %selected, i64 %count.sroa.0.1.1
  store ptr @_ZN16indirect_vectors4xor717hc4f2a6fdd624af41E, ptr %_26.2, align 8
  %8 = add nuw nsw i64 %count.sroa.0.1.1, 1
  br label %bb6.2

bb6.2:                                            ; preds = %bb4.2, %bb6.1
  %count.sroa.0.1.2 = phi i64 [ %count.sroa.0.1.1, %bb6.1 ], [ %8, %bb4.2 ]
  %9 = and i32 %mask, 8
  %10 = icmp eq i32 %9, 0
  br i1 %10, label %bb6.3, label %bb4.3

bb4.3:                                            ; preds = %bb6.2
  %_26.3 = getelementptr inbounds nuw ptr, ptr %selected, i64 %count.sroa.0.1.2
  store ptr @_ZN16indirect_vectors4sub217h7aea8f50182a2708E, ptr %_26.3, align 8
  br label %bb6.3

bb6.3:                                            ; preds = %bb4.3, %bb6.2
  %_18 = and i32 %slot, 3
  %slot1 = zext nneg i32 %_18 to i64
  %11 = getelementptr inbounds nuw ptr, ptr %selected, i64 %slot1
  %12 = load ptr, ptr %11, align 8, !noundef !2
  %.not = icmp eq ptr %12, null
  br i1 %.not, label %bb10, label %bb9

bb4:                                              ; preds = %start
  %count.sroa.0.1.sroa.gep7 = getelementptr inbounds nuw i8, ptr %selected, i64 8
  store ptr @_ZN16indirect_vectors4add317hb3763ceb938f35f0E, ptr %selected, align 8
  br label %bb6
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.start.p0(i64 immarg, ptr nocapture) #3

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.end.p0(i64 immarg, ptr nocapture) #3

; Function Attrs: nocallback nofree nounwind willreturn memory(argmem: write)
declare void @llvm.memset.p0.i64(ptr nocapture writeonly, i8, i64, i1 immarg) #4

attributes #0 = { mustprogress nofree noinline norecurse nosync nounwind willreturn memory(argmem: read) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #1 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #2 = { nounwind "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #3 = { mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #4 = { nocallback nofree nounwind willreturn memory(argmem: write) }
attributes #5 = { nounwind }

!llvm.module.flags = !{!0}
!llvm.ident = !{!1}

!0 = !{i32 8, !"PIC Level", i32 2}
!1 = !{!"rustc version 1.90.0 (1159e78c4 2025-09-14)"}
!2 = !{}
