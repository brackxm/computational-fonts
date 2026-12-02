; ModuleID = 'main'
source_filename = "main"
target datalayout = "e-m:e-p:32:32-p10:8:8-p20:8:8-i64:64-i128:128-n32:64-S128-ni:1:10:20"
target triple = "wasm32-unknown-unknown"

@llvm.used = appending global [6 x ptr] [ptr @_initialize, ptr @fmaximum, ptr @fmaximumf, ptr @fminimum, ptr @fminimumf, ptr @run], section "llvm.metadata"

; Function Attrs: mustprogress nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none)
declare i32 @llvm.umin.i32(i32, i32) #0

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define double @fminimum(double %x, double %y) #1 {
entry:
  %.cast.i.i = bitcast double %x to i64
  %.cast2.i.i = bitcast double %y to i64
  %0 = icmp sgt i64 %.cast.i.i, 9218868437227405312
  br i1 %0, label %runtime.minimumFloat64.exit, label %switch.next.i.i

switch.next.i.i:                                  ; preds = %entry
  %1 = icmp sgt i64 %.cast2.i.i, 9218868437227405312
  br i1 %1, label %runtime.minimumFloat64.exit, label %switch.next2.i.i

switch.next2.i.i:                                 ; preds = %switch.next.i.i
  %2 = icmp slt i64 %.cast.i.i, 0
  %3 = xor i64 %.cast.i.i, 9223372036854775807
  %spec.select.i.i = select i1 %2, i64 %3, i64 %.cast.i.i
  %4 = icmp slt i64 %.cast2.i.i, 0
  %5 = xor i64 %.cast2.i.i, 9223372036854775807
  %6 = select i1 %4, i64 %5, i64 %.cast2.i.i
  %.not.i.i = icmp sgt i64 %spec.select.i.i, %6
  %y.x.i.i = select i1 %.not.i.i, double %y, double %x
  br label %runtime.minimumFloat64.exit

runtime.minimumFloat64.exit:                      ; preds = %entry, %switch.next.i.i, %switch.next2.i.i
  %common.ret.op.i.i = phi double [ %y, %switch.next.i.i ], [ %x, %entry ], [ %y.x.i.i, %switch.next2.i.i ]
  ret double %common.ret.op.i.i
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define float @fminimumf(float %x, float %y) #2 {
entry:
  %.cast.i.i = bitcast float %x to i32
  %.cast2.i.i = bitcast float %y to i32
  %0 = icmp sgt i32 %.cast.i.i, 2139095040
  br i1 %0, label %runtime.minimumFloat32.exit, label %switch.next.i.i

switch.next.i.i:                                  ; preds = %entry
  %1 = icmp sgt i32 %.cast2.i.i, 2139095040
  br i1 %1, label %runtime.minimumFloat32.exit, label %switch.next2.i.i

switch.next2.i.i:                                 ; preds = %switch.next.i.i
  %2 = icmp slt i32 %.cast.i.i, 0
  %3 = xor i32 %.cast.i.i, 2147483647
  %spec.select.i.i = select i1 %2, i32 %3, i32 %.cast.i.i
  %4 = icmp slt i32 %.cast2.i.i, 0
  %5 = xor i32 %.cast2.i.i, 2147483647
  %6 = select i1 %4, i32 %5, i32 %.cast2.i.i
  %.not.i.i = icmp sgt i32 %spec.select.i.i, %6
  %y.x.i.i = select i1 %.not.i.i, float %y, float %x
  br label %runtime.minimumFloat32.exit

runtime.minimumFloat32.exit:                      ; preds = %entry, %switch.next.i.i, %switch.next2.i.i
  %common.ret.op.i.i = phi float [ %y, %switch.next.i.i ], [ %x, %entry ], [ %y.x.i.i, %switch.next2.i.i ]
  ret float %common.ret.op.i.i
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define double @fmaximum(double %x, double %y) #3 {
entry:
  %.cast.i.i = bitcast double %x to i64
  %.cast6.i.i = bitcast double %y to i64
  %0 = icmp slt i64 %.cast.i.i, 0
  %1 = xor i64 %.cast.i.i, 9223372036854775807
  %spec.select.i.i = select i1 %0, i64 %1, i64 %.cast.i.i
  %2 = icmp slt i64 %.cast6.i.i, 0
  %3 = xor i64 %.cast6.i.i, 9223372036854775807
  %4 = select i1 %2, i64 %3, i64 %.cast6.i.i
  %5 = icmp slt i64 %spec.select.i.i, -9218868437227405313
  br i1 %5, label %runtime.maximumFloat64.exit, label %switch.next.i.i

