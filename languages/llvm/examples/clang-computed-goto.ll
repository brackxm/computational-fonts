; ModuleID = 'languages/llvm/examples/computed-goto.c'
source_filename = "languages/llvm/examples/computed-goto.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

@computed_table.labels = internal unnamed_addr constant [4 x ptr] [ptr blockaddress(@computed_table, %add), ptr blockaddress(@computed_table, %bitxor), ptr blockaddress(@computed_table, %multiply), ptr blockaddress(@computed_table, %subtract)], align 16
@computed_copy.labels = internal unnamed_addr constant [4 x ptr] [ptr blockaddress(@computed_copy, %add), ptr blockaddress(@computed_copy, %bitxor), ptr blockaddress(@computed_copy, %multiply), ptr blockaddress(@computed_copy, %subtract)], align 16
@threaded_code.labels = internal unnamed_addr constant [4 x ptr] [ptr blockaddress(@threaded_code, %add2), ptr blockaddress(@threaded_code, %bitxor), ptr blockaddress(@threaded_code, %multiply), ptr blockaddress(@threaded_code, %return)], align 16

; Function Attrs: mustprogress nofree noinline norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local noundef i32 @computed_table(i32 noundef %value, i32 noundef %which) local_unnamed_addr #0 {
entry:
  %and = and i32 %which, 3
  %idxprom = zext nneg i32 %and to i64
  %arrayidx = getelementptr inbounds nuw ptr, ptr @computed_table.labels, i64 %idxprom
  %0 = load ptr, ptr %arrayidx, align 8, !tbaa !5
  indirectbr ptr %0, [label %add, label %bitxor, label %multiply, label %subtract]

add:                                              ; preds = %entry
  %add1 = add i32 %value, 3
  br label %return

bitxor:                                           ; preds = %entry
  %xor = xor i32 %value, 5
  br label %return

multiply:                                         ; preds = %entry
  %mul = mul i32 %value, 7
  br label %return

subtract:                                         ; preds = %entry
  %sub = add i32 %value, -4
  br label %return

return:                                           ; preds = %subtract, %multiply, %bitxor, %add
  %retval.0 = phi i32 [ %add1, %add ], [ %xor, %bitxor ], [ %mul, %multiply ], [ %sub, %subtract ]
  ret i32 %retval.0
}

; Function Attrs: mustprogress nofree noinline norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local noundef i32 @computed_copy(i32 noundef %value, i32 noundef %which) local_unnamed_addr #0 {
entry:
  %and = and i32 %which, 3
  %call = tail call fastcc ptr @fetch(ptr noundef @computed_copy.labels, i32 noundef %and)
  indirectbr ptr %call, [label %add, label %bitxor, label %multiply, label %subtract]

add:                                              ; preds = %entry
  %add2 = add i32 %value, 3
  br label %return

bitxor:                                           ; preds = %entry
  %xor = xor i32 %value, 5
  br label %return

multiply:                                         ; preds = %entry
  %mul = mul i32 %value, 7
  br label %return

subtract:                                         ; preds = %entry
  %sub = add i32 %value, -4
  br label %return

return:                                           ; preds = %subtract, %multiply, %bitxor, %add
  %retval.0 = phi i32 [ %add2, %add ], [ %xor, %bitxor ], [ %mul, %multiply ], [ %sub, %subtract ]
  ret i32 %retval.0
}

; Function Attrs: mustprogress nofree noinline norecurse nosync nounwind willreturn memory(argmem: read) uwtable
define internal fastcc ptr @fetch(ptr noundef nonnull readonly captures(none) %table, i32 noundef range(i32 0, 4) %index) unnamed_addr #1 {
entry:
  %idxprom = zext nneg i32 %index to i64
  %arrayidx = getelementptr inbounds nuw ptr, ptr %table, i64 %idxprom
  %0 = load ptr, ptr %arrayidx, align 8, !tbaa !5
  ret ptr %0
}

; Function Attrs: mustprogress nofree noinline norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local noundef i32 @computed_transfer(i32 noundef %value, i32 noundef %which) local_unnamed_addr #0 {
entry:
  br label %return

return:                                           ; preds = %entry
  %and = and i32 %which, 1
  %tobool.not = icmp eq i32 %and, 0
  %spec.select = select i1 %tobool.not, i32 -4, i32 9
  %sub = add i32 %value, %spec.select
  ret i32 %sub
}

; Function Attrs: nofree noinline norecurse nosync nounwind memory(none) uwtable
define dso_local i32 @threaded_code(i32 noundef %value, i32 noundef %code, i32 noundef %count) local_unnamed_addr #2 {
entry:
  %and = and i32 %count, 3
  %add = add nuw nsw i32 %and, 1
  br label %indirectgoto

add2:                                             ; preds = %indirectgoto
  %add3 = add i32 %value.addr.1, 3
  br label %next

bitxor:                                           ; preds = %indirectgoto
  %xor = xor i32 %value.addr.1, 5
  br label %next

multiply:                                         ; preds = %indirectgoto
  %mul = mul i32 %value.addr.1, 7
  br label %next

next:                                             ; preds = %multiply, %bitxor, %add2
  %value.addr.0 = phi i32 [ %add3, %add2 ], [ %xor, %bitxor ], [ %mul, %multiply ]
  %dec = add nsw i32 %left.0, -1
  %tobool.not = icmp eq i32 %dec, 0
  %shr = lshr i32 %code.addr.0, 2
  br i1 %tobool.not, label %return, label %indirectgoto

return:                                           ; preds = %next, %indirectgoto
  %retval.0 = phi i32 [ %value.addr.1, %indirectgoto ], [ %value.addr.0, %next ]
  ret i32 %retval.0

indirectgoto:                                     ; preds = %next, %entry
  %value.addr.1 = phi i32 [ %value, %entry ], [ %value.addr.0, %next ]
  %code.addr.0 = phi i32 [ %code, %entry ], [ %shr, %next ]
  %left.0 = phi i32 [ %add, %entry ], [ %dec, %next ]
  %idxprom.pn.in = and i32 %code.addr.0, 3
  %idxprom.pn = zext nneg i32 %idxprom.pn.in to i64
  %indirect.goto.dest.in = getelementptr inbounds nuw ptr, ptr @threaded_code.labels, i64 %idxprom.pn
  %indirect.goto.dest = load ptr, ptr %indirect.goto.dest.in, align 8, !tbaa !5
  indirectbr ptr %indirect.goto.dest, [label %add2, label %bitxor, label %multiply, label %return]
}

attributes #0 = { mustprogress nofree noinline norecurse nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { mustprogress nofree noinline norecurse nosync nounwind willreturn memory(argmem: read) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #2 = { nofree noinline norecurse nosync nounwind memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
!5 = !{!6, !6, i64 0}
!6 = !{!"any pointer", !7, i64 0}
!7 = !{!"omnipotent char", !8, i64 0}
!8 = !{!"Simple C/C++ TBAA"}
