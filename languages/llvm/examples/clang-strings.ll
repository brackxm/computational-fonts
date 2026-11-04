; ModuleID = 'languages/llvm/examples/strings.c'
source_filename = "languages/llvm/examples/strings.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local range(i32 0, 257) i32 @string_first(i64 noundef %word, i32 noundef %needle) local_unnamed_addr #0 {
entry:
  %data = alloca [2 x i64], align 16
  store i64 %word, ptr %data, align 16, !tbaa !5
  %arrayinit.element = getelementptr inbounds nuw i8, ptr %data, i64 8
  store i64 0, ptr %arrayinit.element, align 8, !tbaa !5
  %call = call ptr @strchr(ptr noundef nonnull dereferenceable(1) %data, i32 noundef %needle) #4
  %cmp.i = icmp eq ptr %call, %data
  br i1 %cmp.i, label %position.exit, label %if.end.i

if.end.i:                                         ; preds = %entry
  %add.ptr.i = getelementptr inbounds nuw i8, ptr %data, i64 1
  %cmp1.i = icmp eq ptr %call, %add.ptr.i
  br i1 %cmp1.i, label %position.exit, label %if.end3.i

if.end3.i:                                        ; preds = %if.end.i
  %add.ptr4.i = getelementptr inbounds nuw i8, ptr %data, i64 2
  %cmp5.i = icmp eq ptr %call, %add.ptr4.i
  br i1 %cmp5.i, label %position.exit, label %if.end7.i

if.end7.i:                                        ; preds = %if.end3.i
  %add.ptr8.i = getelementptr inbounds nuw i8, ptr %data, i64 3
  %cmp9.i = icmp eq ptr %call, %add.ptr8.i
  br i1 %cmp9.i, label %position.exit, label %if.end11.i

if.end11.i:                                       ; preds = %if.end7.i
  %add.ptr12.i = getelementptr inbounds nuw i8, ptr %data, i64 4
  %cmp13.i = icmp eq ptr %call, %add.ptr12.i
  br i1 %cmp13.i, label %position.exit, label %if.end15.i

if.end15.i:                                       ; preds = %if.end11.i
  %add.ptr16.i = getelementptr inbounds nuw i8, ptr %data, i64 5
  %cmp17.i = icmp eq ptr %call, %add.ptr16.i
  br i1 %cmp17.i, label %position.exit, label %if.end19.i

if.end19.i:                                       ; preds = %if.end15.i
  %add.ptr20.i = getelementptr inbounds nuw i8, ptr %data, i64 6
  %cmp21.i = icmp eq ptr %call, %add.ptr20.i
  br i1 %cmp21.i, label %position.exit, label %if.end23.i

if.end23.i:                                       ; preds = %if.end19.i
  %add.ptr24.i = getelementptr inbounds nuw i8, ptr %data, i64 7
  %cmp25.i = icmp eq ptr %call, %add.ptr24.i
  br i1 %cmp25.i, label %position.exit, label %if.end27.i

if.end27.i:                                       ; preds = %if.end23.i
  %cmp29.i = icmp eq ptr %call, %arrayinit.element
  %..i = select i1 %cmp29.i, i32 8, i32 256
  br label %position.exit

position.exit:                                    ; preds = %entry, %if.end.i, %if.end3.i, %if.end7.i, %if.end11.i, %if.end15.i, %if.end19.i, %if.end23.i, %if.end27.i
  %retval.0.i = phi i32 [ 0, %entry ], [ 1, %if.end.i ], [ 2, %if.end3.i ], [ 3, %if.end7.i ], [ 4, %if.end11.i ], [ 5, %if.end15.i ], [ 6, %if.end19.i ], [ 7, %if.end23.i ], [ %..i, %if.end27.i ]
  ret i32 %retval.0.i
}

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: read)
declare ptr @strchr(ptr noundef, i32 noundef) local_unnamed_addr #1

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local range(i32 0, 257) i32 @string_last(i64 noundef %word, i32 noundef %needle) local_unnamed_addr #0 {
entry:
  %data = alloca [2 x i64], align 16
  store i64 %word, ptr %data, align 16, !tbaa !5
  %arrayinit.element = getelementptr inbounds nuw i8, ptr %data, i64 8
  store i64 0, ptr %arrayinit.element, align 8, !tbaa !5
  %call = call ptr @strrchr(ptr noundef nonnull dereferenceable(1) %data, i32 noundef %needle) #4
  %cmp.i = icmp eq ptr %call, %data
  br i1 %cmp.i, label %position.exit, label %if.end.i

