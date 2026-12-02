; ModuleID = 'main'
source_filename = "main"
target datalayout = "e-m:e-p:32:32-p10:8:8-p20:8:8-i64:64-i128:128-n32:64-S128-ni:1:10:20"
target triple = "wasm32-unknown-unknown"

@llvm.used = appending global [6 x ptr] [ptr @_initialize, ptr @fmaximum, ptr @fmaximumf, ptr @fminimum, ptr @fminimumf, ptr @run], section "llvm.metadata"

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define double @fminimum(double %x, double %y) #0 {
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
define float @fminimumf(float %x, float %y) #1 {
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
define double @fmaximum(double %x, double %y) #2 {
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
define float @fmaximumf(float %x, float %y) #3 {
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
define void @_initialize() #4 {
entry:
  tail call void @__wasm_call_ctors() #7
  ret void
}

declare void @__wasm_call_ctors() local_unnamed_addr #5

; Function Attrs: nofree norecurse nosync nounwind memory(none)
define range(i64 0, -277076930199552) i64 @run(i32 %a, i32 %b, i32 %c) #6 {
entry:
  %stackalloc = alloca [12 x i8], align 1
  %stackalloc.repack62 = getelementptr inbounds nuw i8, ptr %stackalloc, i32 1
  %stackalloc.repack63 = getelementptr inbounds nuw i8, ptr %stackalloc, i32 2
  %stackalloc.repack64 = getelementptr inbounds nuw i8, ptr %stackalloc, i32 3
  %stackalloc.repack65 = getelementptr inbounds nuw i8, ptr %stackalloc, i32 4
  %stackalloc.repack66 = getelementptr inbounds nuw i8, ptr %stackalloc, i32 5
  %stackalloc.repack67 = getelementptr inbounds nuw i8, ptr %stackalloc, i32 6
  %stackalloc.repack68 = getelementptr inbounds nuw i8, ptr %stackalloc, i32 7
  %stackalloc.repack69 = getelementptr inbounds nuw i8, ptr %stackalloc, i32 8
  %stackalloc.repack70 = getelementptr inbounds nuw i8, ptr %stackalloc, i32 9
  %stackalloc.repack71 = getelementptr inbounds nuw i8, ptr %stackalloc, i32 10
  %stackalloc.repack72 = getelementptr inbounds nuw i8, ptr %stackalloc, i32 11
  %0 = trunc i32 %a to i8
  %1 = lshr i32 %a, 8
  %2 = trunc i32 %1 to i8
  %3 = lshr i32 %a, 16
  %4 = trunc i32 %3 to i8
  %5 = lshr i32 %a, 24
  %6 = trunc nuw i32 %5 to i8
  %7 = trunc i32 %b to i8
  %8 = lshr i32 %b, 8
  %9 = trunc i32 %8 to i8
  %10 = lshr i32 %b, 16
  %11 = trunc i32 %10 to i8
  %12 = lshr i32 %b, 24
  %13 = trunc nuw i32 %12 to i8
  %14 = trunc i32 %c to i8
  %15 = lshr i32 %c, 8
  %16 = trunc i32 %15 to i8
  %17 = lshr i32 %c, 16
  %18 = trunc i32 %17 to i8
  %19 = lshr i32 %c, 24
  %20 = trunc nuw i32 %19 to i8
  store i8 %0, ptr %stackalloc, align 1
  store i8 %2, ptr %stackalloc.repack62, align 1
  store i8 %4, ptr %stackalloc.repack63, align 1
  store i8 %6, ptr %stackalloc.repack64, align 1
  store i8 %7, ptr %stackalloc.repack65, align 1
  store i8 %9, ptr %stackalloc.repack66, align 1
  store i8 %11, ptr %stackalloc.repack67, align 1
  store i8 %13, ptr %stackalloc.repack68, align 1
  store i8 %14, ptr %stackalloc.repack69, align 1
  store i8 %16, ptr %stackalloc.repack70, align 1
  store i8 %18, ptr %stackalloc.repack71, align 1
  store i8 %20, ptr %stackalloc.repack72, align 1
  br label %lookup.next

lookup.next:                                      ; preds = %entry, %lookup.next
  %21 = phi i32 [ 0, %entry ], [ %50, %lookup.next ]
  %22 = phi i8 [ 0, %entry ], [ %49, %lookup.next ]
  %23 = getelementptr inbounds nuw i8, ptr %stackalloc, i32 %21
  %24 = load i8, ptr %23, align 1
  %25 = xor i8 %24, %22
  %26 = shl i8 %25, 1
  %isneg = icmp slt i8 %25, 0
  %27 = select i1 %isneg, i8 7, i8 0
  %28 = xor i8 %27, %26
  %29 = shl i8 %28, 1
  %isneg.1 = icmp slt i8 %26, 0
  %30 = select i1 %isneg.1, i8 7, i8 0
  %31 = xor i8 %30, %29
  %32 = shl i8 %31, 1
  %isneg.2 = icmp slt i8 %29, 0
  %33 = select i1 %isneg.2, i8 7, i8 0
  %34 = xor i8 %33, %32
  %35 = shl i8 %34, 1
  %isneg.3 = icmp slt i8 %32, 0
  %36 = select i1 %isneg.3, i8 7, i8 0
  %37 = xor i8 %36, %35
  %38 = shl i8 %37, 1
  %isneg.4 = icmp slt i8 %35, 0
  %39 = select i1 %isneg.4, i8 7, i8 0
  %40 = xor i8 %39, %38
  %41 = shl i8 %40, 1
  %isneg.5 = icmp slt i8 %38, 0
  %42 = select i1 %isneg.5, i8 7, i8 0
  %43 = xor i8 %42, %41
  %44 = shl i8 %43, 1
  %isneg.6 = icmp slt i8 %41, 0
  %45 = select i1 %isneg.6, i8 7, i8 0
  %46 = xor i8 %45, %44
  %47 = shl i8 %46, 1
  %isneg.7 = icmp slt i8 %44, 0
  %48 = select i1 %isneg.7, i8 7, i8 0
  %49 = xor i8 %48, %47
  %50 = add nuw nsw i32 %21, 1
  %exitcond.not = icmp eq i32 %50, 11
  br i1 %exitcond.not, label %rangeindex.done, label %lookup.next

