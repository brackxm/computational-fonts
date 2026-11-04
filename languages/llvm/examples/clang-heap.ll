; ModuleID = 'languages/llvm/examples/heap.c'
source_filename = "languages/llvm/examples/heap.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

@allocators = internal unnamed_addr constant [2 x ptr] [ptr @malloc, ptr @zero_alloc], align 16

; Function Attrs: mustprogress nounwind willreturn memory(readwrite, argmem: write) uwtable
define dso_local i32 @heap_escape(i32 noundef %value) local_unnamed_addr #0 {
entry:
  %call = tail call fastcc ptr @make_pair(i32 noundef %value)
  %tobool.not = icmp eq ptr %call, null
  br i1 %tobool.not, label %return, label %if.end

if.end:                                           ; preds = %entry
  %0 = load i32, ptr %call, align 4, !tbaa !5
  %arrayidx1 = getelementptr inbounds nuw i8, ptr %call, i64 4
  %1 = load i32, ptr %arrayidx1, align 4, !tbaa !5
  %add = add i32 %1, %0
  tail call void @free(ptr noundef %call) #12
  br label %return

return:                                           ; preds = %entry, %if.end
  %retval.0 = phi i32 [ %add, %if.end ], [ 0, %entry ]
  ret i32 %retval.0
}

; Function Attrs: mustprogress nofree noinline nounwind willreturn memory(write, argmem: none, inaccessiblemem: readwrite) uwtable
define internal fastcc noalias noundef ptr @make_pair(i32 noundef %value) unnamed_addr #1 {
entry:
  %call = tail call noalias dereferenceable_or_null(8) ptr @malloc(i64 noundef 8) #13
  %tobool.not = icmp eq ptr %call, null
  br i1 %tobool.not, label %return, label %if.end

if.end:                                           ; preds = %entry
  store i32 %value, ptr %call, align 4, !tbaa !5
  %add = add i32 %value, 7
  %arrayidx1 = getelementptr inbounds nuw i8, ptr %call, i64 4
  store i32 %add, ptr %arrayidx1, align 4, !tbaa !5
  br label %return

return:                                           ; preds = %entry, %if.end
  ret ptr %call
}

; Function Attrs: mustprogress nounwind willreturn allockind("free") memory(argmem: readwrite, inaccessiblemem: readwrite)
declare void @free(ptr allocptr noundef captures(none)) local_unnamed_addr #2

; Function Attrs: mustprogress nounwind willreturn memory(readwrite, argmem: none) uwtable
define dso_local i32 @heap_calloc(i32 noundef %count, i32 noundef %value) local_unnamed_addr #3 {
entry:
  %and = and i32 %count, 3
  %add = add nuw nsw i32 %and, 1
  %conv = zext nneg i32 %add to i64
  %call = tail call noalias ptr @calloc(i64 noundef %conv, i64 noundef 4) #14
  %tobool.not = icmp eq ptr %call, null
  br i1 %tobool.not, label %return, label %if.end

if.end:                                           ; preds = %entry
  %idxprom = zext nneg i32 %and to i64
  %arrayidx = getelementptr inbounds nuw i32, ptr %call, i64 %idxprom
  store i32 %value, ptr %arrayidx, align 4, !tbaa !5
  %0 = load i32, ptr %call, align 4, !tbaa !5
  %xor = xor i32 %0, %value
  tail call void @free(ptr noundef %call) #12
  br label %return

return:                                           ; preds = %entry, %if.end
  %retval.0 = phi i32 [ %xor, %if.end ], [ 0, %entry ]
  ret i32 %retval.0
}

; Function Attrs: mustprogress nofree nounwind willreturn allockind("alloc,zeroed") allocsize(0,1) memory(inaccessiblemem: readwrite)
declare noalias noundef ptr @calloc(i64 noundef, i64 noundef) local_unnamed_addr #4

; Function Attrs: mustprogress nounwind willreturn memory(readwrite, argmem: none) uwtable
define dso_local i32 @heap_resize(i32 noundef %value, i32 noundef %grow) local_unnamed_addr #3 {
entry:
  %call = tail call noalias dereferenceable_or_null(4) ptr @malloc(i64 noundef 4) #13
  %tobool.not = icmp eq ptr %call, null
  br i1 %tobool.not, label %return, label %if.end

