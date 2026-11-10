; ModuleID = 'languages/llvm/examples/matrices.c'
source_filename = "languages/llvm/examples/matrices.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: nounwind uwtable
define dso_local i32 @matrix_product(i32 noundef %a, i32 noundef %b, i32 noundef %c, i32 noundef %d, i32 noundef %x, i32 noundef %y, i32 noundef %z, i32 noundef %w) #0 {
entry:
  %a.addr = alloca i32, align 4
  %b.addr = alloca i32, align 4
  %c.addr = alloca i32, align 4
  %d.addr = alloca i32, align 4
  %x.addr = alloca i32, align 4
  %y.addr = alloca i32, align 4
  %z.addr = alloca i32, align 4
  %w.addr = alloca i32, align 4
  %A = alloca [4 x i8], align 1
  %B = alloca [4 x i8], align 1
  %P = alloca [4 x i8], align 1
  store i32 %a, ptr %a.addr, align 4, !tbaa !5
  store i32 %b, ptr %b.addr, align 4, !tbaa !5
  store i32 %c, ptr %c.addr, align 4, !tbaa !5
  store i32 %d, ptr %d.addr, align 4, !tbaa !5
  store i32 %x, ptr %x.addr, align 4, !tbaa !5
  store i32 %y, ptr %y.addr, align 4, !tbaa !5
  store i32 %z, ptr %z.addr, align 4, !tbaa !5
  store i32 %w, ptr %w.addr, align 4, !tbaa !5
  %0 = load i32, ptr %a.addr, align 4, !tbaa !5
  %conv = trunc i32 %0 to i8
  %1 = load <4 x i8>, ptr %A, align 1
  %matins = insertelement <4 x i8> %1, i8 %conv, i64 0
  store <4 x i8> %matins, ptr %A, align 1
  %2 = load i32, ptr %b.addr, align 4, !tbaa !5
  %conv1 = trunc i32 %2 to i8
  %3 = load <4 x i8>, ptr %A, align 1
  %matins2 = insertelement <4 x i8> %3, i8 %conv1, i64 1
  store <4 x i8> %matins2, ptr %A, align 1
  %4 = load i32, ptr %c.addr, align 4, !tbaa !5
  %conv3 = trunc i32 %4 to i8
  %5 = load <4 x i8>, ptr %A, align 1
  %matins4 = insertelement <4 x i8> %5, i8 %conv3, i64 2
  store <4 x i8> %matins4, ptr %A, align 1
  %6 = load i32, ptr %d.addr, align 4, !tbaa !5
  %conv5 = trunc i32 %6 to i8
  %7 = load <4 x i8>, ptr %A, align 1
  %matins6 = insertelement <4 x i8> %7, i8 %conv5, i64 3
  store <4 x i8> %matins6, ptr %A, align 1
  %8 = load i32, ptr %x.addr, align 4, !tbaa !5
  %conv7 = trunc i32 %8 to i8
  %9 = load <4 x i8>, ptr %B, align 1
  %matins8 = insertelement <4 x i8> %9, i8 %conv7, i64 0
  store <4 x i8> %matins8, ptr %B, align 1
  %10 = load i32, ptr %y.addr, align 4, !tbaa !5
  %conv9 = trunc i32 %10 to i8
  %11 = load <4 x i8>, ptr %B, align 1
  %matins10 = insertelement <4 x i8> %11, i8 %conv9, i64 1
  store <4 x i8> %matins10, ptr %B, align 1
  %12 = load i32, ptr %z.addr, align 4, !tbaa !5
  %conv11 = trunc i32 %12 to i8
  %13 = load <4 x i8>, ptr %B, align 1
  %matins12 = insertelement <4 x i8> %13, i8 %conv11, i64 2
  store <4 x i8> %matins12, ptr %B, align 1
  %14 = load i32, ptr %w.addr, align 4, !tbaa !5
  %conv13 = trunc i32 %14 to i8
  %15 = load <4 x i8>, ptr %B, align 1
  %matins14 = insertelement <4 x i8> %15, i8 %conv13, i64 3
  store <4 x i8> %matins14, ptr %B, align 1
  %16 = load <4 x i8>, ptr %A, align 1, !tbaa !9
  %17 = load <4 x i8>, ptr %B, align 1, !tbaa !9
  %18 = call <4 x i8> @llvm.matrix.multiply.v4i8.v4i8.v4i8(<4 x i8> %16, <4 x i8> %17, i32 2, i32 2, i32 2)
  store <4 x i8> %18, ptr %P, align 1, !tbaa !9
  %19 = load <4 x i8>, ptr %P, align 1, !tbaa !9
  %matrixext = extractelement <4 x i8> %19, i64 0
  %conv15 = zext i8 %matrixext to i32
  %20 = load <4 x i8>, ptr %P, align 1, !tbaa !9
  %matrixext16 = extractelement <4 x i8> %20, i64 1
  %conv17 = zext i8 %matrixext16 to i32
  %mul = mul i32 3, %conv17
  %add = add i32 %conv15, %mul
  %21 = load <4 x i8>, ptr %P, align 1, !tbaa !9
  %matrixext18 = extractelement <4 x i8> %21, i64 2
  %conv19 = zext i8 %matrixext18 to i32
  %mul20 = mul i32 5, %conv19
  %add21 = add i32 %add, %mul20
  %22 = load <4 x i8>, ptr %P, align 1, !tbaa !9
  %matrixext22 = extractelement <4 x i8> %22, i64 3
  %conv23 = zext i8 %matrixext22 to i32
  %mul24 = mul i32 7, %conv23
  %add25 = add i32 %add21, %mul24
  ret i32 %add25
}

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare <4 x i8> @llvm.matrix.multiply.v4i8.v4i8.v4i8(<4 x i8>, <4 x i8>, i32 immarg, i32 immarg, i32 immarg) #1