rangeindex.done:                                  ; preds = %lookup.next
  %51 = trunc nuw nsw i32 %12 to i16
  %52 = trunc i32 %c to i16
  %53 = shl i16 %52, 8
  %54 = or disjoint i16 %53, %51
  %.not = icmp eq i8 %0, -91
  br i1 %.not, label %switch.next, label %switch.done.thread

switch.done.thread:                               ; preds = %rangeindex.done, %switch.next, %switch.next2, %switch.next4
  %.ph = phi i64 [ 4, %switch.next4 ], [ 3, %switch.next2 ], [ 2, %switch.next ], [ 1, %rangeindex.done ]
  %55 = zext i8 %49 to i64
  %56 = shl nuw nsw i64 %55, 8
  %57 = or disjoint i64 %.ph, %56
  br label %common.ret

switch.done:                                      ; preds = %switch.next4
  %58 = icmp ult i16 %54, 1001
  %spec.select73 = select i1 %58, i64 0, i64 5
  %59 = shl nuw nsw i32 %19, 8
  %60 = zext nneg i32 %59 to i64
  %61 = or disjoint i64 %spec.select73, %60
  br i1 %58, label %if.done, label %common.ret

common.ret:                                       ; preds = %switch.done.thread, %switch.done, %if.done
  %common.ret.op = phi i64 [ %76, %if.done ], [ %61, %switch.done ], [ %57, %switch.done.thread ]
  ret i64 %common.ret.op

if.done:                                          ; preds = %switch.done
  %62 = zext nneg i32 %5 to i64
  %63 = zext i32 %b to i64
  %64 = shl nuw nsw i64 %63, 8
  %65 = shl i32 %10, 24
  %66 = shl i32 %8, 16
  %67 = and i32 %66, 16711680
  %68 = or disjoint i32 %67, %65
  %69 = zext i32 %68 to i64
  %70 = zext nneg i16 %54 to i64
  %71 = shl nuw nsw i64 %70, 32
  %72 = or disjoint i64 %71, %69
  %.masked = and i64 %64, 65280
  %73 = or disjoint i64 %.masked, %62
  %74 = shl nuw i64 %73, 48
  %75 = or disjoint i64 %72, %74
  %76 = or disjoint i64 %61, %75
  br label %common.ret

switch.next:                                      ; preds = %rangeindex.done
  %.not57 = icmp eq i8 %49, %20
  br i1 %.not57, label %switch.next2, label %switch.done.thread

switch.next2:                                     ; preds = %switch.next
  %.mask = and i8 %2, -16
  %.not58 = icmp eq i8 %.mask, 16
  br i1 %.not58, label %switch.next4, label %switch.done.thread

switch.next4:                                     ; preds = %switch.next2
  %77 = and i8 %2, 12
  %.not59 = icmp eq i8 %77, 0
  br i1 %.not59, label %switch.done, label %switch.done.thread
}

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "target-cpu"="mvp" "target-features"="+nontrapping-fptoint,+sign-ext,-bulk-memory,-multivalue,-reference-types" "wasm-export-name"="fminimum" }
attributes #1 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "target-cpu"="mvp" "target-features"="+nontrapping-fptoint,+sign-ext,-bulk-memory,-multivalue,-reference-types" "wasm-export-name"="fminimumf" }
attributes #2 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "target-cpu"="mvp" "target-features"="+nontrapping-fptoint,+sign-ext,-bulk-memory,-multivalue,-reference-types" "wasm-export-name"="fmaximum" }
attributes #3 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "target-cpu"="mvp" "target-features"="+nontrapping-fptoint,+sign-ext,-bulk-memory,-multivalue,-reference-types" "wasm-export-name"="fmaximumf" }
attributes #4 = { nounwind "target-cpu"="mvp" "target-features"="+nontrapping-fptoint,+sign-ext,-bulk-memory,-multivalue,-reference-types" "wasm-export-name"="_initialize" }
attributes #5 = { "target-cpu"="mvp" "target-features"="+nontrapping-fptoint,+sign-ext,-bulk-memory,-multivalue,-reference-types" "wasm-import-name"="__wasm_call_ctors" }
attributes #6 = { nofree norecurse nosync nounwind memory(none) "target-cpu"="mvp" "target-features"="+nontrapping-fptoint,+sign-ext,-bulk-memory,-multivalue,-reference-types" "wasm-export-name"="run" }
attributes #7 = { nounwind }