if.end:                                           ; preds = %entry
  store i32 %value, ptr %call, align 4, !tbaa !5
  %and = and i32 %grow, 1
  %add = add nuw nsw i32 %and, 1
  %0 = shl nuw nsw i32 %add, 2
  %mul = zext nneg i32 %0 to i64
  %call1 = tail call ptr @realloc(ptr noundef nonnull %call, i64 noundef %mul) #15
  %tobool2.not = icmp eq ptr %call1, null
  br i1 %tobool2.not, label %return.sink.split, label %if.end4

if.end4:                                          ; preds = %if.end
  %cmp = icmp eq i32 %add, 2
  br i1 %cmp, label %if.then6, label %if.end9

if.then6:                                         ; preds = %if.end4
  %add7 = add i32 %value, 7
  %arrayidx8 = getelementptr inbounds nuw i8, ptr %call1, i64 4
  store i32 %add7, ptr %arrayidx8, align 4, !tbaa !5
  br label %if.end9

if.end9:                                          ; preds = %if.then6, %if.end4
  %1 = load i32, ptr %call1, align 4, !tbaa !5
  br i1 %cmp, label %cond.true, label %cond.end

cond.true:                                        ; preds = %if.end9
  %arrayidx13 = getelementptr inbounds nuw i8, ptr %call1, i64 4
  %2 = load i32, ptr %arrayidx13, align 4, !tbaa !5
  br label %cond.end

cond.end:                                         ; preds = %if.end9, %cond.true
  %cond = phi i32 [ %2, %cond.true ], [ 0, %if.end9 ]
  %add14 = add i32 %cond, %1
  br label %return.sink.split

return.sink.split:                                ; preds = %if.end, %cond.end
  %call1.sink = phi ptr [ %call1, %cond.end ], [ %call, %if.end ]
  %retval.0.ph = phi i32 [ %add14, %cond.end ], [ 0, %if.end ]
  tail call void @free(ptr noundef %call1.sink) #12
  br label %return

return:                                           ; preds = %return.sink.split, %entry
  %retval.0 = phi i32 [ 0, %entry ], [ %retval.0.ph, %return.sink.split ]
  ret i32 %retval.0
}

; Function Attrs: mustprogress nofree nounwind willreturn allockind("alloc,uninitialized") allocsize(0) memory(inaccessiblemem: readwrite)
declare noalias noundef ptr @malloc(i64 noundef) #5

; Function Attrs: mustprogress nounwind willreturn allockind("realloc") allocsize(1) memory(argmem: readwrite, inaccessiblemem: readwrite)
declare noalias noundef ptr @realloc(ptr allocptr noundef captures(none), i64 noundef) local_unnamed_addr #6

; Function Attrs: mustprogress nounwind willreturn memory(readwrite, argmem: write) uwtable
define dso_local i32 @heap_shrink(i32 noundef %value) local_unnamed_addr #0 {
entry:
  %call = tail call fastcc ptr @make_pair(i32 noundef %value)
  %tobool.not = icmp eq ptr %call, null
  br i1 %tobool.not, label %return, label %if.end

if.end:                                           ; preds = %entry
  %call1 = tail call dereferenceable_or_null(4) ptr @realloc(ptr noundef nonnull %call, i64 noundef 4) #15
  %tobool2.not = icmp eq ptr %call1, null
  br i1 %tobool2.not, label %return.sink.split, label %if.end4

if.end4:                                          ; preds = %if.end
  %0 = load i32, ptr %call1, align 4, !tbaa !5
  br label %return.sink.split

return.sink.split:                                ; preds = %if.end, %if.end4
  %call1.sink = phi ptr [ %call1, %if.end4 ], [ %call, %if.end ]
  %retval.0.ph = phi i32 [ %0, %if.end4 ], [ 0, %if.end ]
  tail call void @free(ptr noundef %call1.sink) #12
  br label %return

return:                                           ; preds = %return.sink.split, %entry
  %retval.0 = phi i32 [ 0, %entry ], [ %retval.0.ph, %return.sink.split ]
  ret i32 %retval.0
}

; Function Attrs: nounwind uwtable
define dso_local noundef i32 @heap_indirect(i32 noundef %value, i32 noundef %which) local_unnamed_addr #7 {
entry:
  %and = and i32 %which, 1
  %idxprom = zext nneg i32 %and to i64
  %arrayidx = getelementptr inbounds nuw ptr, ptr @allocators, i64 %idxprom
  %0 = load ptr, ptr %arrayidx, align 8, !tbaa !9
  %call = tail call fastcc ptr @allocate(ptr noundef %0)
  %tobool.not = icmp eq ptr %call, null
  br i1 %tobool.not, label %return, label %if.end

if.end:                                           ; preds = %entry
  store i32 %value, ptr %call, align 4, !tbaa !5
  tail call fastcc void @release(ptr noundef %call)
  br label %return

