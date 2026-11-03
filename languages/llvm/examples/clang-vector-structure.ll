; ModuleID = 'languages/llvm/examples/vector-structure.c'
source_filename = "languages/llvm/examples/vector-structure.c"
target datalayout = "e-m:o-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx15.0.0"

; Function Attrs: noinline nounwind ssp uwtable(sync)
define i32 @shape_mix(i32 noundef %0, i32 noundef %1, i32 noundef %2, i32 noundef %3) #0 {
  %5 = alloca i32, align 4
  %6 = alloca i32, align 4
  %7 = alloca i32, align 4
  %8 = alloca i32, align 4
  %9 = alloca <4 x i32>, align 16
  %10 = alloca <4 x i32>, align 16
  %11 = alloca <2 x i32>, align 8
  %12 = alloca <4 x i32>, align 16
  %13 = alloca <2 x i32>, align 8
  store i32 %0, ptr %5, align 4
  store i32 %1, ptr %6, align 4
  store i32 %2, ptr %7, align 4
  store i32 %3, ptr %8, align 4
  %14 = load i32, ptr %5, align 4
  %15 = insertelement <4 x i32> poison, i32 %14, i32 0
  %16 = load i32, ptr %6, align 4
  %17 = insertelement <4 x i32> %15, i32 %16, i32 1
  %18 = load i32, ptr %7, align 4
  %19 = insertelement <4 x i32> %17, i32 %18, i32 2
  %20 = load i32, ptr %8, align 4
  %21 = insertelement <4 x i32> %19, i32 %20, i32 3
  store <4 x i32> %21, ptr %9, align 16
  %22 = load <4 x i32>, ptr %9, align 16
  %23 = call <4 x i32> @llvm.vector.reverse.v4i32(<4 x i32> noundef %22)
  %24 = load <4 x i32>, ptr %9, align 16
  %25 = call <4 x i32> @llvm.vector.splice.v4i32(<4 x i32> noundef %23, <4 x i32> noundef %24, i32 noundef -1)
  store <4 x i32> %25, ptr %10, align 16
  %26 = load <4 x i32>, ptr %10, align 16
  %27 = call <2 x i32> @llvm.vector.extract.v2i32.v4i32(<4 x i32> noundef %26, i64 noundef 2)
  store <2 x i32> %27, ptr %11, align 8
  %28 = load <2 x i32>, ptr %11, align 8
  %29 = load <2 x i32>, ptr %11, align 8
  %30 = call <4 x i32> @llvm.vector.interleave2.v4i32(<2 x i32> noundef %28, <2 x i32> noundef %29)
  store <4 x i32> %30, ptr %12, align 16
  %31 = load <4 x i32>, ptr %12, align 16
  %32 = load i32, ptr %7, align 4
  %33 = insertelement <2 x i32> poison, i32 %32, i32 0
  %34 = load i32, ptr %8, align 4
  %35 = insertelement <2 x i32> %33, i32 %34, i32 1
  store <2 x i32> %35, ptr %13, align 8
  %36 = load <2 x i32>, ptr %13, align 8
  %37 = call <4 x i32> @llvm.vector.insert.v4i32.v2i32(<4 x i32> noundef %31, <2 x i32> noundef %36, i64 noundef 2)
  store <4 x i32> %37, ptr %12, align 16
  %38 = load <4 x i32>, ptr %12, align 16
  %39 = extractelement <4 x i32> %38, i32 0
  %40 = load <4 x i32>, ptr %12, align 16
  %41 = extractelement <4 x i32> %40, i32 1
  %42 = mul i32 %41, 3
  %43 = add i32 %39, %42
  %44 = load <4 x i32>, ptr %12, align 16
  %45 = extractelement <4 x i32> %44, i32 2
  %46 = mul i32 %45, 5
  %47 = add i32 %43, %46
  %48 = load <4 x i32>, ptr %12, align 16
  %49 = extractelement <4 x i32> %48, i32 3
  %50 = mul i32 %49, 7
  %51 = add i32 %47, %50
  %52 = load <4 x i32>, ptr %10, align 16
  %53 = extractelement <4 x i32> %52, i32 0
  %54 = mul i32 %53, 13
  %55 = add i32 %51, %54
  ret i32 %55
}

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(none)
declare <4 x i32> @llvm.vector.splice.v4i32(<4 x i32>, <4 x i32>, i32 immarg) #1

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(none)
declare <4 x i32> @llvm.vector.reverse.v4i32(<4 x i32>) #1

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare <2 x i32> @llvm.vector.extract.v2i32.v4i32(<4 x i32>, i64 immarg) #2

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(none)
declare <4 x i32> @llvm.vector.interleave2.v4i32(<2 x i32>, <2 x i32>) #1

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare <4 x i32> @llvm.vector.insert.v4i32.v2i32(<4 x i32>, <2 x i32>, i64 immarg) #2

attributes #0 = { noinline nounwind ssp uwtable(sync) "frame-pointer"="non-leaf" "no-trapping-math"="true" "probe-stack"="__chkstk_darwin" "stack-protector-buffer-size"="8" "target-cpu"="apple-m1" "target-features"="+aes,+altnzcv,+bti,+ccdp,+ccidx,+complxnum,+crc,+dit,+dotprod,+flagm,+fp-armv8,+fp16fml,+fptoint,+fullfp16,+jsconv,+lse,+neon,+pauth,+perfmon,+predres,+ras,+rcpc,+rdm,+sb,+sha2,+sha3,+specrestrict,+ssbs,+v8.1a,+v8.2a,+v8.3a,+v8.4a,+v8.5a,+v8a,+zcm,+zcz" }
attributes #1 = { nocallback nofree nosync nounwind willreturn memory(none) }
attributes #2 = { nocallback nofree nosync nounwind speculatable willreturn memory(none) }

!llvm.module.flags = !{!0, !1, !2, !3, !4}
!llvm.ident = !{!5}

!0 = !{i32 2, !"SDK Version", [2 x i32] [i32 26, i32 2]}
!1 = !{i32 1, !"wchar_size", i32 4}
!2 = !{i32 8, !"PIC Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 1}
!4 = !{i32 7, !"frame-pointer", i32 1}
!5 = !{!"Apple clang version 17.0.0 (clang-1700.6.4.2)"}
