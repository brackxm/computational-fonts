; ModuleID = 'pixel-art-filter.c'
source_filename = "pixel-art-filter.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(argmem: read) uwtable
define dso_local <16 x i32> @pixel_art_filter(ptr noundef readonly byval(<16 x i32>) align 64 captures(none) %0, i32 noundef %1, i32 noundef %2) local_unnamed_addr #0 {
  %4 = load <16 x i32>, ptr %0, align 64, !tbaa !5
  %5 = and <16 x i32> %4, splat (i32 255)
  %6 = lshr <16 x i32> %4, splat (i32 8)
  %7 = and <16 x i32> %6, splat (i32 255)
  %8 = lshr <16 x i32> %4, splat (i32 16)
  %9 = and <16 x i32> %8, splat (i32 255)
  %10 = mul nuw nsw <16 x i32> %5, splat (i32 77)
  %11 = mul nuw nsw <16 x i32> %7, splat (i32 150)
  %12 = mul nuw nsw <16 x i32> %9, splat (i32 29)
  %13 = add nuw nsw <16 x i32> %10, splat (i32 128)
  %14 = add nuw nsw <16 x i32> %13, %11
  %15 = add nuw nsw <16 x i32> %14, %12
  %16 = lshr <16 x i32> %15, splat (i32 8)
  %17 = and <16 x i32> %15, splat (i32 261888)
  %18 = shl nuw nsw <16 x i32> %16, splat (i32 16)
  %19 = or <16 x i32> %17, %18
  %20 = or <16 x i32> %19, %16
  %21 = and i32 %1, 255
  %22 = insertelement <16 x i32> poison, i32 %21, i64 0
  %23 = shufflevector <16 x i32> %22, <16 x i32> poison, <16 x i32> zeroinitializer
  %24 = icmp samesign ult <16 x i32> %16, %23
  %25 = and i32 %2, 16777215
  %26 = insertelement <16 x i32> poison, i32 %25, i64 0
  %27 = shufflevector <16 x i32> %26, <16 x i32> poison, <16 x i32> zeroinitializer
  %28 = select <16 x i1> %24, <16 x i32> %20, <16 x i32> %27
  %29 = and <16 x i32> %4, splat (i32 -16777216)
  %30 = or <16 x i32> %28, %29
  ret <16 x i32> %30
}

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(argmem: read) uwtable "min-legal-vector-width"="512" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
!5 = !{!6, !6, i64 0}
!6 = !{!"omnipotent char", !7, i64 0}
!7 = !{!"Simple C/C++ TBAA"}
