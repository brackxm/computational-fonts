; ModuleID = 'tiny-expression.c'
source_filename = "tiny-expression.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local range(i32 0, 262144) i32 @tiny_expression(i16 noundef signext %0, i16 noundef signext %1, i16 noundef signext %2, i16 noundef signext %3, i32 noundef %4) local_unnamed_addr #0 {
  %6 = insertelement <8 x i16> <i16 poison, i16 poison, i16 poison, i16 poison, i16 0, i16 0, i16 0, i16 0>, i16 %0, i64 0
  %7 = insertelement <8 x i16> %6, i16 %1, i64 1
  %8 = insertelement <8 x i16> %7, i16 %2, i64 2
  %9 = insertelement <8 x i16> %8, i16 %3, i64 3
  %10 = and i32 %4, 3
  %11 = lshr i32 %4, 2
  %12 = and i32 %11, 7
  %13 = lshr i32 %4, 5
  %14 = and i32 %13, 7
  %15 = extractelement <8 x i16> %9, i32 %12
  %16 = extractelement <8 x i16> %9, i32 %14
  %17 = tail call { i16, i1 } @llvm.sadd.with.overflow.i16(i16 %15, i16 %16)
  %18 = extractvalue { i16, i1 } %17, 1
  %19 = select i1 %18, i32 2, i32 0
  %20 = tail call { i16, i1 } @llvm.ssub.with.overflow.i16(i16 %15, i16 %16)
  %21 = extractvalue { i16, i1 } %20, 1
  %22 = select i1 %21, i32 2, i32 0
  %23 = tail call { i16, i1 } @llvm.smul.with.overflow.i16(i16 %15, i16 %16)
  %24 = extractvalue { i16, i1 } %23, 1
  %25 = select i1 %24, i32 2, i32 0
  %26 = icmp eq i16 %16, 0
  %27 = icmp eq i16 %15, -32768
  %28 = icmp eq i16 %16, -1
  %29 = and i1 %27, %28
  %30 = select i1 %29, i32 2, i32 0
  %31 = select i1 %26, i32 1, i32 %30
  %32 = icmp samesign ult i32 %10, 2
  br i1 %32, label %33, label %38

33:                                               ; preds = %5
  %34 = extractvalue { i16, i1 } %20, 0
  %35 = extractvalue { i16, i1 } %17, 0
  %36 = icmp eq i32 %10, 0
  %37 = select i1 %36, i16 %35, i16 %34
  br label %45

38:                                               ; preds = %5
  %39 = extractvalue { i16, i1 } %23, 0
  %40 = icmp eq i32 %31, 0
  %41 = select i1 %40, i16 %16, i16 1
  %42 = sdiv i16 %15, %41
  %43 = icmp eq i32 %10, 2
  %44 = select i1 %43, i16 %39, i16 %42
  br label %45

45:                                               ; preds = %38, %33
  %46 = phi i16 [ %37, %33 ], [ %44, %38 ]
  switch i32 %12, label %53 [
    i32 7, label %47
    i32 3, label %47
    i32 2, label %47
    i32 1, label %47
    i32 0, label %47
  ]

47:                                               ; preds = %45, %45, %45, %45, %45
  %48 = icmp eq i32 %10, 0
  %49 = select i1 %48, i32 %19, i32 %22
  %50 = icmp eq i32 %10, 2
  %51 = select i1 %50, i32 %25, i32 %31
  %52 = select i1 %32, i32 %49, i32 %51
  switch i32 %14, label %53 [
    i32 7, label %54
    i32 3, label %54
    i32 2, label %54
    i32 1, label %54
    i32 0, label %54
  ]

53:                                               ; preds = %47, %45
  br label %54

54:                                               ; preds = %47, %47, %47, %47, %47, %53
  %55 = phi i32 [ 3, %53 ], [ %52, %47 ], [ %52, %47 ], [ %52, %47 ], [ %52, %47 ], [ %52, %47 ]
  %56 = insertelement <8 x i16> %9, i16 %46, i64 4
  %57 = lshr i32 %4, 8
  %58 = and i32 %57, 3
  %59 = lshr i32 %4, 10
  %60 = and i32 %59, 7
  %61 = lshr i32 %4, 13
  %62 = and i32 %61, 7
  %63 = extractelement <8 x i16> %56, i32 %60
  %64 = extractelement <8 x i16> %56, i32 %62
  %65 = tail call { i16, i1 } @llvm.sadd.with.overflow.i16(i16 %63, i16 %64)
  %66 = extractvalue { i16, i1 } %65, 1
  %67 = select i1 %66, i32 2, i32 0
  %68 = tail call { i16, i1 } @llvm.ssub.with.overflow.i16(i16 %63, i16 %64)
  %69 = extractvalue { i16, i1 } %68, 1
  %70 = select i1 %69, i32 2, i32 0
  %71 = tail call { i16, i1 } @llvm.smul.with.overflow.i16(i16 %63, i16 %64)
  %72 = extractvalue { i16, i1 } %71, 1
  %73 = select i1 %72, i32 2, i32 0
  %74 = icmp eq i16 %64, 0
  %75 = icmp eq i16 %63, -32768
  %76 = icmp eq i16 %64, -1
  %77 = and i1 %75, %76
  %78 = select i1 %77, i32 2, i32 0
  %79 = select i1 %74, i32 1, i32 %78
  %80 = icmp samesign ult i32 %58, 2
  br i1 %80, label %88, label %81

