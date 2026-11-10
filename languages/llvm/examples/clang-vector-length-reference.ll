; ModuleID = 'languages/llvm/examples/vector-length-reference.c'
source_filename = "languages/llvm/examples/vector-length-reference.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local noundef range(i32 0, 5) i32 @length_reference32(i32 noundef %count) local_unnamed_addr #0 {
entry:
  %cond = tail call i32 @llvm.umin.i32(i32 %count, i32 4)
  ret i32 %cond
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local noundef i32 @length_reference128(i64 noundef %lo, i64 noundef %hi) local_unnamed_addr #0 {
entry:
  %tobool = icmp ne i64 %hi, 0
  %cmp = icmp ugt i64 %lo, 15
  %or.cond = or i1 %cmp, %tobool
  %conv = trunc i64 %lo to i32
  %cond = select i1 %or.cond, i32 16, i32 %conv
  ret i32 %cond
}

; Function Attrs: nofree norecurse nosync nounwind memory(none) uwtable
define dso_local i32 @length_reference_sum(i32 noundef %a, i32 noundef %b, i32 noundef %c, i32 noundef %d, i32 noundef %e, i32 noundef %f, i32 noundef %g, i32 noundef %h, i32 noundef %count) local_unnamed_addr #1 {
entry:
  %values = alloca [8 x i32], align 16
  store i32 %a, ptr %values, align 16, !tbaa !5
  %arrayinit.element = getelementptr inbounds nuw i8, ptr %values, i64 4
  store i32 %b, ptr %arrayinit.element, align 4, !tbaa !5
  %arrayinit.element1 = getelementptr inbounds nuw i8, ptr %values, i64 8
  store i32 %c, ptr %arrayinit.element1, align 8, !tbaa !5
  %arrayinit.element2 = getelementptr inbounds nuw i8, ptr %values, i64 12
  store i32 %d, ptr %arrayinit.element2, align 4, !tbaa !5
  %arrayinit.element3 = getelementptr inbounds nuw i8, ptr %values, i64 16
  store i32 %e, ptr %arrayinit.element3, align 16, !tbaa !5
  %arrayinit.element4 = getelementptr inbounds nuw i8, ptr %values, i64 20
  store i32 %f, ptr %arrayinit.element4, align 4, !tbaa !5
  %arrayinit.element5 = getelementptr inbounds nuw i8, ptr %values, i64 24
  store i32 %g, ptr %arrayinit.element5, align 8, !tbaa !5
  %arrayinit.element6 = getelementptr inbounds nuw i8, ptr %values, i64 28
  store i32 %h, ptr %arrayinit.element6, align 4, !tbaa !5
  %.not = icmp eq i32 %count, 0
  br i1 %.not, label %for.end, label %for.body.preheader

for.body.preheader:                               ; preds = %entry
  %invariant.umin = tail call i32 @llvm.umin.i32(i32 %count, i32 8)
  %wide.trip.count = zext nneg i32 %invariant.umin to i64
  br label %for.body

for.body:                                         ; preds = %for.body.preheader, %for.body
  %indvars.iv = phi i64 [ 0, %for.body.preheader ], [ %indvars.iv.next, %for.body ]
  %total.012 = phi i32 [ 0, %for.body.preheader ], [ %add, %for.body ]
  %arrayidx = getelementptr inbounds nuw i32, ptr %values, i64 %indvars.iv
  %0 = load i32, ptr %arrayidx, align 4, !tbaa !5
  %add = add i32 %0, %total.012
  %indvars.iv.next = add nuw nsw i64 %indvars.iv, 1
  %exitcond.not = icmp eq i64 %indvars.iv.next, %wide.trip.count
  br i1 %exitcond.not, label %for.end, label %for.body, !llvm.loop !9

for.end:                                          ; preds = %for.body, %entry
  %total.0.lcssa = phi i32 [ 0, %entry ], [ %add, %for.body ]
  ret i32 %total.0.lcssa
}

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i32 @llvm.umin.i32(i32, i32) #2

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { nofree norecurse nosync nounwind memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #2 = { nocallback nofree nosync nounwind speculatable willreturn memory(none) }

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
!9 = distinct !{!9, !10, !11}
!10 = !{!"llvm.loop.mustprogress"}
!11 = !{!"llvm.loop.unroll.disable"}
