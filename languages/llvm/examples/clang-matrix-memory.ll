; ModuleID = 'languages/llvm/examples/matrix-memory.c'
source_filename = "languages/llvm/examples/matrix-memory.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

@__const.matrix_padded_store.output = private unnamed_addr constant [8 x i8] c"cccccccc", align 1
@__const.matrix_memory_pipeline.output = private unnamed_addr constant [8 x i8] c"cccccccc", align 1

; Function Attrs: nounwind uwtable
define dso_local i32 @matrix_padded_load(i32 noundef %a, i32 noundef %b, i32 noundef %c, i32 noundef %d, i32 noundef %e, i32 noundef %f, i32 noundef %raw) #0 {
entry:
  %a.addr = alloca i32, align 4
  %b.addr = alloca i32, align 4
  %c.addr = alloca i32, align 4
  %d.addr = alloca i32, align 4
  %e.addr = alloca i32, align 4
  %f.addr = alloca i32, align 4
  %raw.addr = alloca i32, align 4
  %source = alloca [16 x i8], align 16
  %stride = alloca i32, align 4
  %m = alloca [6 x i8], align 1
  store i32 %a, ptr %a.addr, align 4, !tbaa !5
  store i32 %b, ptr %b.addr, align 4, !tbaa !5
  store i32 %c, ptr %c.addr, align 4, !tbaa !5
  store i32 %d, ptr %d.addr, align 4, !tbaa !5
  store i32 %e, ptr %e.addr, align 4, !tbaa !5
  store i32 %f, ptr %f.addr, align 4, !tbaa !5
  store i32 %raw, ptr %raw.addr, align 4, !tbaa !5
  %0 = load i32, ptr %a.addr, align 4, !tbaa !5
  %conv = trunc i32 %0 to i8
  store i8 %conv, ptr %source, align 1, !tbaa !9
  %arrayinit.element = getelementptr inbounds i8, ptr %source, i64 1
  %1 = load i32, ptr %b.addr, align 4, !tbaa !5
  %conv1 = trunc i32 %1 to i8
  store i8 %conv1, ptr %arrayinit.element, align 1, !tbaa !9
  %arrayinit.element2 = getelementptr inbounds i8, ptr %source, i64 2
  %2 = load i32, ptr %c.addr, align 4, !tbaa !5
  %conv3 = trunc i32 %2 to i8
  store i8 %conv3, ptr %arrayinit.element2, align 1, !tbaa !9
  %arrayinit.element4 = getelementptr inbounds i8, ptr %source, i64 3
  %3 = load i32, ptr %d.addr, align 4, !tbaa !5
  %conv5 = trunc i32 %3 to i8
  store i8 %conv5, ptr %arrayinit.element4, align 1, !tbaa !9
  %arrayinit.element6 = getelementptr inbounds i8, ptr %source, i64 4
  %4 = load i32, ptr %e.addr, align 4, !tbaa !5
  %conv7 = trunc i32 %4 to i8
  store i8 %conv7, ptr %arrayinit.element6, align 1, !tbaa !9
  %arrayinit.element8 = getelementptr inbounds i8, ptr %source, i64 5
  %5 = load i32, ptr %f.addr, align 4, !tbaa !5
  %conv9 = trunc i32 %5 to i8
  store i8 %conv9, ptr %arrayinit.element8, align 1, !tbaa !9
  %arrayinit.element10 = getelementptr inbounds i8, ptr %source, i64 6
  store i8 17, ptr %arrayinit.element10, align 1, !tbaa !9
  %arrayinit.element11 = getelementptr inbounds i8, ptr %source, i64 7
  store i8 18, ptr %arrayinit.element11, align 1, !tbaa !9
  %arrayinit.element12 = getelementptr inbounds i8, ptr %source, i64 8
  store i8 19, ptr %arrayinit.element12, align 1, !tbaa !9
  %arrayinit.element13 = getelementptr inbounds i8, ptr %source, i64 9
  store i8 20, ptr %arrayinit.element13, align 1, !tbaa !9
  %arrayinit.element14 = getelementptr inbounds i8, ptr %source, i64 10
  store i8 21, ptr %arrayinit.element14, align 1, !tbaa !9
  %arrayinit.element15 = getelementptr inbounds i8, ptr %source, i64 11
  store i8 22, ptr %arrayinit.element15, align 1, !tbaa !9
  %arrayinit.element16 = getelementptr inbounds i8, ptr %source, i64 12
  store i8 23, ptr %arrayinit.element16, align 1, !tbaa !9
  %arrayinit.element17 = getelementptr inbounds i8, ptr %source, i64 13
  store i8 24, ptr %arrayinit.element17, align 1, !tbaa !9
  %arrayinit.element18 = getelementptr inbounds i8, ptr %source, i64 14
  store i8 25, ptr %arrayinit.element18, align 1, !tbaa !9
  %arrayinit.element19 = getelementptr inbounds i8, ptr %source, i64 15
  store i8 26, ptr %arrayinit.element19, align 1, !tbaa !9
  %6 = load i32, ptr %raw.addr, align 4, !tbaa !5
  %and = and i32 %6, 3
  %add = add i32 %and, 2
  store i32 %add, ptr %stride, align 4, !tbaa !5
  %7 = load i32, ptr %stride, align 4, !tbaa !5
  %conv20 = zext i32 %7 to i64
  %arraydecay = getelementptr inbounds [16 x i8], ptr %source, i64 0, i64 0
  %matrix = call <6 x i8> @llvm.matrix.column.major.load.v6i8.i64(ptr align 16 %arraydecay, i64 %conv20, i1 false, i32 2, i32 3)
  store <6 x i8> %matrix, ptr %m, align 1, !tbaa !9
  %8 = load <6 x i8>, ptr %m, align 1, !tbaa !9
  %matrixext = extractelement <6 x i8> %8, i64 0
  %conv21 = zext i8 %matrixext to i32
  %9 = load <6 x i8>, ptr %m, align 1, !tbaa !9
  %matrixext22 = extractelement <6 x i8> %9, i64 1
  %conv23 = zext i8 %matrixext22 to i32
  %mul = mul nsw i32 2, %conv23
  %add24 = add nsw i32 %conv21, %mul
  %10 = load <6 x i8>, ptr %m, align 1, !tbaa !9
  %matrixext25 = extractelement <6 x i8> %10, i64 2
  %conv26 = zext i8 %matrixext25 to i32
  %mul27 = mul nsw i32 3, %conv26
  %add28 = add nsw i32 %add24, %mul27
  %11 = load <6 x i8>, ptr %m, align 1, !tbaa !9
  %matrixext29 = extractelement <6 x i8> %11, i64 3
  %conv30 = zext i8 %matrixext29 to i32
  %mul31 = mul nsw i32 4, %conv30
  %add32 = add nsw i32 %add28, %mul31
  %12 = load <6 x i8>, ptr %m, align 1, !tbaa !9
  %matrixext33 = extractelement <6 x i8> %12, i64 4
  %conv34 = zext i8 %matrixext33 to i32
  %mul35 = mul nsw i32 5, %conv34
  %add36 = add nsw i32 %add32, %mul35
  %13 = load <6 x i8>, ptr %m, align 1, !tbaa !9
  %matrixext37 = extractelement <6 x i8> %13, i64 5
  %conv38 = zext i8 %matrixext37 to i32
  %mul39 = mul nsw i32 6, %conv38
  %add40 = add nsw i32 %add36, %mul39
  ret i32 %add40
}

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(argmem: read)
declare <6 x i8> @llvm.matrix.column.major.load.v6i8.i64(ptr captures(none), i64, i1 immarg, i32 immarg, i32 immarg) #1