switch.next.i.i:                                  ; preds = %entry
  %6 = icmp slt i64 %4, -9218868437227405313
  br i1 %6, label %runtime.maximumFloat64.exit, label %switch.next4.i.i

switch.next4.i.i:                                 ; preds = %switch.next.i.i
  %.not.i.i = icmp slt i64 %spec.select.i.i, %4
  %y.x.i.i = select i1 %.not.i.i, double %y, double %x
  br label %runtime.maximumFloat64.exit

runtime.maximumFloat64.exit:                      ; preds = %entry, %switch.next.i.i, %switch.next4.i.i
  %common.ret.op.i.i = phi double [ %y, %switch.next.i.i ], [ %x, %entry ], [ %y.x.i.i, %switch.next4.i.i ]
  ret double %common.ret.op.i.i
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define float @fmaximumf(float %x, float %y) #4 {
entry:
  %.cast.i.i = bitcast float %x to i32
  %.cast6.i.i = bitcast float %y to i32
  %0 = icmp slt i32 %.cast.i.i, 0
  %1 = xor i32 %.cast.i.i, 2147483647
  %spec.select.i.i = select i1 %0, i32 %1, i32 %.cast.i.i
  %2 = icmp slt i32 %.cast6.i.i, 0
  %3 = xor i32 %.cast6.i.i, 2147483647
  %4 = select i1 %2, i32 %3, i32 %.cast6.i.i
  %5 = icmp slt i32 %spec.select.i.i, -2139095041
  br i1 %5, label %runtime.maximumFloat32.exit, label %switch.next.i.i

switch.next.i.i:                                  ; preds = %entry
  %6 = icmp slt i32 %4, -2139095041
  br i1 %6, label %runtime.maximumFloat32.exit, label %switch.next4.i.i

switch.next4.i.i:                                 ; preds = %switch.next.i.i
  %.not.i.i = icmp slt i32 %spec.select.i.i, %4
  %y.x.i.i = select i1 %.not.i.i, float %y, float %x
  br label %runtime.maximumFloat32.exit

runtime.maximumFloat32.exit:                      ; preds = %entry, %switch.next.i.i, %switch.next4.i.i
  %common.ret.op.i.i = phi float [ %y, %switch.next.i.i ], [ %x, %entry ], [ %y.x.i.i, %switch.next4.i.i ]
  ret float %common.ret.op.i.i
}

; Function Attrs: nounwind
define void @_initialize() #5 {
entry:
  tail call void @__wasm_call_ctors() #8
  ret void
}

