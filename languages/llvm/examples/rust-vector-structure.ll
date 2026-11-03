; ModuleID = 'vector_structure.9e98547a5c9cf770-cgu.0'
source_filename = "vector_structure.9e98547a5c9cf770-cgu.0"
target datalayout = "e-m:o-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx11.0.0"

%"core::mem::maybe_uninit::MaybeUninit<[u8; 8]>" = type { [8 x i8] }

; core::ptr::swap_nonoverlapping_bytes::swap_nonoverlapping_chunks
; Function Attrs: nofree norecurse nosync nounwind memory(argmem: readwrite, inaccessiblemem: readwrite)
define void @_ZN4core3ptr25swap_nonoverlapping_bytes26swap_nonoverlapping_chunks17h0ba9f30e914af4b0E(ptr nocapture noundef %x, ptr nocapture noundef %y, i64 noundef range(i64 1, 0) %chunks) unnamed_addr #0 {
start:
  %xtraiter = and i64 %chunks, 1
  %0 = icmp eq i64 %chunks, 1
  br i1 %0, label %bb4.unr-lcssa, label %start.new

start.new:                                        ; preds = %start
  %unroll_iter = and i64 %chunks, -2
  br label %bb3

bb4.unr-lcssa:                                    ; preds = %bb3, %start
  %iter.sroa.0.02.unr = phi i64 [ 0, %start ], [ %_19.1, %bb3 ]
  %lcmp.mod.not = icmp eq i64 %xtraiter, 0
  br i1 %lcmp.mod.not, label %bb4, label %bb3.epil

bb3.epil:                                         ; preds = %bb4.unr-lcssa
  %_12.epil = getelementptr inbounds nuw %"core::mem::maybe_uninit::MaybeUninit<[u8; 8]>", ptr %x, i64 %iter.sroa.0.02.unr
  %_14.epil = getelementptr inbounds nuw %"core::mem::maybe_uninit::MaybeUninit<[u8; 8]>", ptr %y, i64 %iter.sroa.0.02.unr
  tail call void @llvm.experimental.noalias.scope.decl(metadata !2)
  tail call void @llvm.experimental.noalias.scope.decl(metadata !5)
  %_3.sroa.0.0.copyload.i.epil = load i64, ptr %_12.epil, align 1, !alias.scope !2, !noalias !5
  %_4.sroa.0.0.copyload.i.epil = load i64, ptr %_14.epil, align 1, !alias.scope !5, !noalias !2
  store i64 %_4.sroa.0.0.copyload.i.epil, ptr %_12.epil, align 1, !alias.scope !2, !noalias !5
  store i64 %_3.sroa.0.0.copyload.i.epil, ptr %_14.epil, align 1, !alias.scope !5, !noalias !2
  br label %bb4

bb4:                                              ; preds = %bb4.unr-lcssa, %bb3.epil
  ret void

bb3:                                              ; preds = %bb3, %start.new
  %iter.sroa.0.02 = phi i64 [ 0, %start.new ], [ %_19.1, %bb3 ]
  %niter = phi i64 [ 0, %start.new ], [ %niter.next.1, %bb3 ]
  %_19 = or disjoint i64 %iter.sroa.0.02, 1
  %_12 = getelementptr inbounds nuw %"core::mem::maybe_uninit::MaybeUninit<[u8; 8]>", ptr %x, i64 %iter.sroa.0.02
  %_14 = getelementptr inbounds nuw %"core::mem::maybe_uninit::MaybeUninit<[u8; 8]>", ptr %y, i64 %iter.sroa.0.02
  tail call void @llvm.experimental.noalias.scope.decl(metadata !2)
  tail call void @llvm.experimental.noalias.scope.decl(metadata !5)
  %_3.sroa.0.0.copyload.i = load i64, ptr %_12, align 1, !alias.scope !2, !noalias !5
  %_4.sroa.0.0.copyload.i = load i64, ptr %_14, align 1, !alias.scope !5, !noalias !2
  store i64 %_4.sroa.0.0.copyload.i, ptr %_12, align 1, !alias.scope !2, !noalias !5
  store i64 %_3.sroa.0.0.copyload.i, ptr %_14, align 1, !alias.scope !5, !noalias !2
  %_19.1 = add nuw i64 %iter.sroa.0.02, 2
  %_12.1 = getelementptr inbounds nuw %"core::mem::maybe_uninit::MaybeUninit<[u8; 8]>", ptr %x, i64 %_19
  %_14.1 = getelementptr inbounds nuw %"core::mem::maybe_uninit::MaybeUninit<[u8; 8]>", ptr %y, i64 %_19
  tail call void @llvm.experimental.noalias.scope.decl(metadata !7)
  tail call void @llvm.experimental.noalias.scope.decl(metadata !9)
  %_3.sroa.0.0.copyload.i.1 = load i64, ptr %_12.1, align 1, !alias.scope !7, !noalias !9
  %_4.sroa.0.0.copyload.i.1 = load i64, ptr %_14.1, align 1, !alias.scope !9, !noalias !7
  store i64 %_4.sroa.0.0.copyload.i.1, ptr %_12.1, align 1, !alias.scope !7, !noalias !9
  store i64 %_3.sroa.0.0.copyload.i.1, ptr %_14.1, align 1, !alias.scope !9, !noalias !7
  %niter.next.1 = add i64 %niter, 2
  %niter.ncmp.1 = icmp eq i64 %niter.next.1, %unroll_iter
  br i1 %niter.ncmp.1, label %bb4.unr-lcssa, label %bb3
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef i32 @rust_shape_mix(i32 noundef %a, i32 noundef %b, i32 noundef %c, i32 noundef %d) unnamed_addr #1 {
start:
  %_0.i3 = shl i32 %b, 2
  %_0.i6 = mul i32 %c, 5
  %_0.i5 = mul i32 %d, 7
  %_0.i4 = mul i32 %a, 13
  %_0.i2 = add i32 %_0.i3, %_0.i4
  %_0.i1 = add i32 %_0.i2, %_0.i6
  %_0.i = add i32 %_0.i1, %_0.i5
  ret i32 %_0.i
}

