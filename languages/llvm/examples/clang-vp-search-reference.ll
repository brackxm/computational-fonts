; ModuleID = 'languages/llvm/examples/vp-search-reference.c'
source_filename = "languages/llvm/examples/vp-search-reference.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local noundef i32 @reference_vp_search(i32 noundef %a, i32 noundef %b, i32 noundef %c, i32 noundef %d, i32 noundef %mask, i32 noundef %length) local_unnamed_addr #0 {
entry:
  %cmp.not = icmp eq i32 %length, 0
  br i1 %cmp.not, label %if.end, label %land.lhs.true

land.lhs.true:                                    ; preds = %entry
  %and = and i32 %mask, 1
  %tobool = icmp ne i32 %and, 0
  %tobool2 = icmp ne i32 %a, 0
  %or.cond = and i1 %tobool2, %tobool
  br i1 %or.cond, label %return, label %if.end

if.end:                                           ; preds = %land.lhs.true, %entry
  %cmp3 = icmp ugt i32 %length, 1
  br i1 %cmp3, label %land.lhs.true4, label %if.end10

land.lhs.true4:                                   ; preds = %if.end
  %and5 = and i32 %mask, 2
  %tobool6 = icmp ne i32 %and5, 0
  %tobool8 = icmp ne i32 %b, 0
  %or.cond27 = and i1 %tobool8, %tobool6
  br i1 %or.cond27, label %return, label %if.end10

if.end10:                                         ; preds = %land.lhs.true4, %if.end
  %cmp11 = icmp ugt i32 %length, 2
  br i1 %cmp11, label %land.lhs.true12, label %if.end18

land.lhs.true12:                                  ; preds = %if.end10
  %and13 = and i32 %mask, 4
  %tobool14 = icmp ne i32 %and13, 0
  %tobool16 = icmp ne i32 %c, 0
  %or.cond28 = and i1 %tobool16, %tobool14
  br i1 %or.cond28, label %return, label %if.end18

if.end18:                                         ; preds = %land.lhs.true12, %if.end10
  %cmp19 = icmp ugt i32 %length, 3
  br i1 %cmp19, label %land.lhs.true20, label %if.end26

land.lhs.true20:                                  ; preds = %if.end18
  %and21 = and i32 %mask, 8
  %tobool22 = icmp ne i32 %and21, 0
  %tobool24 = icmp ne i32 %d, 0
  %or.cond29 = and i1 %tobool24, %tobool22
  br i1 %or.cond29, label %return, label %if.end26

if.end26:                                         ; preds = %land.lhs.true20, %if.end18
  br label %return

return:                                           ; preds = %land.lhs.true20, %land.lhs.true12, %land.lhs.true4, %land.lhs.true, %if.end26
  %retval.0 = phi i32 [ %length, %if.end26 ], [ 0, %land.lhs.true ], [ 1, %land.lhs.true4 ], [ 2, %land.lhs.true12 ], [ 3, %land.lhs.true20 ]
  ret i32 %retval.0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local noundef i32 @reference_vp_search_wide(i64 noundef %a0, i64 noundef %a1, i64 noundef %b0, i64 noundef %b1, i64 noundef %c0, i64 noundef %c1, i32 noundef %mask, i32 noundef %length) local_unnamed_addr #0 {
entry:
  %cmp.not = icmp eq i32 %length, 0
  %and = and i32 %mask, 1
  %tobool.not = icmp eq i32 %and, 0
  %or.cond = or i1 %cmp.not, %tobool.not
  br i1 %or.cond, label %if.end, label %land.lhs.true1

land.lhs.true1:                                   ; preds = %entry
  %and3 = and i64 %a1, 1
  %0 = or i64 %and3, %a0
  %or.cond32 = icmp eq i64 %0, 0
  br i1 %or.cond32, label %if.end, label %return

if.end:                                           ; preds = %land.lhs.true1, %entry
  %cmp5 = icmp ult i32 %length, 2
  %and7 = and i32 %mask, 2
  %tobool8.not = icmp eq i32 %and7, 0
  %or.cond33 = or i1 %cmp5, %tobool8.not
  br i1 %or.cond33, label %if.end15, label %land.lhs.true9

land.lhs.true9:                                   ; preds = %if.end
  %and12 = and i64 %b1, 1
  %1 = or i64 %and12, %b0
  %or.cond34 = icmp eq i64 %1, 0
  br i1 %or.cond34, label %if.end15, label %return

if.end15:                                         ; preds = %land.lhs.true9, %if.end
  %cmp16 = icmp ult i32 %length, 3
  %and18 = and i32 %mask, 4
  %tobool19.not = icmp eq i32 %and18, 0
  %or.cond35 = or i1 %cmp16, %tobool19.not
  br i1 %or.cond35, label %if.end26, label %land.lhs.true20

land.lhs.true20:                                  ; preds = %if.end15
  %and23 = and i64 %c1, 1
  %2 = or i64 %and23, %c0
  %or.cond36 = icmp eq i64 %2, 0
  br i1 %or.cond36, label %if.end26, label %return

if.end26:                                         ; preds = %land.lhs.true20, %if.end15
  br label %return

return:                                           ; preds = %land.lhs.true20, %land.lhs.true9, %land.lhs.true1, %if.end26
  %retval.0 = phi i32 [ %length, %if.end26 ], [ 0, %land.lhs.true1 ], [ 1, %land.lhs.true9 ], [ 2, %land.lhs.true20 ]
  ret i32 %retval.0
}

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