if.end.i:                                         ; preds = %entry
  %add.ptr.i = getelementptr inbounds nuw i8, ptr %data, i64 1
  %cmp1.i = icmp eq ptr %call, %add.ptr.i
  br i1 %cmp1.i, label %position.exit, label %if.end3.i

if.end3.i:                                        ; preds = %if.end.i
  %add.ptr4.i = getelementptr inbounds nuw i8, ptr %data, i64 2
  %cmp5.i = icmp eq ptr %call, %add.ptr4.i
  br i1 %cmp5.i, label %position.exit, label %if.end7.i

if.end7.i:                                        ; preds = %if.end3.i
  %add.ptr8.i = getelementptr inbounds nuw i8, ptr %data, i64 3
  %cmp9.i = icmp eq ptr %call, %add.ptr8.i
  br i1 %cmp9.i, label %position.exit, label %if.end11.i

if.end11.i:                                       ; preds = %if.end7.i
  %add.ptr12.i = getelementptr inbounds nuw i8, ptr %data, i64 4
  %cmp13.i = icmp eq ptr %call, %add.ptr12.i
  br i1 %cmp13.i, label %position.exit, label %if.end15.i

if.end15.i:                                       ; preds = %if.end11.i
  %add.ptr16.i = getelementptr inbounds nuw i8, ptr %data, i64 5
  %cmp17.i = icmp eq ptr %call, %add.ptr16.i
  br i1 %cmp17.i, label %position.exit, label %if.end19.i

if.end19.i:                                       ; preds = %if.end15.i
  %add.ptr20.i = getelementptr inbounds nuw i8, ptr %data, i64 6
  %cmp21.i = icmp eq ptr %call, %add.ptr20.i
  br i1 %cmp21.i, label %position.exit, label %if.end23.i

if.end23.i:                                       ; preds = %if.end19.i
  %add.ptr24.i = getelementptr inbounds nuw i8, ptr %data, i64 7
  %cmp25.i = icmp eq ptr %call, %add.ptr24.i
  br i1 %cmp25.i, label %position.exit, label %if.end27.i

if.end27.i:                                       ; preds = %if.end23.i
  %cmp29.i = icmp eq ptr %call, %arrayinit.element
  %..i = select i1 %cmp29.i, i32 8, i32 256
  br label %position.exit

position.exit:                                    ; preds = %entry, %if.end.i, %if.end3.i, %if.end7.i, %if.end11.i, %if.end15.i, %if.end19.i, %if.end23.i, %if.end27.i
  %retval.0.i = phi i32 [ 0, %entry ], [ 1, %if.end.i ], [ 2, %if.end3.i ], [ 3, %if.end7.i ], [ 4, %if.end11.i ], [ 5, %if.end15.i ], [ 6, %if.end19.i ], [ 7, %if.end23.i ], [ %..i, %if.end27.i ]
  ret i32 %retval.0.i
}

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: read)
declare ptr @strrchr(ptr noundef, i32 noundef) local_unnamed_addr #1

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local i64 @string_copy(i64 noundef %word) local_unnamed_addr #0 {
entry:
  %source = alloca [2 x i64], align 16
  %dest = alloca [2 x i64], align 16
  store i64 %word, ptr %source, align 16, !tbaa !5
  %arrayinit.element = getelementptr inbounds nuw i8, ptr %source, i64 8
  store i64 0, ptr %arrayinit.element, align 8, !tbaa !5
  call void @llvm.memset.p0.i64(ptr noundef nonnull align 16 dereferenceable(16) %dest, i8 -1, i64 16, i1 false)
  %call = call ptr @strcpy(ptr noundef nonnull dereferenceable(1) %dest, ptr noundef nonnull dereferenceable(1) %source) #4
  %0 = load i64, ptr %dest, align 16
  ret i64 %0
}

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: readwrite)
declare ptr @strcpy(ptr noalias noundef returned writeonly, ptr noalias noundef readonly captures(none)) local_unnamed_addr #2

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local range(i32 0, 257) i32 @string_copy_end(i64 noundef %word) local_unnamed_addr #0 {
entry:
  %source = alloca [2 x i64], align 16
  %dest = alloca [2 x i64], align 16
  store i64 %word, ptr %source, align 16, !tbaa !5
  %arrayinit.element = getelementptr inbounds nuw i8, ptr %source, i64 8
  store i64 0, ptr %arrayinit.element, align 8, !tbaa !5
  call void @llvm.memset.p0.i64(ptr noundef nonnull align 16 dereferenceable(16) %dest, i8 0, i64 16, i1 false)
  %call = call ptr @stpcpy(ptr noundef nonnull %dest, ptr noundef nonnull %source) #4
  %cmp.i = icmp eq ptr %call, %dest
  br i1 %cmp.i, label %position.exit, label %if.end.i