; Function Attrs: nounwind uwtable
define dso_local i32 @matrix_transpose(i32 noundef %a, i32 noundef %b, i32 noundef %c, i32 noundef %d, i32 noundef %e, i32 noundef %f) #0 {
entry:
  %a.addr = alloca i32, align 4
  %b.addr = alloca i32, align 4
  %c.addr = alloca i32, align 4
  %d.addr = alloca i32, align 4
  %e.addr = alloca i32, align 4
  %f.addr = alloca i32, align 4
  %A = alloca [6 x i8], align 1
  %T = alloca [6 x i8], align 1
  store i32 %a, ptr %a.addr, align 4, !tbaa !5
  store i32 %b, ptr %b.addr, align 4, !tbaa !5
  store i32 %c, ptr %c.addr, align 4, !tbaa !5
  store i32 %d, ptr %d.addr, align 4, !tbaa !5
  store i32 %e, ptr %e.addr, align 4, !tbaa !5
  store i32 %f, ptr %f.addr, align 4, !tbaa !5
  %0 = load i32, ptr %a.addr, align 4, !tbaa !5
  %conv = trunc i32 %0 to i8
  %1 = load <6 x i8>, ptr %A, align 1
  %matins = insertelement <6 x i8> %1, i8 %conv, i64 0
  store <6 x i8> %matins, ptr %A, align 1
  %2 = load i32, ptr %b.addr, align 4, !tbaa !5
  %conv1 = trunc i32 %2 to i8
  %3 = load <6 x i8>, ptr %A, align 1
  %matins2 = insertelement <6 x i8> %3, i8 %conv1, i64 1
  store <6 x i8> %matins2, ptr %A, align 1
  %4 = load i32, ptr %c.addr, align 4, !tbaa !5
  %conv3 = trunc i32 %4 to i8
  %5 = load <6 x i8>, ptr %A, align 1
  %matins4 = insertelement <6 x i8> %5, i8 %conv3, i64 2
  store <6 x i8> %matins4, ptr %A, align 1
  %6 = load i32, ptr %d.addr, align 4, !tbaa !5
  %conv5 = trunc i32 %6 to i8
  %7 = load <6 x i8>, ptr %A, align 1
  %matins6 = insertelement <6 x i8> %7, i8 %conv5, i64 3
  store <6 x i8> %matins6, ptr %A, align 1
  %8 = load i32, ptr %e.addr, align 4, !tbaa !5
  %conv7 = trunc i32 %8 to i8
  %9 = load <6 x i8>, ptr %A, align 1
  %matins8 = insertelement <6 x i8> %9, i8 %conv7, i64 4
  store <6 x i8> %matins8, ptr %A, align 1
  %10 = load i32, ptr %f.addr, align 4, !tbaa !5
  %conv9 = trunc i32 %10 to i8
  %11 = load <6 x i8>, ptr %A, align 1
  %matins10 = insertelement <6 x i8> %11, i8 %conv9, i64 5
  store <6 x i8> %matins10, ptr %A, align 1
  %12 = load <6 x i8>, ptr %A, align 1, !tbaa !9
  %13 = call <6 x i8> @llvm.matrix.transpose.v6i8(<6 x i8> %12, i32 2, i32 3)
  store <6 x i8> %13, ptr %T, align 1, !tbaa !9
  %14 = load <6 x i8>, ptr %T, align 1, !tbaa !9
  %matrixext = extractelement <6 x i8> %14, i64 0
  %conv11 = zext i8 %matrixext to i32
  %15 = load <6 x i8>, ptr %T, align 1, !tbaa !9
  %matrixext12 = extractelement <6 x i8> %15, i64 1
  %conv13 = zext i8 %matrixext12 to i32
  %mul = mul i32 2, %conv13
  %add = add i32 %conv11, %mul
  %16 = load <6 x i8>, ptr %T, align 1, !tbaa !9
  %matrixext14 = extractelement <6 x i8> %16, i64 2
  %conv15 = zext i8 %matrixext14 to i32
  %mul16 = mul i32 3, %conv15
  %add17 = add i32 %add, %mul16
  %17 = load <6 x i8>, ptr %T, align 1, !tbaa !9
  %matrixext18 = extractelement <6 x i8> %17, i64 3
  %conv19 = zext i8 %matrixext18 to i32
  %mul20 = mul i32 4, %conv19
  %add21 = add i32 %add17, %mul20
  %18 = load <6 x i8>, ptr %T, align 1, !tbaa !9
  %matrixext22 = extractelement <6 x i8> %18, i64 4
  %conv23 = zext i8 %matrixext22 to i32
  %mul24 = mul i32 5, %conv23
  %add25 = add i32 %add21, %mul24
  %19 = load <6 x i8>, ptr %T, align 1, !tbaa !9
  %matrixext26 = extractelement <6 x i8> %19, i64 5
  %conv27 = zext i8 %matrixext26 to i32
  %mul28 = mul i32 6, %conv27
  %add29 = add i32 %add25, %mul28
  ret i32 %add29
}

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare <6 x i8> @llvm.matrix.transpose.v6i8(<6 x i8>, i32 immarg, i32 immarg) #1

