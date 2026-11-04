; ModuleID = 'languages/llvm/examples/nothrow-placement.cpp'
source_filename = "languages/llvm/examples/nothrow-placement.cpp"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

%"struct.std::nothrow_t" = type { i8 }

@_ZL5state = internal unnamed_addr global i32 0, align 4
@_ZSt7nothrow = external global %"struct.std::nothrow_t", align 1

; Function Attrs: mustprogress nounwind uwtable
define dso_local i32 @nothrow_scalar(i32 noundef %value) local_unnamed_addr #0 {
entry:
  store i32 0, ptr @_ZL5state, align 4, !tbaa !5
  %call = tail call fastcc noundef ptr @_ZL9make_itemj(i32 noundef %value)
  %tobool.not = icmp eq ptr %call, null
  br i1 %tobool.not, label %return, label %if.end

if.end:                                           ; preds = %entry
  %0 = load i32, ptr %call, align 4, !tbaa !9
  %1 = load i32, ptr @_ZL5state, align 4, !tbaa !5
  %mul.i = mul i32 %1, 10
  %add.i = add i32 %mul.i, %0
  store i32 %add.i, ptr @_ZL5state, align 4, !tbaa !5
  tail call void @_ZdlPvm(ptr noundef %call, i64 noundef 4) #6
  %2 = load i32, ptr @_ZL5state, align 4, !tbaa !5
  %add = add i32 %2, %0
  br label %return

return:                                           ; preds = %entry, %if.end
  %retval.0 = phi i32 [ %add, %if.end ], [ 7, %entry ]
  ret i32 %retval.0
}

; Function Attrs: mustprogress noinline nounwind uwtable
define internal fastcc noalias noundef ptr @_ZL9make_itemj(i32 noundef %v) unnamed_addr #1 {
entry:
  %call = tail call noalias noundef dereferenceable_or_null(4) ptr @_ZnwmRKSt9nothrow_t(i64 noundef 4, ptr noundef nonnull align 1 dereferenceable(1) @_ZSt7nothrow) #7
  %new.isnull = icmp eq ptr %call, null
  br i1 %new.isnull, label %new.cont, label %new.notnull

new.notnull:                                      ; preds = %entry
  store i32 %v, ptr %call, align 4, !tbaa !9
  br label %new.cont

new.cont:                                         ; preds = %new.notnull, %entry
  %0 = phi ptr [ %call, %new.notnull ], [ null, %entry ]
  ret ptr %0
}

; Function Attrs: nobuiltin nounwind
declare void @_ZdlPvm(ptr noundef, i64 noundef) local_unnamed_addr #2

; Function Attrs: mustprogress nounwind uwtable
define dso_local i32 @nothrow_array(i32 noundef %value) local_unnamed_addr #0 {
entry:
  store i32 0, ptr @_ZL5state, align 4, !tbaa !5
  %call = tail call fastcc noundef ptr @_ZL10make_itemsj(i32 noundef %value)
  %tobool.not = icmp eq ptr %call, null
  br i1 %tobool.not, label %return, label %delete.notnull

delete.notnull:                                   ; preds = %entry
  %0 = getelementptr inbounds i8, ptr %call, i64 -8
  %1 = load i64, ptr %0, align 4
  %delete.end.idx = shl i64 %1, 2
  %arraydestroy.isempty = icmp eq i64 %1, 0
  br i1 %arraydestroy.isempty, label %arraydestroy.done1, label %arraydestroy.body.preheader

arraydestroy.body.preheader:                      ; preds = %delete.notnull
  %delete.end = getelementptr inbounds i8, ptr %call, i64 %delete.end.idx
  %_ZL5state.promoted = load i32, ptr @_ZL5state, align 4, !tbaa !5
  br label %arraydestroy.body

arraydestroy.body:                                ; preds = %arraydestroy.body.preheader, %arraydestroy.body
  %add.i4 = phi i32 [ %add.i, %arraydestroy.body ], [ %_ZL5state.promoted, %arraydestroy.body.preheader ]
  %arraydestroy.elementPast = phi ptr [ %arraydestroy.element, %arraydestroy.body ], [ %delete.end, %arraydestroy.body.preheader ]
  %arraydestroy.element = getelementptr inbounds i8, ptr %arraydestroy.elementPast, i64 -4
  %mul.i = mul i32 %add.i4, 10
  %2 = load i32, ptr %arraydestroy.element, align 4, !tbaa !9
  %add.i = add i32 %mul.i, %2
  %arraydestroy.done = icmp eq ptr %arraydestroy.element, %call
  br i1 %arraydestroy.done, label %arraydestroy.done1.loopexit, label %arraydestroy.body

