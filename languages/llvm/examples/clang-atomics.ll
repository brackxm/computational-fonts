; ModuleID = 'languages/llvm/examples/atomics.c'
source_filename = "languages/llvm/examples/atomics.c"
target datalayout = "e-m:o-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx15.0.0"

@state = internal global i32 0, align 4

; Function Attrs: mustprogress nofree norecurse nounwind ssp willreturn uwtable(sync)
define i64 @atomic_sequence(i32 noundef %0, i32 noundef %1, i32 noundef %2) local_unnamed_addr #0 {
  store atomic i32 %0, ptr @state monotonic, align 4
  %4 = atomicrmw add ptr @state, i32 %1 acq_rel, align 4
  %5 = atomicrmw xor ptr @state, i32 %2 release, align 4
  fence seq_cst
  %6 = load atomic i32, ptr @state acquire, align 4
  %7 = zext i32 %6 to i64
  %8 = shl nuw i64 %7, 32
  %9 = zext i32 %4 to i64
  %10 = or disjoint i64 %8, %9
  ret i64 %10
}

; Function Attrs: mustprogress nofree norecurse nounwind ssp willreturn memory(readwrite, argmem: none, inaccessiblemem: none) uwtable(sync)
define i64 @atomic_compare(i32 noundef %0, i32 noundef %1, i32 noundef %2) local_unnamed_addr #1 {
  store atomic i32 %0, ptr @state monotonic, align 4
  %4 = cmpxchg ptr @state, i32 %1, i32 %2 acq_rel acquire, align 4
  %5 = extractvalue { i32, i1 } %4, 1
  %6 = extractvalue { i32, i1 } %4, 0
  %7 = select i1 %5, i32 -2147483648, i32 0
  %8 = load atomic i32, ptr @state seq_cst, align 4
  %9 = zext i32 %8 to i64
  %10 = shl nuw i64 %9, 32
  %11 = xor i32 %7, %6
  %12 = zext i32 %11 to i64
  %13 = or disjoint i64 %10, %12
  ret i64 %13
}

; Function Attrs: nofree norecurse nounwind ssp memory(readwrite, argmem: none, inaccessiblemem: none) uwtable(sync)
define i32 @atomic_retry(i32 noundef %0, i32 noundef %1) local_unnamed_addr #2 {
  store atomic i32 %0, ptr @state monotonic, align 4
  %3 = load atomic i32, ptr @state monotonic, align 4
  br label %4

4:                                                ; preds = %4, %2
  %5 = phi i32 [ %3, %2 ], [ %9, %4 ]
  %6 = add i32 %5, %1
  %7 = cmpxchg weak ptr @state, i32 %5, i32 %6 acq_rel acquire, align 4
  %8 = extractvalue { i32, i1 } %7, 1
  %9 = extractvalue { i32, i1 } %7, 0
  br i1 %8, label %10, label %4, !llvm.loop !6

10:                                               ; preds = %4
  %11 = load atomic i32, ptr @state seq_cst, align 4
  ret i32 %11
}

attributes #0 = { mustprogress nofree norecurse nounwind ssp willreturn uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #1 = { mustprogress nofree norecurse nounwind ssp willreturn memory(readwrite, argmem: none, inaccessiblemem: none) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #2 = { nofree norecurse nounwind ssp memory(readwrite, argmem: none, inaccessiblemem: none) uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }

!llvm.module.flags = !{!0, !1, !2, !3, !4}
!llvm.ident = !{!5}

!0 = !{i32 2, !"SDK Version", [2 x i32] [i32 26, i32 2]}
!1 = !{i32 1, !"wchar_size", i32 4}
!2 = !{i32 8, !"PIC Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 1}
!4 = !{i32 7, !"frame-pointer", i32 1}
!5 = !{!"Apple clang version 17.0.0 (clang-1700.6.4.2)"}
!6 = distinct !{!6, !7, !8}
!7 = !{!"llvm.loop.mustprogress"}
!8 = !{!"llvm.loop.unroll.disable"}