; Function Attrs: nofree norecurse nosync nounwind memory(read, inaccessiblemem: none)
define noundef i32 @rust_active_tail_sum(i32 noundef %a, i32 noundef %b, i32 noundef %c, i32 noundef %d, i32 noundef %n) unnamed_addr #2 personality ptr @rust_eh_personality {
start:
  %xs = alloca [16 x i8], align 4
  call void @llvm.lifetime.start.p0(i64 16, ptr nonnull %xs)
  store i32 %a, ptr %xs, align 4
  %0 = getelementptr inbounds nuw i8, ptr %xs, i64 4
  store i32 %b, ptr %0, align 4
  %1 = getelementptr inbounds nuw i8, ptr %xs, i64 8
  store i32 %c, ptr %1, align 4
  %2 = getelementptr inbounds nuw i8, ptr %xs, i64 12
  store i32 %d, ptr %2, align 4
  %_15 = urem i32 %n, 5
  %_14 = zext nneg i32 %_15 to i64
  br label %bb5

bb5:                                              ; preds = %bb8, %start
  %iter.sroa.0.0.idx = phi i64 [ 0, %start ], [ %iter.sroa.0.2.idx, %bb8 ]
  %iter.sroa.7.0 = phi i64 [ 0, %start ], [ %iter.sroa.7.1, %bb8 ]
  %iter.sroa.10.0 = phi i64 [ %_14, %start ], [ %iter.sroa.10.1, %bb8 ]
  %sum.sroa.0.0 = phi i32 [ 0, %start ], [ %_0.i, %bb8 ]
  %iter.sroa.0.0.ptr = getelementptr inbounds nuw i8, ptr %xs, i64 %iter.sroa.0.0.idx
  %3 = icmp eq i64 %iter.sroa.10.0, 0
  br i1 %3, label %"_ZN100_$LT$core..iter..adapters..take..Take$LT$I$GT$$u20$as$u20$core..iter..traits..iterator..Iterator$GT$4next17h7d9284e27c152d80E.exit", label %bb1.i

bb1.i:                                            ; preds = %bb5
  %4 = add i64 %iter.sroa.10.0, -1
  %_6.i.i.i = icmp eq i64 %iter.sroa.0.0.idx, 16
  %spec.select.idx = select i1 %_6.i.i.i, i64 0, i64 4
  %iter.sroa.0.0.add = add nuw nsw i64 %spec.select.idx, %iter.sroa.0.0.idx
  br i1 %_6.i.i.i, label %"_ZN100_$LT$core..iter..adapters..take..Take$LT$I$GT$$u20$as$u20$core..iter..traits..iterator..Iterator$GT$4next17h7d9284e27c152d80E.exit", label %bb8.i.i

bb8.i.i:                                          ; preds = %bb1.i
  %_8.0.i.i = add i64 %iter.sroa.7.0, 1
  %5 = trunc i64 %iter.sroa.7.0 to i32
  br label %"_ZN100_$LT$core..iter..adapters..take..Take$LT$I$GT$$u20$as$u20$core..iter..traits..iterator..Iterator$GT$4next17h7d9284e27c152d80E.exit"