; Function Attrs: nounwind uwtable
define dso_local i32 @matrix_chain(i32 noundef %a, i32 noundef %b, i32 noundef %c, i32 noundef %d, i32 noundef %x, i32 noundef %y) #0 {
entry:
  %a.addr = alloca i32, align 4
  %b.addr = alloca i32, align 4
  %c.addr = alloca i32, align 4
  %d.addr = alloca i32, align 4
  %x.addr = alloca i32, align 4
  %y.addr = alloca i32, align 4
  %A = alloca [4 x i8], align 1
  %B = alloca [2 x i8], align 1
  %P = alloca [2 x i8], align 1
  store i32 %a, ptr %a.addr, align 4, !tbaa !5
  store i32 %b, ptr %b.addr, align 4, !tbaa !5
  store i32 %c, ptr %c.addr, align 4, !tbaa !5
  store i32 %d, ptr %d.addr, align 4, !tbaa !5
  store i32 %x, ptr %x.addr, align 4, !tbaa !5
  store i32 %y, ptr %y.addr, align 4, !tbaa !5
  %0 = load i32, ptr %a.addr, align 4, !tbaa !5
  %conv = trunc i32 %0 to i8
  %1 = load <4 x i8>, ptr %A, align 1
  %matins = insertelement <4 x i8> %1, i8 %conv, i64 0
  store <4 x i8> %matins, ptr %A, align 1
  %2 = load i32, ptr %b.addr, align 4, !tbaa !5
  %conv1 = trunc i32 %2 to i8
  %3 = load <4 x i8>, ptr %A, align 1
  %matins2 = insertelement <4 x i8> %3, i8 %conv1, i64 1
  store <4 x i8> %matins2, ptr %A, align 1
  %4 = load i32, ptr %c.addr, align 4, !tbaa !5
  %conv3 = trunc i32 %4 to i8
  %5 = load <4 x i8>, ptr %A, align 1
  %matins4 = insertelement <4 x i8> %5, i8 %conv3, i64 2
  store <4 x i8> %matins4, ptr %A, align 1
  %6 = load i32, ptr %d.addr, align 4, !tbaa !5
  %conv5 = trunc i32 %6 to i8
  %7 = load <4 x i8>, ptr %A, align 1
  %matins6 = insertelement <4 x i8> %7, i8 %conv5, i64 3
  store <4 x i8> %matins6, ptr %A, align 1
  %8 = load i32, ptr %x.addr, align 4, !tbaa !5
  %conv7 = trunc i32 %8 to i8
  %9 = load <2 x i8>, ptr %B, align 1
  %matins8 = insertelement <2 x i8> %9, i8 %conv7, i64 0
  store <2 x i8> %matins8, ptr %B, align 1
  %10 = load i32, ptr %y.addr, align 4, !tbaa !5
  %conv9 = trunc i32 %10 to i8
  %11 = load <2 x i8>, ptr %B, align 1
  %matins10 = insertelement <2 x i8> %11, i8 %conv9, i64 1
  store <2 x i8> %matins10, ptr %B, align 1
  %12 = load <4 x i8>, ptr %A, align 1, !tbaa !9
  %13 = call <4 x i8> @llvm.matrix.transpose.v4i8(<4 x i8> %12, i32 2, i32 2)
  %14 = load <2 x i8>, ptr %B, align 1, !tbaa !9
  %15 = call <2 x i8> @llvm.matrix.multiply.v2i8.v4i8.v2i8(<4 x i8> %13, <2 x i8> %14, i32 2, i32 2, i32 1)
  store <2 x i8> %15, ptr %P, align 1, !tbaa !9
  %16 = load <2 x i8>, ptr %P, align 1, !tbaa !9
  %matrixext = extractelement <2 x i8> %16, i64 0
  %conv11 = zext i8 %matrixext to i32
  %17 = load <2 x i8>, ptr %P, align 1, !tbaa !9
  %matrixext12 = extractelement <2 x i8> %17, i64 1
  %conv13 = zext i8 %matrixext12 to i32
  %shl = shl i32 %conv13, 8
  %or = or i32 %conv11, %shl
  ret i32 %or
}

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare <4 x i8> @llvm.matrix.transpose.v4i8(<4 x i8>, i32 immarg, i32 immarg) #1

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare <2 x i8> @llvm.matrix.multiply.v2i8.v4i8.v2i8(<4 x i8>, <2 x i8>, i32 immarg, i32 immarg, i32 immarg) #1

attributes #0 = { nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { nocallback nofree nosync nounwind speculatable willreturn memory(none) }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
!5 = !{!6, !6, i64 0}
!6 = !{!"int", !7, i64 0}
!7 = !{!"omnipotent char", !8, i64 0}
!8 = !{!"Simple C/C++ TBAA"}
!9 = !{!7, !7, i64 0}
