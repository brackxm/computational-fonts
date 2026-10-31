; ModuleID = 'bits.80436cd323b049ae-cgu.0'
source_filename = "bits.80436cd323b049ae-cgu.0"
target datalayout = "e-m:o-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx11.0.0"

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef i32 @rust_swap32(i32 noundef %x) unnamed_addr #0 {
start:
  %0 = tail call noundef i32 @llvm.bswap.i32(i32 %x)
  ret i32 %0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef i64 @rust_swap64(i64 noundef %x) unnamed_addr #0 {
start:
  %0 = tail call noundef i64 @llvm.bswap.i64(i64 %x)
  ret i64 %0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef zeroext i8 @rust_reverse8(i8 noundef zeroext %x) unnamed_addr #0 {
start:
  %0 = tail call noundef i8 @llvm.bitreverse.i8(i8 %x)
  ret i8 %0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef i32 @rust_reverse32(i32 noundef %x) unnamed_addr #0 {
start:
  %0 = tail call noundef i32 @llvm.bitreverse.i32(i32 %x)
  ret i32 %0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(inaccessiblemem: write)
define noundef i32 @rust_assumed_mix32(i32 noundef %x) unnamed_addr #1 {
start:
  %_3 = icmp ne i32 %x, 0
  tail call void @llvm.assume(i1 %_3)
  %0 = tail call noundef i32 @llvm.bswap.i32(i32 %x)
  %1 = tail call noundef i32 @llvm.bitreverse.i32(i32 %x)
  %_0 = xor i32 %0, %1
  ret i32 %_0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef i32 @rust_hinted_mix32(i32 noundef %x) unnamed_addr #0 {
start:
  %_2 = and i32 %x, 1
  %0 = icmp eq i32 %_2, 0
  %1 = tail call i32 @llvm.bitreverse.i32(i32 %x)
  %2 = tail call i32 @llvm.bswap.i32(i32 %x)
  %_0.sroa.0.0 = select i1 %0, i32 %1, i32 %2
  ret i32 %_0.sroa.0.0
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i8 @llvm.bitreverse.i8(i8) #2

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i32 @llvm.bswap.i32(i32) #2

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i32 @llvm.bitreverse.i32(i32) #2

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i64 @llvm.bswap.i64(i64) #2

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(inaccessiblemem: write)
declare void @llvm.assume(i1 noundef) #3

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #1 = { mustprogress nofree norecurse nosync nounwind willreturn memory(inaccessiblemem: write) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #2 = { mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none) }
attributes #3 = { mustprogress nocallback nofree nosync nounwind willreturn memory(inaccessiblemem: write) }

!llvm.module.flags = !{!0}
!llvm.ident = !{!1}

!0 = !{i32 8, !"PIC Level", i32 2}
!1 = !{!"rustc version 1.90.0 (1159e78c4 2025-09-14)"}