"_ZN100_$LT$core..iter..adapters..take..Take$LT$I$GT$$u20$as$u20$core..iter..traits..iterator..Iterator$GT$4next17h7d9284e27c152d80E.exit": ; preds = %bb5, %bb1.i, %bb8.i.i
  %iter.sroa.0.2.idx = phi i64 [ %iter.sroa.0.0.idx, %bb5 ], [ %iter.sroa.0.0.add, %bb1.i ], [ %iter.sroa.0.0.add, %bb8.i.i ]
  %iter.sroa.7.1 = phi i64 [ %iter.sroa.7.0, %bb5 ], [ %iter.sroa.7.0, %bb1.i ], [ %_8.0.i.i, %bb8.i.i ]
  %iter.sroa.10.1 = phi i64 [ %iter.sroa.10.0, %bb5 ], [ %4, %bb1.i ], [ %4, %bb8.i.i ]
  %_0.sroa.2.0.i = phi ptr [ null, %bb5 ], [ null, %bb1.i ], [ %iter.sroa.0.0.ptr, %bb8.i.i ]
  %_0.sroa.0.0.i = phi i32 [ undef, %bb5 ], [ undef, %bb1.i ], [ %5, %bb8.i.i ]
  %.not = icmp eq ptr %_0.sroa.2.0.i, null
  br i1 %.not, label %bb9, label %bb8

bb8:                                              ; preds = %"_ZN100_$LT$core..iter..adapters..take..Take$LT$I$GT$$u20$as$u20$core..iter..traits..iterator..Iterator$GT$4next17h7d9284e27c152d80E.exit"
  %_25 = load i32, ptr %_0.sroa.2.0.i, align 4, !noundef !11
  %_0.i3 = add i32 %_0.sroa.0.0.i, %sum.sroa.0.0
  %_0.i = add i32 %_0.i3, %_25
  br label %bb5

bb9:                                              ; preds = %"_ZN100_$LT$core..iter..adapters..take..Take$LT$I$GT$$u20$as$u20$core..iter..traits..iterator..Iterator$GT$4next17h7d9284e27c152d80E.exit"
  call void @llvm.lifetime.end.p0(i64 16, ptr nonnull %xs)
  ret i32 %sum.sroa.0.0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef zeroext i8 @rust_window_checksum(i32 noundef %a, i32 noundef %b) unnamed_addr #1 {
start:
  %av.sroa.0.0.extract.trunc = trunc i32 %a to i8
  %.sroa.01.0.extract.trunc = trunc i32 %b to i8
  %.sroa.4.0.extract.shift = lshr i32 %b, 8
  %.sroa.4.0.extract.trunc = trunc i32 %.sroa.4.0.extract.shift to i8
  %.sroa.5.0.extract.shift = lshr i32 %b, 16
  %.sroa.5.0.extract.trunc = trunc i32 %.sroa.5.0.extract.shift to i8
  %_0.i6 = mul i8 %av.sroa.0.0.extract.trunc, 3
  %_0.i3 = add i8 %_0.i6, %.sroa.01.0.extract.trunc
  %_0.i5 = mul i8 %.sroa.5.0.extract.trunc, 5
  %_0.i2 = add i8 %_0.i3, %_0.i5
  %_0.i4 = mul i8 %.sroa.4.0.extract.trunc, 7
  %_0.i = add i8 %_0.i2, %_0.i4
  ret i8 %_0.i
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.start.p0(i64 immarg, ptr nocapture) #3

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.end.p0(i64 immarg, ptr nocapture) #3

declare i32 @rust_eh_personality(...) unnamed_addr #4

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(inaccessiblemem: readwrite)
declare void @llvm.experimental.noalias.scope.decl(metadata) #5

attributes #0 = { nofree norecurse nosync nounwind memory(argmem: readwrite, inaccessiblemem: readwrite) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #1 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #2 = { nofree norecurse nosync nounwind memory(read, inaccessiblemem: none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #3 = { mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #4 = { "target-cpu"="apple-m1" }
attributes #5 = { nocallback nofree nosync nounwind willreturn memory(inaccessiblemem: readwrite) }

!llvm.module.flags = !{!0}
!llvm.ident = !{!1}

!0 = !{i32 8, !"PIC Level", i32 2}
!1 = !{!"rustc version 1.90.0 (1159e78c4 2025-09-14)"}
!2 = !{!3}
!3 = distinct !{!3, !4, !"_ZN4core3ptr10swap_chunk17h09cd5ddfb9a7edacE: %x"}
!4 = distinct !{!4, !"_ZN4core3ptr10swap_chunk17h09cd5ddfb9a7edacE"}
!5 = !{!6}
!6 = distinct !{!6, !4, !"_ZN4core3ptr10swap_chunk17h09cd5ddfb9a7edacE: %y"}
!7 = !{!8}
!8 = distinct !{!8, !4, !"_ZN4core3ptr10swap_chunk17h09cd5ddfb9a7edacE: %x:It1"}
!9 = !{!10}
!10 = distinct !{!10, !4, !"_ZN4core3ptr10swap_chunk17h09cd5ddfb9a7edacE: %y:It1"}
!11 = !{}