declare void @__wasm_call_ctors() local_unnamed_addr #6

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define i64 @run(i64 %first, i64 %last) #7 {
entry:
  %0 = trunc i64 %first to i16
  %1 = tail call i16 @llvm.smax.i16(i16 %0, i16 -200)
  %2 = tail call i16 @llvm.smin.i16(i16 %1, i16 500)
  %narrow.i = add nsw i16 %2, 250
  %3 = udiv i16 %narrow.i, 100
  %4 = zext nneg i16 %3 to i32
  %5 = sub nuw nsw i32 7, %4
  %6 = trunc nuw nsw i32 %5 to i8
  %7 = shl nsw i8 -1, %6
  %8 = xor i8 %6, 7
  %9 = lshr i8 -1, %8
  %10 = and i8 %9, %7
  %11 = zext i8 %10 to i64
  %12 = tail call i64 @llvm.fshl.i64(i64 %last, i64 %first, i64 48)
  %13 = lshr i64 %last, 16
  %14 = trunc i64 %12 to i16
  %15 = tail call i16 @llvm.smax.i16(i16 %14, i16 -200)
  %16 = tail call i16 @llvm.smin.i16(i16 %15, i16 500)
  %narrow.i1.1 = add nsw i16 %16, 250
  %17 = udiv i16 %narrow.i1.1, 100
  %18 = zext nneg i16 %17 to i32
  %19 = sub nuw nsw i32 7, %18
  %20 = tail call i32 @llvm.umin.i32(i32 %19, i32 %5)
  %21 = tail call i32 @llvm.umax.i32(i32 %19, i32 %5)
  %22 = trunc nuw nsw i32 %20 to i8
  %23 = shl nsw i8 -1, %22
  %24 = trunc nuw nsw i32 %21 to i8
  %25 = xor i8 %24, 7
  %26 = lshr i8 -1, %25
  %27 = and i8 %26, %23
  %28 = zext i8 %27 to i64
  %29 = shl nuw nsw i64 %28, 8
  %30 = or disjoint i64 %29, %11
  %31 = tail call i64 @llvm.fshl.i64(i64 %13, i64 %12, i64 48)
  %32 = lshr i64 %last, 32
  %33 = trunc i64 %31 to i16
  %34 = tail call i16 @llvm.smax.i16(i16 %33, i16 -200)
  %35 = tail call i16 @llvm.smin.i16(i16 %34, i16 500)
  %narrow.i1.2 = add nsw i16 %35, 250
  %36 = udiv i16 %narrow.i1.2, 100
  %37 = zext nneg i16 %36 to i32
  %38 = sub nuw nsw i32 7, %37
  %39 = tail call i32 @llvm.umin.i32(i32 %38, i32 %19)
  %40 = tail call i32 @llvm.umax.i32(i32 %38, i32 %19)
  %41 = trunc nuw nsw i32 %39 to i8
  %42 = shl nsw i8 -1, %41
  %43 = trunc nuw nsw i32 %40 to i8
  %44 = xor i8 %43, 7
  %45 = lshr i8 -1, %44
  %46 = and i8 %45, %42
  %47 = zext i8 %46 to i64
  %48 = shl nuw nsw i64 %47, 16
  %49 = or disjoint i64 %48, %30
  %50 = tail call i64 @llvm.fshl.i64(i64 %32, i64 %31, i64 48)
  %51 = lshr i64 %last, 48
  %52 = trunc i64 %50 to i16
  %53 = tail call i16 @llvm.smax.i16(i16 %52, i16 -200)
  %54 = tail call i16 @llvm.smin.i16(i16 %53, i16 500)
  %narrow.i1.3 = add nsw i16 %54, 250
  %55 = udiv i16 %narrow.i1.3, 100
  %56 = zext nneg i16 %55 to i32
  %57 = sub nuw nsw i32 7, %56
  %58 = tail call i32 @llvm.umin.i32(i32 %57, i32 %38)
  %59 = tail call i32 @llvm.umax.i32(i32 %57, i32 %38)
  %60 = trunc nuw nsw i32 %58 to i8
  %61 = shl nsw i8 -1, %60
  %62 = trunc nuw nsw i32 %59 to i8
  %63 = xor i8 %62, 7
  %64 = lshr i8 -1, %63
  %65 = and i8 %64, %61
  %66 = zext i8 %65 to i64
  %67 = shl nuw nsw i64 %66, 24
  %68 = or disjoint i64 %67, %49
  %69 = tail call i64 @llvm.fshl.i64(i64 %51, i64 %50, i64 48)
  %70 = trunc i64 %69 to i16
  %71 = tail call i16 @llvm.smax.i16(i16 %70, i16 -200)
  %72 = tail call i16 @llvm.smin.i16(i16 %71, i16 500)
  %narrow.i1.4 = add nsw i16 %72, 250
  %73 = udiv i16 %narrow.i1.4, 100
  %74 = zext nneg i16 %73 to i32
  %75 = sub nuw nsw i32 7, %74
  %76 = tail call i32 @llvm.umin.i32(i32 %75, i32 %57)
  %77 = tail call i32 @llvm.umax.i32(i32 %75, i32 %57)
  %78 = trunc nuw nsw i32 %76 to i8
  %79 = shl nsw i8 -1, %78
  %80 = trunc nuw nsw i32 %77 to i8
  %81 = xor i8 %80, 7
  %82 = lshr i8 -1, %81
  %83 = and i8 %82, %79
  %84 = zext i8 %83 to i64
  %85 = shl nuw nsw i64 %84, 32
  %86 = or disjoint i64 %85, %68
  %87 = lshr i64 %69, 16
  %88 = trunc i64 %87 to i16
  %89 = tail call i16 @llvm.smax.i16(i16 %88, i16 -200)
  %90 = tail call i16 @llvm.smin.i16(i16 %89, i16 500)
  %narrow.i1.5 = add nsw i16 %90, 250
  %91 = udiv i16 %narrow.i1.5, 100
  %92 = zext nneg i16 %91 to i32
  %93 = sub nuw nsw i32 7, %92
  %94 = tail call i32 @llvm.umin.i32(i32 %93, i32 %75)
  %95 = tail call i32 @llvm.umax.i32(i32 %93, i32 %75)
  %96 = trunc nuw nsw i32 %94 to i8
  %97 = shl nsw i8 -1, %96
  %98 = trunc nuw nsw i32 %95 to i8
  %99 = xor i8 %98, 7
  %100 = lshr i8 -1, %99
  %101 = and i8 %100, %97
  %102 = zext i8 %101 to i64
  %103 = shl nuw nsw i64 %102, 40
  %104 = or i64 %103, %86
  %105 = lshr i64 %69, 32
  %106 = trunc i64 %105 to i16
  %107 = tail call i16 @llvm.smax.i16(i16 %106, i16 -200)
  %108 = tail call i16 @llvm.smin.i16(i16 %107, i16 500)
  %narrow.i1.6 = add nsw i16 %108, 250
  %109 = udiv i16 %narrow.i1.6, 100
  %110 = zext nneg i16 %109 to i32
  %111 = sub nuw nsw i32 7, %110
  %112 = tail call i32 @llvm.umin.i32(i32 %111, i32 %93)
  %113 = tail call i32 @llvm.umax.i32(i32 %111, i32 %93)
  %114 = trunc nuw nsw i32 %112 to i8
  %115 = shl nsw i8 -1, %114
  %116 = trunc nuw nsw i32 %113 to i8
  %117 = xor i8 %116, 7
  %118 = lshr i8 -1, %117
  %119 = and i8 %118, %115
  %120 = zext i8 %119 to i64
  %121 = shl nuw nsw i64 %120, 48
  %122 = or i64 %121, %104
  %123 = lshr i64 %69, 48
  %124 = trunc nuw i64 %123 to i16
  %125 = tail call i16 @llvm.smax.i16(i16 %124, i16 -200)
  %126 = tail call i16 @llvm.smin.i16(i16 %125, i16 500)
  %narrow.i1.7 = add nsw i16 %126, 250
  %127 = udiv i16 %narrow.i1.7, 100
  %128 = zext nneg i16 %127 to i32
  %129 = sub nuw nsw i32 7, %128
  %130 = tail call i32 @llvm.umin.i32(i32 %129, i32 %111)
  %131 = tail call i32 @llvm.umax.i32(i32 %129, i32 %111)
  %132 = trunc nuw nsw i32 %130 to i8
  %133 = shl nsw i8 -1, %132
  %134 = trunc nuw nsw i32 %131 to i8
  %135 = xor i8 %134, 7
  %136 = lshr i8 -1, %135
  %137 = and i8 %136, %133
  %138 = zext i8 %137 to i64
  %139 = shl nuw i64 %138, 56
  %140 = or i64 %139, %122
  ret i64 %140
}