return:                                           ; preds = %entry, %if.end
  %retval.0 = phi i32 [ %value, %if.end ], [ 0, %entry ]
  ret i32 %retval.0
}

; Function Attrs: noinline nounwind uwtable
define internal fastcc ptr @allocate(ptr noundef readonly captures(none) %f) unnamed_addr #8 {
entry:
  %call = tail call ptr %f(i64 noundef 4) #12
  ret ptr %call
}

; Function Attrs: mustprogress noinline nounwind willreturn memory(argmem: readwrite, inaccessiblemem: readwrite) uwtable
define internal fastcc void @release(ptr noundef nonnull captures(none) %p) unnamed_addr #9 {
entry:
  tail call void @free(ptr noundef %p)
  ret void
}

; Function Attrs: mustprogress nounwind willreturn memory(readwrite, argmem: read) uwtable
define dso_local i32 @heap_pointer_copy(i32 noundef %value) local_unnamed_addr #10 {
entry:
  %value.addr = alloca i32, align 4
  store i32 %value, ptr %value.addr, align 4, !tbaa !5
  %call = tail call noalias dereferenceable_or_null(8) ptr @malloc(i64 noundef 8) #13
  %tobool.not = icmp eq ptr %call, null
  br i1 %tobool.not, label %return, label %if.end

if.end:                                           ; preds = %entry
  store ptr %value.addr, ptr %call, align 8, !tbaa !11
  %call1 = call dereferenceable_or_null(16) ptr @realloc(ptr noundef nonnull %call, i64 noundef 16) #15
  %tobool2.not = icmp eq ptr %call1, null
  br i1 %tobool2.not, label %return.sink.split, label %if.end4

if.end4:                                          ; preds = %if.end
  %0 = load ptr, ptr %call1, align 8, !tbaa !11
  %1 = load i32, ptr %0, align 4, !tbaa !5
  br label %return.sink.split

return.sink.split:                                ; preds = %if.end, %if.end4
  %call1.sink = phi ptr [ %call1, %if.end4 ], [ %call, %if.end ]
  %retval.0.ph = phi i32 [ %1, %if.end4 ], [ 0, %if.end ]
  call void @free(ptr noundef %call1.sink) #12
  br label %return

return:                                           ; preds = %return.sink.split, %entry
  %retval.0 = phi i32 [ 0, %entry ], [ %retval.0.ph, %return.sink.split ]
  ret i32 %retval.0
}

; Function Attrs: mustprogress nofree nounwind willreturn memory(inaccessiblemem: readwrite) uwtable
define internal noalias noundef ptr @zero_alloc(i64 noundef %n) #11 {
entry:
  %call = tail call noalias ptr @calloc(i64 noundef 1, i64 noundef %n) #14
  ret ptr %call
}

attributes #0 = { mustprogress nounwind willreturn memory(readwrite, argmem: write) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { mustprogress nofree noinline nounwind willreturn memory(write, argmem: none, inaccessiblemem: readwrite) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #2 = { mustprogress nounwind willreturn allockind("free") memory(argmem: readwrite, inaccessiblemem: readwrite) "alloc-family"="malloc" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #3 = { mustprogress nounwind willreturn memory(readwrite, argmem: none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #4 = { mustprogress nofree nounwind willreturn allockind("alloc,zeroed") allocsize(0,1) memory(inaccessiblemem: readwrite) "alloc-family"="malloc" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #5 = { mustprogress nofree nounwind willreturn allockind("alloc,uninitialized") allocsize(0) memory(inaccessiblemem: readwrite) "alloc-family"="malloc" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #6 = { mustprogress nounwind willreturn allockind("realloc") allocsize(1) memory(argmem: readwrite, inaccessiblemem: readwrite) "alloc-family"="malloc" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #7 = { nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #8 = { noinline nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #9 = { mustprogress noinline nounwind willreturn memory(argmem: readwrite, inaccessiblemem: readwrite) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #10 = { mustprogress nounwind willreturn memory(readwrite, argmem: read) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #11 = { mustprogress nofree nounwind willreturn memory(inaccessiblemem: readwrite) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #12 = { nounwind }
attributes #13 = { nounwind allocsize(0) }
attributes #14 = { nounwind allocsize(0,1) }
attributes #15 = { nounwind allocsize(1) }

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
!9 = !{!10, !10, i64 0}
!10 = !{!"any pointer", !7, i64 0}
!11 = !{!12, !12, i64 0}
!12 = !{!"p1 int", !10, i64 0}