arraydestroy.done1.loopexit:                      ; preds = %arraydestroy.body
  store i32 %add.i, ptr @_ZL5state, align 4, !tbaa !5
  br label %arraydestroy.done1

arraydestroy.done1:                               ; preds = %arraydestroy.done1.loopexit, %delete.notnull
  %3 = add i64 %delete.end.idx, 8
  tail call void @_ZdaPvm(ptr noundef %0, i64 noundef %3) #6
  %4 = load i32, ptr @_ZL5state, align 4, !tbaa !5
  br label %return

return:                                           ; preds = %entry, %arraydestroy.done1
  %retval.0 = phi i32 [ %4, %arraydestroy.done1 ], [ 7, %entry ]
  ret i32 %retval.0
}

; Function Attrs: mustprogress noinline nounwind uwtable
define internal fastcc noalias noundef ptr @_ZL10make_itemsj(i32 noundef %v) unnamed_addr #1 {
entry:
  %call = tail call noalias noundef dereferenceable_or_null(16) ptr @_ZnamRKSt9nothrow_t(i64 noundef 16, ptr noundef nonnull align 1 dereferenceable(1) @_ZSt7nothrow) #7
  %new.isnull = icmp eq ptr %call, null
  br i1 %new.isnull, label %new.cont, label %new.notnull

new.notnull:                                      ; preds = %entry
  store i64 2, ptr %call, align 8
  %0 = getelementptr inbounds nuw i8, ptr %call, i64 8
  store i32 %v, ptr %0, align 8, !tbaa !9
  %array.exp.next = getelementptr inbounds nuw i8, ptr %call, i64 12
  %add = add i32 %v, 1
  store i32 %add, ptr %array.exp.next, align 4, !tbaa !9
  br label %new.cont

new.cont:                                         ; preds = %new.notnull, %entry
  %1 = phi ptr [ %0, %new.notnull ], [ null, %entry ]
  ret ptr %1
}

; Function Attrs: nobuiltin nounwind
declare void @_ZdaPvm(ptr noundef, i64 noundef) local_unnamed_addr #2

; Function Attrs: mustprogress nounwind uwtable
define dso_local i32 @nothrow_aligned(i32 noundef %value) local_unnamed_addr #0 {
entry:
  store i32 0, ptr @_ZL5state, align 4, !tbaa !5
  %call = tail call fastcc noundef ptr @_ZL10make_largej(i32 noundef %value)
  %tobool.not = icmp eq ptr %call, null
  br i1 %tobool.not, label %return, label %if.end

if.end:                                           ; preds = %entry
  %0 = load i32, ptr %call, align 32, !tbaa !11
  %1 = load i32, ptr @_ZL5state, align 4, !tbaa !5
  %mul.i = mul i32 %1, 10
  %add.i = add i32 %mul.i, %0
  store i32 %add.i, ptr @_ZL5state, align 4, !tbaa !5
  tail call void @_ZdlPvmSt11align_val_t(ptr noundef %call, i64 noundef 32, i64 noundef 32) #6
  %2 = load i32, ptr @_ZL5state, align 4, !tbaa !5
  %add = add i32 %2, %0
  br label %return

return:                                           ; preds = %entry, %if.end
  %retval.0 = phi i32 [ %add, %if.end ], [ 7, %entry ]
  ret i32 %retval.0
}

; Function Attrs: mustprogress noinline nounwind uwtable
define internal fastcc noalias noundef ptr @_ZL10make_largej(i32 noundef %v) unnamed_addr #1 {
entry:
  %call = tail call noalias noundef align 32 dereferenceable_or_null(32) ptr @_ZnwmSt11align_val_tRKSt9nothrow_t(i64 noundef 32, i64 noundef 32, ptr noundef nonnull align 1 dereferenceable(1) @_ZSt7nothrow) #7
  %new.isnull = icmp eq ptr %call, null
  br i1 %new.isnull, label %new.cont, label %new.notnull

new.notnull:                                      ; preds = %entry
  tail call void @llvm.memset.p0.i64(ptr noundef nonnull align 32 dereferenceable(32) %call, i8 0, i64 32, i1 false)
  store i32 %v, ptr %call, align 32, !tbaa !11
  br label %new.cont

new.cont:                                         ; preds = %new.notnull, %entry
  %0 = phi ptr [ %call, %new.notnull ], [ null, %entry ]
  ret ptr %0
}

; Function Attrs: nobuiltin nounwind
declare void @_ZdlPvmSt11align_val_t(ptr noundef, i64 noundef, i64 noundef) local_unnamed_addr #2