; Function Attrs: nounwind uwtable
define dso_local i32 @matrix_padded_store(i32 noundef %a, i32 noundef %b, i32 noundef %c, i32 noundef %d, i32 noundef %e, i32 noundef %f) #0 {
entry:
  %a.addr = alloca i32, align 4
  %b.addr = alloca i32, align 4
  %c.addr = alloca i32, align 4
  %d.addr = alloca i32, align 4
  %e.addr = alloca i32, align 4
  %f.addr = alloca i32, align 4
  %output = alloca [8 x i8], align 1
  %m = alloca [6 x i8], align 1
  store i32 %a, ptr %a.addr, align 4, !tbaa !5
  store i32 %b, ptr %b.addr, align 4, !tbaa !5
  store i32 %c, ptr %c.addr, align 4, !tbaa !5
  store i32 %d, ptr %d.addr, align 4, !tbaa !5
  store i32 %e, ptr %e.addr, align 4, !tbaa !5
  store i32 %f, ptr %f.addr, align 4, !tbaa !5
  call void @llvm.memcpy.p0.p0.i64(ptr align 1 %output, ptr align 1 @__const.matrix_padded_store.output, i64 8, i1 false)
  %0 = load i32, ptr %a.addr, align 4, !tbaa !5
  %conv = trunc i32 %0 to i8
  %1 = load <6 x i8>, ptr %m, align 1
  %matins = insertelement <6 x i8> %1, i8 %conv, i64 0
  store <6 x i8> %matins, ptr %m, align 1
  %2 = load i32, ptr %b.addr, align 4, !tbaa !5
  %conv1 = trunc i32 %2 to i8
  %3 = load <6 x i8>, ptr %m, align 1
  %matins2 = insertelement <6 x i8> %3, i8 %conv1, i64 1
  store <6 x i8> %matins2, ptr %m, align 1
  %4 = load i32, ptr %c.addr, align 4, !tbaa !5
  %conv3 = trunc i32 %4 to i8
  %5 = load <6 x i8>, ptr %m, align 1
  %matins4 = insertelement <6 x i8> %5, i8 %conv3, i64 2
  store <6 x i8> %matins4, ptr %m, align 1
  %6 = load i32, ptr %d.addr, align 4, !tbaa !5
  %conv5 = trunc i32 %6 to i8
  %7 = load <6 x i8>, ptr %m, align 1
  %matins6 = insertelement <6 x i8> %7, i8 %conv5, i64 3
  store <6 x i8> %matins6, ptr %m, align 1
  %8 = load i32, ptr %e.addr, align 4, !tbaa !5
  %conv7 = trunc i32 %8 to i8
  %9 = load <6 x i8>, ptr %m, align 1
  %matins8 = insertelement <6 x i8> %9, i8 %conv7, i64 4
  store <6 x i8> %matins8, ptr %m, align 1
  %10 = load i32, ptr %f.addr, align 4, !tbaa !5
  %conv9 = trunc i32 %10 to i8
  %11 = load <6 x i8>, ptr %m, align 1
  %matins10 = insertelement <6 x i8> %11, i8 %conv9, i64 5
  store <6 x i8> %matins10, ptr %m, align 1
  %12 = load <6 x i8>, ptr %m, align 1, !tbaa !9
  %arraydecay = getelementptr inbounds [8 x i8], ptr %output, i64 0, i64 0
  call void @llvm.matrix.column.major.store.v6i8.i64(<6 x i8> %12, ptr align 1 %arraydecay, i64 3, i1 false, i32 2, i32 3)
  %arrayidx = getelementptr inbounds [8 x i8], ptr %output, i64 0, i64 0
  %13 = load i8, ptr %arrayidx, align 1, !tbaa !9
  %conv11 = zext i8 %13 to i32
  %arrayidx12 = getelementptr inbounds [8 x i8], ptr %output, i64 0, i64 1
  %14 = load i8, ptr %arrayidx12, align 1, !tbaa !9
  %conv13 = zext i8 %14 to i32
  %mul = mul nsw i32 2, %conv13
  %add = add nsw i32 %conv11, %mul
  %arrayidx14 = getelementptr inbounds [8 x i8], ptr %output, i64 0, i64 2
  %15 = load i8, ptr %arrayidx14, align 1, !tbaa !9
  %conv15 = zext i8 %15 to i32
  %mul16 = mul nsw i32 3, %conv15
  %add17 = add nsw i32 %add, %mul16
  %arrayidx18 = getelementptr inbounds [8 x i8], ptr %output, i64 0, i64 3
  %16 = load i8, ptr %arrayidx18, align 1, !tbaa !9
  %conv19 = zext i8 %16 to i32
  %mul20 = mul nsw i32 4, %conv19
  %add21 = add nsw i32 %add17, %mul20
  %arrayidx22 = getelementptr inbounds [8 x i8], ptr %output, i64 0, i64 4
  %17 = load i8, ptr %arrayidx22, align 1, !tbaa !9
  %conv23 = zext i8 %17 to i32
  %mul24 = mul nsw i32 5, %conv23
  %add25 = add nsw i32 %add21, %mul24
  %arrayidx26 = getelementptr inbounds [8 x i8], ptr %output, i64 0, i64 5
  %18 = load i8, ptr %arrayidx26, align 1, !tbaa !9
  %conv27 = zext i8 %18 to i32
  %mul28 = mul nsw i32 6, %conv27
  %add29 = add nsw i32 %add25, %mul28
  %arrayidx30 = getelementptr inbounds [8 x i8], ptr %output, i64 0, i64 6
  %19 = load i8, ptr %arrayidx30, align 1, !tbaa !9
  %conv31 = zext i8 %19 to i32
  %mul32 = mul nsw i32 7, %conv31
  %add33 = add nsw i32 %add29, %mul32
  %arrayidx34 = getelementptr inbounds [8 x i8], ptr %output, i64 0, i64 7
  %20 = load i8, ptr %arrayidx34, align 1, !tbaa !9
  %conv35 = zext i8 %20 to i32
  %mul36 = mul nsw i32 8, %conv35
  %add37 = add nsw i32 %add33, %mul36
  ret i32 %add37
}