if.end.i:                                         ; preds = %entry
  %add.ptr.i = getelementptr inbounds nuw i8, ptr %dest, i64 1
  %cmp1.i = icmp eq ptr %call, %add.ptr.i
  br i1 %cmp1.i, label %position.exit, label %if.end3.i

if.end3.i:                                        ; preds = %if.end.i
  %add.ptr4.i = getelementptr inbounds nuw i8, ptr %dest, i64 2
  %cmp5.i = icmp eq ptr %call, %add.ptr4.i
  br i1 %cmp5.i, label %position.exit, label %if.end7.i

if.end7.i:                                        ; preds = %if.end3.i
  %add.ptr8.i = getelementptr inbounds nuw i8, ptr %dest, i64 3
  %cmp9.i = icmp eq ptr %call, %add.ptr8.i
  br i1 %cmp9.i, label %position.exit, label %if.end11.i

if.end11.i:                                       ; preds = %if.end7.i
  %add.ptr12.i = getelementptr inbounds nuw i8, ptr %dest, i64 4
  %cmp13.i = icmp eq ptr %call, %add.ptr12.i
  br i1 %cmp13.i, label %position.exit, label %if.end15.i

if.end15.i:                                       ; preds = %if.end11.i
  %add.ptr16.i = getelementptr inbounds nuw i8, ptr %dest, i64 5
  %cmp17.i = icmp eq ptr %call, %add.ptr16.i
  br i1 %cmp17.i, label %position.exit, label %if.end19.i

if.end19.i:                                       ; preds = %if.end15.i
  %add.ptr20.i = getelementptr inbounds nuw i8, ptr %dest, i64 6
  %cmp21.i = icmp eq ptr %call, %add.ptr20.i
  br i1 %cmp21.i, label %position.exit, label %if.end23.i

if.end23.i:                                       ; preds = %if.end19.i
  %add.ptr24.i = getelementptr inbounds nuw i8, ptr %dest, i64 7
  %cmp25.i = icmp eq ptr %call, %add.ptr24.i
  br i1 %cmp25.i, label %position.exit, label %if.end27.i

if.end27.i:                                       ; preds = %if.end23.i
  %add.ptr28.i = getelementptr inbounds nuw i8, ptr %dest, i64 8
  %cmp29.i = icmp eq ptr %call, %add.ptr28.i
  %..i = select i1 %cmp29.i, i32 8, i32 256
  br label %position.exit

position.exit:                                    ; preds = %entry, %if.end.i, %if.end3.i, %if.end7.i, %if.end11.i, %if.end15.i, %if.end19.i, %if.end23.i, %if.end27.i
  %retval.0.i = phi i32 [ 0, %entry ], [ 1, %if.end.i ], [ 2, %if.end3.i ], [ 3, %if.end7.i ], [ 4, %if.end11.i ], [ 5, %if.end15.i ], [ 6, %if.end19.i ], [ 7, %if.end23.i ], [ %..i, %if.end27.i ]
  ret i32 %retval.0.i
}

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: write)
declare void @llvm.memset.p0.i64(ptr writeonly captures(none), i8, i64, i1 immarg) #3

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: readwrite)
declare ptr @stpcpy(ptr noalias noundef writeonly, ptr noalias noundef readonly captures(none)) local_unnamed_addr #2

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local i64 @string_pad(i64 noundef %word, i32 noundef %count) local_unnamed_addr #0 {
entry:
  %source = alloca [2 x i64], align 16
  %dest = alloca [2 x i64], align 16
  store i64 %word, ptr %source, align 16, !tbaa !5
  %arrayinit.element = getelementptr inbounds nuw i8, ptr %source, i64 8
  store i64 0, ptr %arrayinit.element, align 8, !tbaa !5
  call void @llvm.memset.p0.i64(ptr noundef nonnull align 16 dereferenceable(16) %dest, i8 -1, i64 16, i1 false)
  %rem = urem i32 %count, 9
  %conv = zext nneg i32 %rem to i64
  %call = call ptr @strncpy(ptr noundef nonnull %dest, ptr noundef nonnull %source, i64 noundef %conv) #4
  %0 = load i64, ptr %dest, align 16
  ret i64 %0
}

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: readwrite)
declare ptr @strncpy(ptr noalias noundef returned writeonly, ptr noalias noundef readonly captures(none), i64 noundef) local_unnamed_addr #2

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local range(i32 0, 257) i32 @string_pad_end(i64 noundef %word, i32 noundef %count) local_unnamed_addr #0 {
entry:
  %source = alloca [2 x i64], align 16
  %dest = alloca [2 x i64], align 16
  store i64 %word, ptr %source, align 16, !tbaa !5
  %arrayinit.element = getelementptr inbounds nuw i8, ptr %source, i64 8
  store i64 0, ptr %arrayinit.element, align 8, !tbaa !5
  call void @llvm.memset.p0.i64(ptr noundef nonnull align 16 dereferenceable(16) %dest, i8 0, i64 16, i1 false)
  %rem = urem i32 %count, 9
  %conv = zext nneg i32 %rem to i64
  %call = call ptr @stpncpy(ptr noundef nonnull %dest, ptr noundef nonnull %source, i64 noundef %conv) #4
  %cmp.i = icmp eq ptr %call, %dest
  br i1 %cmp.i, label %position.exit, label %if.end.i