; Function Attrs: mustprogress nounwind uwtable
define dso_local range(i32 1, 8) i32 @nothrow_request(i64 noundef %size) local_unnamed_addr #0 {
entry:
  %call = tail call fastcc noundef ptr @_ZL7requestm(i64 noundef %size)
  %tobool.not = icmp eq ptr %call, null
  br i1 %tobool.not, label %return, label %delete.notnull

delete.notnull:                                   ; preds = %entry
  tail call void @_ZdaPv(ptr noundef %call) #6
  br label %return

return:                                           ; preds = %entry, %delete.notnull
  %retval.0 = phi i32 [ 1, %delete.notnull ], [ 7, %entry ]
  ret i32 %retval.0
}

; Function Attrs: mustprogress noinline nounwind uwtable
define internal fastcc noalias noundef ptr @_ZL7requestm(i64 noundef %n) unnamed_addr #1 {
entry:
  %call = tail call noalias noundef ptr @_ZnamRKSt9nothrow_t(i64 noundef %n, ptr noundef nonnull align 1 dereferenceable(1) @_ZSt7nothrow) #7
  ret ptr %call
}

; Function Attrs: nobuiltin nounwind
declare void @_ZdaPv(ptr noundef) local_unnamed_addr #2

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(write, argmem: none, inaccessiblemem: none) uwtable
define dso_local noundef range(i32 0, -1) i32 @placement_local(i32 noundef %value) local_unnamed_addr #3 {
entry:
  store i32 %value, ptr @_ZL5state, align 4, !tbaa !5
  %add = shl i32 %value, 1
  ret i32 %add
}

; Function Attrs: mustprogress nounwind uwtable
define dso_local i32 @placement_reuse(i32 noundef %value) local_unnamed_addr #0 {
entry:
  store i32 0, ptr @_ZL5state, align 4, !tbaa !5
  %call = tail call fastcc noundef ptr @_ZL9make_itemj(i32 noundef %value)
  %tobool.not = icmp eq ptr %call, null
  br i1 %tobool.not, label %return, label %if.end

if.end:                                           ; preds = %entry
  %0 = load i32, ptr @_ZL5state, align 4, !tbaa !5
  %mul.i = mul i32 %0, 10
  %1 = load i32, ptr %call, align 4, !tbaa !9
  %add.i = add i32 %mul.i, %1
  store i32 %add.i, ptr @_ZL5state, align 4, !tbaa !5
  %add = add i32 %value, 1
  store i32 %add, ptr %call, align 4, !tbaa !9
  %mul.i5 = mul i32 %add.i, 10
  %add.i6 = add i32 %mul.i5, %add
  store i32 %add.i6, ptr @_ZL5state, align 4, !tbaa !5
  tail call void @_ZdlPvm(ptr noundef %call, i64 noundef 4) #6
  %2 = load i32, ptr @_ZL5state, align 4, !tbaa !5
  br label %return

return:                                           ; preds = %entry, %if.end
  %retval.0 = phi i32 [ %2, %if.end ], [ 7, %entry ]
  ret i32 %retval.0
}

; Function Attrs: nobuiltin nounwind allocsize(0)
declare noalias noundef ptr @_ZnwmRKSt9nothrow_t(i64 noundef, ptr noundef nonnull align 1 dereferenceable(1)) local_unnamed_addr #4

; Function Attrs: nobuiltin nounwind allocsize(0)
declare noalias noundef ptr @_ZnamRKSt9nothrow_t(i64 noundef, ptr noundef nonnull align 1 dereferenceable(1)) local_unnamed_addr #4

; Function Attrs: nobuiltin nounwind allocsize(0)
declare noalias noundef ptr @_ZnwmSt11align_val_tRKSt9nothrow_t(i64 noundef, i64 noundef, ptr noundef nonnull align 1 dereferenceable(1)) local_unnamed_addr #4

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: write)
declare void @llvm.memset.p0.i64(ptr writeonly captures(none), i8, i64, i1 immarg) #5

attributes #0 = { mustprogress nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { mustprogress noinline nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #2 = { nobuiltin nounwind "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #3 = { mustprogress nofree norecurse nosync nounwind willreturn memory(write, argmem: none, inaccessiblemem: none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #4 = { nobuiltin nounwind allocsize(0) "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #5 = { mustprogress nocallback nofree nounwind willreturn memory(argmem: write) }
attributes #6 = { builtin nounwind }
attributes #7 = { builtin nounwind allocsize(0) }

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
!8 = !{!"Simple C++ TBAA"}
!9 = !{!10, !6, i64 0}
!10 = !{!"_ZTS4Item", !6, i64 0}
!11 = !{!12, !6, i64 0}
!12 = !{!"_ZTS5Large", !6, i64 0}