; Function Attrs: mustprogress nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none)
declare i32 @llvm.umax.i32(i32, i32) #0

; Function Attrs: mustprogress nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none)
declare i16 @llvm.smax.i16(i16, i16) #0

; Function Attrs: mustprogress nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none)
declare i16 @llvm.smin.i16(i16, i16) #0

; Function Attrs: mustprogress nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none)
declare i64 @llvm.fshl.i64(i64, i64, i64) #0

attributes #0 = { mustprogress nocallback nocreateundeforpoison nofree nosync nounwind speculatable willreturn memory(none) }
attributes #1 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "target-cpu"="mvp" "target-features"="+nontrapping-fptoint,+sign-ext,-bulk-memory,-multivalue,-reference-types" "wasm-export-name"="fminimum" }
attributes #2 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "target-cpu"="mvp" "target-features"="+nontrapping-fptoint,+sign-ext,-bulk-memory,-multivalue,-reference-types" "wasm-export-name"="fminimumf" }
attributes #3 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "target-cpu"="mvp" "target-features"="+nontrapping-fptoint,+sign-ext,-bulk-memory,-multivalue,-reference-types" "wasm-export-name"="fmaximum" }
attributes #4 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "target-cpu"="mvp" "target-features"="+nontrapping-fptoint,+sign-ext,-bulk-memory,-multivalue,-reference-types" "wasm-export-name"="fmaximumf" }
attributes #5 = { nounwind "target-cpu"="mvp" "target-features"="+nontrapping-fptoint,+sign-ext,-bulk-memory,-multivalue,-reference-types" "wasm-export-name"="_initialize" }
attributes #6 = { "target-cpu"="mvp" "target-features"="+nontrapping-fptoint,+sign-ext,-bulk-memory,-multivalue,-reference-types" "wasm-import-name"="__wasm_call_ctors" }
attributes #7 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "target-cpu"="mvp" "target-features"="+nontrapping-fptoint,+sign-ext,-bulk-memory,-multivalue,-reference-types" "wasm-export-name"="run" }
attributes #8 = { nounwind }
