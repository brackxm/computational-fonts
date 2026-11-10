; ModuleID = 'languages/llvm/examples/noalias-scopes.c'
source_filename = "languages/llvm/examples/noalias-scopes.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: noinline nounwind optnone uwtable
define dso_local i32 @scoped_inline(i32 noundef %x) #0 {
entry:
  %a.addr.i = alloca ptr, align 8
  %b.addr.i = alloca ptr, align 8
  %value.i = alloca i32, align 4
  %x.addr = alloca i32, align 4
  %a = alloca [3 x i32], align 4
  %i = alloca i32, align 4
  store i32 %x, ptr %x.addr, align 4
  %0 = load i32, ptr %x.addr, align 4
  store i32 %0, ptr %a, align 4
  %arrayinit.element = getelementptr inbounds i32, ptr %a, i64 1
  store i32 0, ptr %arrayinit.element, align 4
  %arrayinit.element1 = getelementptr inbounds i32, ptr %a, i64 2
  store i32 0, ptr %arrayinit.element1, align 4
  store i32 0, ptr %i, align 4
  br label %for.cond

for.cond:                                         ; preds = %for.inc, %entry
  %1 = load i32, ptr %i, align 4
  %cmp = icmp ult i32 %1, 2
  br i1 %cmp, label %for.body, label %for.end

for.body:                                         ; preds = %for.cond
  %2 = load i32, ptr %i, align 4
  %idxprom = zext i32 %2 to i64
  %arrayidx = getelementptr inbounds nuw [3 x i32], ptr %a, i64 0, i64 %idxprom
  %3 = load i32, ptr %i, align 4
  %add = add i32 %3, 1
  %idxprom2 = zext i32 %add to i64
  %arrayidx3 = getelementptr inbounds nuw [3 x i32], ptr %a, i64 0, i64 %idxprom2
  call void @llvm.experimental.noalias.scope.decl(metadata !6)
  call void @llvm.experimental.noalias.scope.decl(metadata !9)
  store ptr %arrayidx, ptr %a.addr.i, align 8, !noalias !11
  store ptr %arrayidx3, ptr %b.addr.i, align 8, !noalias !11
  %4 = load ptr, ptr %a.addr.i, align 8, !noalias !11
  %5 = load i32, ptr %4, align 4
  store i32 %5, ptr %value.i, align 4, !noalias !11
  %6 = load i32, ptr %value.i, align 4, !noalias !11
  %add.i = add i32 %6, 1
  %7 = load ptr, ptr %b.addr.i, align 8, !noalias !11
  store i32 %add.i, ptr %7, align 4
  %8 = load i32, ptr %value.i, align 4, !noalias !11
  br label %for.inc

for.inc:                                          ; preds = %for.body
  %9 = load i32, ptr %i, align 4
  %inc = add i32 %9, 1
  store i32 %inc, ptr %i, align 4
  br label %for.cond, !llvm.loop !12

for.end:                                          ; preds = %for.cond
  %arrayidx4 = getelementptr inbounds [3 x i32], ptr %a, i64 0, i64 2
  %10 = load i32, ptr %arrayidx4, align 4
  ret i32 %10
}

; Function Attrs: noinline nounwind optnone uwtable
define dso_local i32 @scoped_pair(i32 noundef %x, i32 noundef %y) #0 {
entry:
  %a.addr.i2 = alloca ptr, align 8
  %b.addr.i3 = alloca ptr, align 8
  %value.i4 = alloca i32, align 4
  %a.addr.i = alloca ptr, align 8
  %b.addr.i = alloca ptr, align 8
  %value.i = alloca i32, align 4
  %x.addr = alloca i32, align 4
  %y.addr = alloca i32, align 4
  %a = alloca i32, align 4
  %b = alloca i32, align 4
  %c = alloca i32, align 4
  %d = alloca i32, align 4
  store i32 %x, ptr %x.addr, align 4
  store i32 %y, ptr %y.addr, align 4
  %0 = load i32, ptr %x.addr, align 4
  store i32 %0, ptr %a, align 4
  %1 = load i32, ptr %y.addr, align 4
  store i32 %1, ptr %b, align 4
  store i32 0, ptr %c, align 4
  store i32 0, ptr %d, align 4
  call void @llvm.experimental.noalias.scope.decl(metadata !14)
  call void @llvm.experimental.noalias.scope.decl(metadata !17)
  store ptr %a, ptr %a.addr.i2, align 8, !noalias !19
  store ptr %c, ptr %b.addr.i3, align 8, !noalias !19
  %2 = load ptr, ptr %a.addr.i2, align 8, !noalias !19
  %3 = load i32, ptr %2, align 4
  store i32 %3, ptr %value.i4, align 4, !noalias !19
  %4 = load i32, ptr %value.i4, align 4, !noalias !19
  %add.i5 = add i32 %4, 1
  %5 = load ptr, ptr %b.addr.i3, align 8, !noalias !19
  store i32 %add.i5, ptr %5, align 4
  %6 = load i32, ptr %value.i4, align 4, !noalias !19
  call void @llvm.experimental.noalias.scope.decl(metadata !20)
  call void @llvm.experimental.noalias.scope.decl(metadata !23)
  store ptr %b, ptr %a.addr.i, align 8, !noalias !25
  store ptr %d, ptr %b.addr.i, align 8, !noalias !25
  %7 = load ptr, ptr %a.addr.i, align 8, !noalias !25
  %8 = load i32, ptr %7, align 4
  store i32 %8, ptr %value.i, align 4, !noalias !25
  %9 = load i32, ptr %value.i, align 4, !noalias !25
  %add.i = add i32 %9, 1
  %10 = load ptr, ptr %b.addr.i, align 8, !noalias !25
  store i32 %add.i, ptr %10, align 4
  %11 = load i32, ptr %value.i, align 4, !noalias !25
  %12 = load i32, ptr %c, align 4
  %13 = load i32, ptr %d, align 4
  %add = add i32 %12, %13
  ret i32 %add
}

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(inaccessiblemem: readwrite)
declare void @llvm.experimental.noalias.scope.decl(metadata) #1

attributes #0 = { noinline nounwind optnone uwtable "frame-pointer"="all" "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { nocallback nofree nosync nounwind willreturn memory(inaccessiblemem: readwrite) }

!llvm.module.flags = !{!0, !1, !2, !3, !4}
!llvm.ident = !{!5}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{i32 7, !"frame-pointer", i32 2}
!5 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
!6 = !{!7}
!7 = distinct !{!7, !8, !"step: %a"}
!8 = distinct !{!8, !"step"}
!9 = !{!10}
!10 = distinct !{!10, !8, !"step: %b"}
!11 = !{!7, !10}
!12 = distinct !{!12, !13}
!13 = !{!"llvm.loop.mustprogress"}
!14 = !{!15}
!15 = distinct !{!15, !16, !"step: %a"}
!16 = distinct !{!16, !"step"}
!17 = !{!18}
!18 = distinct !{!18, !16, !"step: %b"}
!19 = !{!15, !18}
!20 = !{!21}
!21 = distinct !{!21, !22, !"step: %a"}
!22 = distinct !{!22, !"step"}
!23 = !{!24}
!24 = distinct !{!24, !22, !"step: %b"}
!25 = !{!21, !24}