; Function Attrs: nocallback nofree nounwind willreturn memory(argmem: readwrite)
declare void @llvm.memcpy.p0.p0.i64(ptr noalias writeonly captures(none), ptr noalias readonly captures(none), i64, i1 immarg) #2

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(argmem: write)
declare void @llvm.matrix.column.major.store.v6i8.i64(<6 x i8>, ptr writeonly captures(none), i64, i1 immarg, i32 immarg, i32 immarg) #3

; Function Attrs: nounwind uwtable
define dso_local i32 @matrix_memory_pipeline(i32 noundef %a, i32 noundef %b, i32 noundef %c, i32 noundef %d, i32 noundef %e, i32 noundef %f) #0 {
entry:
  %a.addr = alloca i32, align 4
  %b.addr = alloca i32, align 4
  %c.addr = alloca i32, align 4
  %d.addr = alloca i32, align 4
  %e.addr = alloca i32, align 4
  %f.addr = alloca i32, align 4
  %source = alloca [8 x i8], align 1
  %output = alloca [8 x i8], align 1
  %m = alloca [6 x i8], align 1
  %t = alloca [6 x i8], align 1
  store i32 %a, ptr %a.addr, align 4, !tbaa !5
  store i32 %b, ptr %b.addr, align 4, !tbaa !5
  store i32 %c, ptr %c.addr, align 4, !tbaa !5
  store i32 %d, ptr %d.addr, align 4, !tbaa !5
  store i32 %e, ptr %e.addr, align 4, !tbaa !5
  store i32 %f, ptr %f.addr, align 4, !tbaa !5
  %0 = load i32, ptr %a.addr, align 4, !tbaa !5
  %conv = trunc i32 %0 to i8
  store i8 %conv, ptr %source, align 1, !tbaa !9
  %arrayinit.element = getelementptr inbounds i8, ptr %source, i64 1
  %1 = load i32, ptr %b.addr, align 4, !tbaa !5
  %conv1 = trunc i32 %1 to i8
  store i8 %conv1, ptr %arrayinit.element, align 1, !tbaa !9
  %arrayinit.element2 = getelementptr inbounds i8, ptr %source, i64 2
  store i8 99, ptr %arrayinit.element2, align 1, !tbaa !9
  %arrayinit.element3 = getelementptr inbounds i8, ptr %source, i64 3
  %2 = load i32, ptr %c.addr, align 4, !tbaa !5
  %conv4 = trunc i32 %2 to i8
  store i8 %conv4, ptr %arrayinit.element3, align 1, !tbaa !9
  %arrayinit.element5 = getelementptr inbounds i8, ptr %source, i64 4
  %3 = load i32, ptr %d.addr, align 4, !tbaa !5
  %conv6 = trunc i32 %3 to i8
  store i8 %conv6, ptr %arrayinit.element5, align 1, !tbaa !9
  %arrayinit.element7 = getelementptr inbounds i8, ptr %source, i64 5
  store i8 99, ptr %arrayinit.element7, align 1, !tbaa !9
  %arrayinit.element8 = getelementptr inbounds i8, ptr %source, i64 6
  %4 = load i32, ptr %e.addr, align 4, !tbaa !5
  %conv9 = trunc i32 %4 to i8
  store i8 %conv9, ptr %arrayinit.element8, align 1, !tbaa !9
  %arrayinit.element10 = getelementptr inbounds i8, ptr %source, i64 7
  %5 = load i32, ptr %f.addr, align 4, !tbaa !5
  %conv11 = trunc i32 %5 to i8
  store i8 %conv11, ptr %arrayinit.element10, align 1, !tbaa !9
  call void @llvm.memcpy.p0.p0.i64(ptr align 1 %output, ptr align 1 @__const.matrix_memory_pipeline.output, i64 8, i1 false)
  %arraydecay = getelementptr inbounds [8 x i8], ptr %source, i64 0, i64 0
  %matrix = call <6 x i8> @llvm.matrix.column.major.load.v6i8.i64(ptr align 1 %arraydecay, i64 3, i1 false, i32 2, i32 3)
  store <6 x i8> %matrix, ptr %m, align 1, !tbaa !9
  %6 = load <6 x i8>, ptr %m, align 1, !tbaa !9
  %7 = call <6 x i8> @llvm.matrix.transpose.v6i8(<6 x i8> %6, i32 2, i32 3)
  store <6 x i8> %7, ptr %t, align 1, !tbaa !9
  %8 = load <6 x i8>, ptr %t, align 1, !tbaa !9
  %arraydecay12 = getelementptr inbounds [8 x i8], ptr %output, i64 0, i64 0
  call void @llvm.matrix.column.major.store.v6i8.i64(<6 x i8> %8, ptr align 1 %arraydecay12, i64 4, i1 false, i32 3, i32 2)
  %arrayidx = getelementptr inbounds [8 x i8], ptr %output, i64 0, i64 0
  %9 = load i8, ptr %arrayidx, align 1, !tbaa !9
  %conv13 = zext i8 %9 to i32
  %arrayidx14 = getelementptr inbounds [8 x i8], ptr %output, i64 0, i64 1
  %10 = load i8, ptr %arrayidx14, align 1, !tbaa !9
  %conv15 = zext i8 %10 to i32
  %mul = mul nsw i32 2, %conv15
  %add = add nsw i32 %conv13, %mul
  %arrayidx16 = getelementptr inbounds [8 x i8], ptr %output, i64 0, i64 2
  %11 = load i8, ptr %arrayidx16, align 1, !tbaa !9
  %conv17 = zext i8 %11 to i32
  %mul18 = mul nsw i32 3, %conv17
  %add19 = add nsw i32 %add, %mul18
  %arrayidx20 = getelementptr inbounds [8 x i8], ptr %output, i64 0, i64 3
  %12 = load i8, ptr %arrayidx20, align 1, !tbaa !9
  %conv21 = zext i8 %12 to i32
  %mul22 = mul nsw i32 4, %conv21
  %add23 = add nsw i32 %add19, %mul22
  %arrayidx24 = getelementptr inbounds [8 x i8], ptr %output, i64 0, i64 4
  %13 = load i8, ptr %arrayidx24, align 1, !tbaa !9
  %conv25 = zext i8 %13 to i32
  %mul26 = mul nsw i32 5, %conv25
  %add27 = add nsw i32 %add23, %mul26
  %arrayidx28 = getelementptr inbounds [8 x i8], ptr %output, i64 0, i64 5
  %14 = load i8, ptr %arrayidx28, align 1, !tbaa !9
  %conv29 = zext i8 %14 to i32
  %mul30 = mul nsw i32 6, %conv29
  %add31 = add nsw i32 %add27, %mul30
  %arrayidx32 = getelementptr inbounds [8 x i8], ptr %output, i64 0, i64 6
  %15 = load i8, ptr %arrayidx32, align 1, !tbaa !9
  %conv33 = zext i8 %15 to i32
  %mul34 = mul nsw i32 7, %conv33
  %add35 = add nsw i32 %add31, %mul34
  %arrayidx36 = getelementptr inbounds [8 x i8], ptr %output, i64 0, i64 7
  %16 = load i8, ptr %arrayidx36, align 1, !tbaa !9
  %conv37 = zext i8 %16 to i32
  %mul38 = mul nsw i32 8, %conv37
  %add39 = add nsw i32 %add35, %mul38
  ret i32 %add39
}

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare <6 x i8> @llvm.matrix.transpose.v6i8(<6 x i8>, i32 immarg, i32 immarg) #4

attributes #0 = { nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { nocallback nofree nosync nounwind willreturn memory(argmem: read) }
attributes #2 = { nocallback nofree nounwind willreturn memory(argmem: readwrite) }
attributes #3 = { nocallback nofree nosync nounwind willreturn memory(argmem: write) }
attributes #4 = { nocallback nofree nosync nounwind speculatable willreturn memory(none) }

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
