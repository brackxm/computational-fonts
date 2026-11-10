; ModuleID = 'languages/llvm/examples/histograms.c'
source_filename = "languages/llvm/examples/histograms.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local i32 @histogram_word(i32 noundef %word, i32 noundef %indices, i32 noundef %increment, i32 noundef %mask) local_unnamed_addr #0 {
entry:
  %buckets = alloca [4 x i8], align 1
  %conv = trunc i32 %word to i8
  store i8 %conv, ptr %buckets, align 1, !tbaa !5
  %arrayinit.element = getelementptr inbounds nuw i8, ptr %buckets, i64 1
  %shr = lshr i32 %word, 8
  %conv1 = trunc i32 %shr to i8
  store i8 %conv1, ptr %arrayinit.element, align 1, !tbaa !5
  %arrayinit.element2 = getelementptr inbounds nuw i8, ptr %buckets, i64 2
  %shr3 = lshr i32 %word, 16
  %conv4 = trunc i32 %shr3 to i8
  store i8 %conv4, ptr %arrayinit.element2, align 1, !tbaa !5
  %arrayinit.element5 = getelementptr inbounds nuw i8, ptr %buckets, i64 3
  %shr6 = lshr i32 %word, 24
  %conv7 = trunc nuw i32 %shr6 to i8
  store i8 %conv7, ptr %arrayinit.element5, align 1, !tbaa !5
  %0 = trunc i32 %increment to i8
  %1 = and i32 %mask, 1
  %tobool.not = icmp eq i32 %1, 0
  br i1 %tobool.not, label %for.inc, label %if.then

if.then:                                          ; preds = %entry
  %and11 = and i32 %indices, 3
  %idxprom = zext nneg i32 %and11 to i64
  %arrayidx = getelementptr inbounds nuw i8, ptr %buckets, i64 %idxprom
  %2 = load i8, ptr %arrayidx, align 1, !tbaa !5
  %conv13 = add i8 %2, %0
  store i8 %conv13, ptr %arrayidx, align 1, !tbaa !5
  br label %for.inc

for.inc:                                          ; preds = %entry, %if.then
  %3 = and i32 %mask, 2
  %tobool.not.1 = icmp eq i32 %3, 0
  br i1 %tobool.not.1, label %for.inc.1, label %if.then.1

if.then.1:                                        ; preds = %for.inc
  %shr10.1 = lshr i32 %indices, 8
  %and11.1 = and i32 %shr10.1, 3
  %idxprom.1 = zext nneg i32 %and11.1 to i64
  %arrayidx.1 = getelementptr inbounds nuw i8, ptr %buckets, i64 %idxprom.1
  %4 = load i8, ptr %arrayidx.1, align 1, !tbaa !5
  %conv13.1 = add i8 %4, %0
  store i8 %conv13.1, ptr %arrayidx.1, align 1, !tbaa !5
  br label %for.inc.1

for.inc.1:                                        ; preds = %if.then.1, %for.inc
  %5 = and i32 %mask, 4
  %tobool.not.2 = icmp eq i32 %5, 0
  br i1 %tobool.not.2, label %for.inc.2, label %if.then.2

if.then.2:                                        ; preds = %for.inc.1
  %shr10.2 = lshr i32 %indices, 16
  %and11.2 = and i32 %shr10.2, 3
  %idxprom.2 = zext nneg i32 %and11.2 to i64
  %arrayidx.2 = getelementptr inbounds nuw i8, ptr %buckets, i64 %idxprom.2
  %6 = load i8, ptr %arrayidx.2, align 1, !tbaa !5
  %conv13.2 = add i8 %6, %0
  store i8 %conv13.2, ptr %arrayidx.2, align 1, !tbaa !5
  br label %for.inc.2

for.inc.2:                                        ; preds = %if.then.2, %for.inc.1
  %7 = and i32 %mask, 8
  %tobool.not.3 = icmp eq i32 %7, 0
  br i1 %tobool.not.3, label %for.inc.3, label %if.then.3

if.then.3:                                        ; preds = %for.inc.2
  %shr10.3 = lshr i32 %indices, 24
  %and11.3 = and i32 %shr10.3, 3
  %idxprom.3 = zext nneg i32 %and11.3 to i64
  %arrayidx.3 = getelementptr inbounds nuw i8, ptr %buckets, i64 %idxprom.3
  %8 = load i8, ptr %arrayidx.3, align 1, !tbaa !5
  %conv13.3 = add i8 %8, %0
  store i8 %conv13.3, ptr %arrayidx.3, align 1, !tbaa !5
  br label %for.inc.3

for.inc.3:                                        ; preds = %if.then.3, %for.inc.2
  %9 = load i8, ptr %buckets, align 1, !tbaa !5
  %conv15 = zext i8 %9 to i32
  %10 = load i8, ptr %arrayinit.element, align 1, !tbaa !5
  %conv17 = zext i8 %10 to i32
  %shl = shl nuw nsw i32 %conv17, 8
  %or = or disjoint i32 %shl, %conv15
  %11 = load i8, ptr %arrayinit.element2, align 1, !tbaa !5
  %conv19 = zext i8 %11 to i32
  %shl20 = shl nuw nsw i32 %conv19, 16
  %or21 = or disjoint i32 %or, %shl20
  %12 = load i8, ptr %arrayinit.element5, align 1, !tbaa !5
  %conv23 = zext i8 %12 to i32
  %shl24 = shl nuw i32 %conv23, 24
  %or25 = or disjoint i32 %or21, %shl24
  ret i32 %or25
}

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }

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