if.end.i:                                         ; preds = %entry
  %add.ptr.i = getelementptr inbounds nuw i8, ptr %dest, i64 1
  %cmp1.i = icmp eq ptr %call, %add.ptr.i
  br i1 %cmp1.i, label %position.exit, label %if.end3.i

if.end3.i:                                        ; preds = %if.end.i
  %add.ptr4.i = getelementptr inbounds nuw i8, ptr %dest, i64 2
  %cmp5.i = icmp eq ptr %call, %add.ptr4.i
  br i1 %cmp5.i, label %position.exit, label %if.end7.i

if.end7.i:                                        ; preds = %if.end3.i
  %add.ptr8.i = getelementptr inbounds nuw i8, ptr %dest, i64 3
  %cmp9.i = icmp eq ptr %call, %add.ptr8.i
  br i1 %cmp9.i, label %position.exit, label %if.end11.i

if.end11.i:                                       ; preds = %if.end7.i
  %add.ptr12.i = getelementptr inbounds nuw i8, ptr %dest, i64 4
  %cmp13.i = icmp eq ptr %call, %add.ptr12.i
  br i1 %cmp13.i, label %position.exit, label %if.end15.i

if.end15.i:                                       ; preds = %if.end11.i
  %add.ptr16.i = getelementptr inbounds nuw i8, ptr %dest, i64 5
  %cmp17.i = icmp eq ptr %call, %add.ptr16.i
  br i1 %cmp17.i, label %position.exit, label %if.end19.i

if.end19.i:                                       ; preds = %if.end15.i
  %add.ptr20.i = getelementptr inbounds nuw i8, ptr %dest, i64 6
  %cmp21.i = icmp eq ptr %call, %add.ptr20.i
  br i1 %cmp21.i, label %position.exit, label %if.end23.i

if.end23.i:                                       ; preds = %if.end19.i
  %add.ptr24.i = getelementptr inbounds nuw i8, ptr %dest, i64 7
  %cmp25.i = icmp eq ptr %call, %add.ptr24.i
  br i1 %cmp25.i, label %position.exit, label %if.end27.i

if.end27.i:                                       ; preds = %if.end23.i
  %add.ptr28.i = getelementptr inbounds nuw i8, ptr %dest, i64 8
  %cmp29.i = icmp eq ptr %call, %add.ptr28.i
  %..i = select i1 %cmp29.i, i32 8, i32 256
  br label %position.exit

position.exit:                                    ; preds = %entry, %if.end.i, %if.end3.i, %if.end7.i, %if.end11.i, %if.end15.i, %if.end19.i, %if.end23.i, %if.end27.i
  %retval.0.i = phi i32 [ 0, %entry ], [ 1, %if.end.i ], [ 2, %if.end3.i ], [ 3, %if.end7.i ], [ 4, %if.end11.i ], [ 5, %if.end15.i ], [ 6, %if.end19.i ], [ 7, %if.end23.i ], [ %..i, %if.end27.i ]
  ret i32 %retval.0.i
}

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: readwrite)
declare ptr @stpncpy(ptr noalias noundef writeonly, ptr noalias noundef readonly captures(none), i64 noundef) local_unnamed_addr #2

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { mustprogress nocallback nofree nounwind willreturn memory(argmem: read) "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #2 = { mustprogress nocallback nofree nounwind willreturn memory(argmem: readwrite) "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #3 = { mustprogress nocallback nofree nounwind willreturn memory(argmem: write) }
attributes #4 = { nounwind }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
!5 = !{!6, !6, i64 0}
!6 = !{!"long long", !7, i64 0}
!7 = !{!"omnipotent char", !8, i64 0}
!8 = !{!"Simple C/C++ TBAA"}