81:                                               ; preds = %54
  %82 = extractvalue { i16, i1 } %71, 0
  %83 = icmp eq i32 %79, 0
  %84 = select i1 %83, i16 %64, i16 1
  %85 = sdiv i16 %63, %84
  %86 = icmp eq i32 %58, 2
  %87 = select i1 %86, i16 %82, i16 %85
  br label %93

88:                                               ; preds = %54
  %89 = extractvalue { i16, i1 } %68, 0
  %90 = extractvalue { i16, i1 } %65, 0
  %91 = icmp eq i32 %58, 0
  %92 = select i1 %91, i16 %90, i16 %89
  br label %93

93:                                               ; preds = %88, %81
  %94 = phi i16 [ %92, %88 ], [ %87, %81 ]
  switch i32 %60, label %101 [
    i32 7, label %95
    i32 4, label %95
    i32 3, label %95
    i32 2, label %95
    i32 1, label %95
    i32 0, label %95
  ]

95:                                               ; preds = %93, %93, %93, %93, %93, %93
  %96 = icmp eq i32 %58, 0
  %97 = select i1 %96, i32 %67, i32 %70
  %98 = icmp eq i32 %58, 2
  %99 = select i1 %98, i32 %73, i32 %79
  %100 = select i1 %80, i32 %97, i32 %99
  switch i32 %62, label %101 [
    i32 7, label %102
    i32 4, label %102
    i32 3, label %102
    i32 2, label %102
    i32 1, label %102
    i32 0, label %102
  ]

101:                                              ; preds = %95, %93
  br label %102

102:                                              ; preds = %95, %95, %95, %95, %95, %95, %101
  %103 = phi i32 [ 3, %101 ], [ %100, %95 ], [ %100, %95 ], [ %100, %95 ], [ %100, %95 ], [ %100, %95 ], [ %100, %95 ]
  %104 = insertelement <8 x i16> %56, i16 %94, i64 5
  %105 = lshr i32 %4, 16
  %106 = and i32 %105, 3
  %107 = lshr i32 %4, 18
  %108 = and i32 %107, 7
  %109 = lshr i32 %4, 21
  %110 = and i32 %109, 7
  %111 = extractelement <8 x i16> %104, i32 %108
  %112 = extractelement <8 x i16> %104, i32 %110
  %113 = tail call { i16, i1 } @llvm.sadd.with.overflow.i16(i16 %111, i16 %112)
  %114 = extractvalue { i16, i1 } %113, 1
  %115 = select i1 %114, i32 2, i32 0
  %116 = tail call { i16, i1 } @llvm.ssub.with.overflow.i16(i16 %111, i16 %112)
  %117 = extractvalue { i16, i1 } %116, 1
  %118 = select i1 %117, i32 2, i32 0
  %119 = tail call { i16, i1 } @llvm.smul.with.overflow.i16(i16 %111, i16 %112)
  %120 = extractvalue { i16, i1 } %119, 1
  %121 = select i1 %120, i32 2, i32 0
  %122 = icmp eq i16 %112, 0
  %123 = icmp eq i16 %111, -32768
  %124 = icmp eq i16 %112, -1
  %125 = and i1 %123, %124
  %126 = select i1 %125, i32 2, i32 0
  %127 = select i1 %122, i32 1, i32 %126
  %128 = icmp samesign ult i32 %106, 2
  br i1 %128, label %136, label %129

129:                                              ; preds = %102
  %130 = extractvalue { i16, i1 } %119, 0
  %131 = icmp eq i32 %127, 0
  %132 = select i1 %131, i16 %112, i16 1
  %133 = sdiv i16 %111, %132
  %134 = icmp eq i32 %106, 2
  %135 = select i1 %134, i16 %130, i16 %133
  br label %141

136:                                              ; preds = %102
  %137 = extractvalue { i16, i1 } %116, 0
  %138 = extractvalue { i16, i1 } %113, 0
  %139 = icmp eq i32 %106, 0
  %140 = select i1 %139, i16 %138, i16 %137
  br label %141

141:                                              ; preds = %136, %129
  %142 = phi i16 [ %140, %136 ], [ %135, %129 ]
  %143 = icmp eq i32 %108, 6
  br i1 %143, label %151, label %144

144:                                              ; preds = %141
  %145 = icmp eq i32 %106, 0
  %146 = select i1 %145, i32 %115, i32 %118
  %147 = icmp eq i32 %106, 2
  %148 = select i1 %147, i32 %121, i32 %127
  %149 = select i1 %128, i32 %146, i32 %148
  %150 = icmp eq i32 %110, 6
  br i1 %150, label %151, label %152

151:                                              ; preds = %144, %141
  br label %152

152:                                              ; preds = %144, %151
  %153 = phi i32 [ 3, %151 ], [ %149, %144 ]
  %154 = icmp ult i32 %4, 16777216
  %155 = select i1 %154, i32 %55, i32 3
  %156 = icmp eq i32 %155, 0
  %157 = select i1 %156, i32 %103, i32 %155
  %158 = icmp eq i32 %157, 0
  %159 = select i1 %158, i32 %153, i32 %157
  %160 = shl nuw nsw i32 %159, 16
  %161 = icmp eq i32 %159, 0
  %162 = zext i16 %142 to i32
  %163 = select i1 %161, i32 %162, i32 0
  %164 = or disjoint i32 %163, %160
  ret i32 %164
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare { i16, i1 } @llvm.sadd.with.overflow.i16(i16, i16) #1

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare { i16, i1 } @llvm.ssub.with.overflow.i16(i16, i16) #1

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare { i16, i1 } @llvm.smul.with.overflow.i16(i16, i16) #1

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none) }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
