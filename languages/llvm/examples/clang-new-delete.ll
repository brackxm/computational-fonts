; ModuleID = 'languages/llvm/examples/new-delete.cpp'
source_filename = "languages/llvm/examples/new-delete.cpp"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

$_ZN7DerivedD2Ev = comdat any

$_ZN7DerivedD0Ev = comdat any

$_ZN4BaseD2Ev = comdat any

$_ZN4BaseD0Ev = comdat any

$_ZTV7Derived = comdat any

$_ZTV4Base = comdat any

@_ZL5state = internal unnamed_addr global i32 0, align 4
@_ZTV7Derived = linkonce_odr dso_local unnamed_addr constant { [4 x ptr] } { [4 x ptr] [ptr null, ptr null, ptr @_ZN7DerivedD2Ev, ptr @_ZN7DerivedD0Ev] }, comdat, align 8
@_ZTV4Base = linkonce_odr dso_local unnamed_addr constant { [4 x ptr] } { [4 x ptr] [ptr null, ptr null, ptr @_ZN4BaseD2Ev, ptr @_ZN4BaseD0Ev] }, comdat, align 8

; Function Attrs: mustprogress nounwind uwtable
define dso_local i32 @new_scalar(i32 noundef %value) local_unnamed_addr #0 {
entry:
  store i32 0, ptr @_ZL5state, align 4, !tbaa !5
  %call = tail call fastcc noundef ptr @_ZL9make_itemj(i32 noundef %value)
  %0 = load i32, ptr %call, align 4, !tbaa !9
  %1 = load i32, ptr @_ZL5state, align 4, !tbaa !5
  %mul.i = mul i32 %1, 10
  %add.i = add i32 %mul.i, %0
  store i32 %add.i, ptr @_ZL5state, align 4, !tbaa !5
  tail call void @_ZdlPvm(ptr noundef %call, i64 noundef 4) #5
  %2 = load i32, ptr @_ZL5state, align 4, !tbaa !5
  %add = add i32 %2, %0
  ret i32 %add
}

; Function Attrs: mustprogress noinline nounwind uwtable
define internal fastcc noalias noundef nonnull ptr @_ZL9make_itemj(i32 noundef %value) unnamed_addr #1 {
entry:
  %call = tail call noalias noundef nonnull dereferenceable(4) ptr @_Znwm(i64 noundef 4) #6
  store i32 %value, ptr %call, align 4, !tbaa !9
  ret ptr %call
}

; Function Attrs: nobuiltin nounwind
declare void @_ZdlPvm(ptr noundef, i64 noundef) local_unnamed_addr #2

; Function Attrs: mustprogress nounwind uwtable
define dso_local i32 @new_array(i32 noundef %value) local_unnamed_addr #0 {
entry:
  store i32 0, ptr @_ZL5state, align 4, !tbaa !5
  %call = tail call fastcc noundef ptr @_ZL10make_itemsj(i32 noundef %value)
  %0 = getelementptr inbounds i8, ptr %call, i64 -8
  %1 = load i64, ptr %0, align 4
  %delete.end.idx = shl i64 %1, 2
  %arraydestroy.isempty = icmp eq i64 %1, 0
  br i1 %arraydestroy.isempty, label %arraydestroy.done1, label %arraydestroy.body.preheader

arraydestroy.body.preheader:                      ; preds = %entry
  %delete.end = getelementptr inbounds i8, ptr %call, i64 %delete.end.idx
  %_ZL5state.promoted = load i32, ptr @_ZL5state, align 4, !tbaa !5
  br label %arraydestroy.body

arraydestroy.body:                                ; preds = %arraydestroy.body.preheader, %arraydestroy.body
  %add.i3 = phi i32 [ %add.i, %arraydestroy.body ], [ %_ZL5state.promoted, %arraydestroy.body.preheader ]
  %arraydestroy.elementPast = phi ptr [ %arraydestroy.element, %arraydestroy.body ], [ %delete.end, %arraydestroy.body.preheader ]
  %arraydestroy.element = getelementptr inbounds i8, ptr %arraydestroy.elementPast, i64 -4
  %mul.i = mul i32 %add.i3, 10
  %2 = load i32, ptr %arraydestroy.element, align 4, !tbaa !9
  %add.i = add i32 %mul.i, %2
  %arraydestroy.done = icmp eq ptr %arraydestroy.element, %call
  br i1 %arraydestroy.done, label %arraydestroy.done1.loopexit, label %arraydestroy.body

arraydestroy.done1.loopexit:                      ; preds = %arraydestroy.body
  store i32 %add.i, ptr @_ZL5state, align 4, !tbaa !5
  br label %arraydestroy.done1

arraydestroy.done1:                               ; preds = %arraydestroy.done1.loopexit, %entry
  %3 = add i64 %delete.end.idx, 8
  tail call void @_ZdaPvm(ptr noundef %0, i64 noundef %3) #5
  %4 = load i32, ptr @_ZL5state, align 4, !tbaa !5
  ret i32 %4
}

; Function Attrs: mustprogress noinline nounwind uwtable
define internal fastcc noalias noundef nonnull ptr @_ZL10make_itemsj(i32 noundef %value) unnamed_addr #1 {
entry:
  %call = tail call noalias noundef nonnull dereferenceable(16) ptr @_Znam(i64 noundef 16) #6
  store i64 2, ptr %call, align 8
  %0 = getelementptr inbounds nuw i8, ptr %call, i64 8
  store i32 %value, ptr %0, align 8, !tbaa !9
  %array.exp.next = getelementptr inbounds nuw i8, ptr %call, i64 12
  %add = add i32 %value, 1
  store i32 %add, ptr %array.exp.next, align 4, !tbaa !9
  ret ptr %0
}

; Function Attrs: nobuiltin nounwind
declare void @_ZdaPvm(ptr noundef, i64 noundef) local_unnamed_addr #2

; Function Attrs: mustprogress nounwind uwtable
define dso_local i32 @new_values(i32 noundef %value, i32 noundef %index) local_unnamed_addr #0 {
entry:
  %call = tail call fastcc noundef ptr @_ZL11make_valuesj(i32 noundef %value)
  %and = and i32 %index, 3
  %idxprom = zext nneg i32 %and to i64
  %arrayidx = getelementptr inbounds nuw i32, ptr %call, i64 %idxprom
  %0 = load i32, ptr %arrayidx, align 4, !tbaa !5
  tail call void @_ZdaPv(ptr noundef %call) #5
  ret i32 %0
}

; Function Attrs: mustprogress noinline nounwind uwtable
define internal fastcc noalias noundef nonnull ptr @_ZL11make_valuesj(i32 noundef %v) unnamed_addr #1 {
entry:
  %call = tail call noalias noundef nonnull dereferenceable(16) ptr @_Znam(i64 noundef 16) #6
  store i32 %v, ptr %call, align 4, !tbaa !5
  %array.exp.next = getelementptr inbounds nuw i8, ptr %call, i64 4
  %add = add i32 %v, 1
  store i32 %add, ptr %array.exp.next, align 4, !tbaa !5
  %array.exp.next1 = getelementptr inbounds nuw i8, ptr %call, i64 8
  %add2 = add i32 %v, 7
  store i32 %add2, ptr %array.exp.next1, align 4, !tbaa !5
  %array.exp.next3 = getelementptr inbounds nuw i8, ptr %call, i64 12
  %not = xor i32 %v, -1
  store i32 %not, ptr %array.exp.next3, align 4, !tbaa !5
  ret ptr %call
}

; Function Attrs: nobuiltin nounwind
declare void @_ZdaPv(ptr noundef) local_unnamed_addr #2

; Function Attrs: mustprogress nounwind uwtable
define dso_local i32 @new_aligned(i32 noundef %value) local_unnamed_addr #0 {
entry:
  store i32 0, ptr @_ZL5state, align 4, !tbaa !5
  %call = tail call fastcc noundef ptr @_ZL10make_largej(i32 noundef %value)
  %0 = load i32, ptr %call, align 32, !tbaa !11
  %1 = load i32, ptr @_ZL5state, align 4, !tbaa !5
  %mul.i = mul i32 %1, 10
  %add.i = add i32 %mul.i, %0
  store i32 %add.i, ptr @_ZL5state, align 4, !tbaa !5
  tail call void @_ZdlPvmSt11align_val_t(ptr noundef %call, i64 noundef 32, i64 noundef 32) #5
  %2 = load i32, ptr @_ZL5state, align 4, !tbaa !5
  %add = add i32 %2, %0
  ret i32 %add
}

; Function Attrs: mustprogress noinline nounwind uwtable
define internal fastcc noalias noundef nonnull ptr @_ZL10make_largej(i32 noundef %value) unnamed_addr #1 {
entry:
  %call = tail call noalias noundef nonnull align 32 dereferenceable(32) ptr @_ZnwmSt11align_val_t(i64 noundef 32, i64 noundef 32) #6
  tail call void @llvm.memset.p0.i64(ptr noundef nonnull align 32 dereferenceable(32) %call, i8 0, i64 32, i1 false)
  store i32 %value, ptr %call, align 32, !tbaa !11
  ret ptr %call
}

; Function Attrs: nobuiltin nounwind
declare void @_ZdlPvmSt11align_val_t(ptr noundef, i64 noundef, i64 noundef) local_unnamed_addr #2

; Function Attrs: mustprogress nounwind uwtable
define dso_local i32 @new_aligned_array(i32 noundef %value) local_unnamed_addr #0 {
entry:
  store i32 0, ptr @_ZL5state, align 4, !tbaa !5
  %call = tail call fastcc noundef ptr @_ZL16make_large_arrayj(i32 noundef %value)
  %0 = getelementptr inbounds i8, ptr %call, i64 -8
  %1 = load i64, ptr %0, align 8
  %delete.end.idx = shl i64 %1, 5
  %arraydestroy.isempty = icmp eq i64 %1, 0
  br i1 %arraydestroy.isempty, label %arraydestroy.done1, label %arraydestroy.body.preheader

arraydestroy.body.preheader:                      ; preds = %entry
  %delete.end = getelementptr inbounds i8, ptr %call, i64 %delete.end.idx
  %_ZL5state.promoted = load i32, ptr @_ZL5state, align 4, !tbaa !5
  br label %arraydestroy.body

arraydestroy.body:                                ; preds = %arraydestroy.body.preheader, %arraydestroy.body
  %add.i3 = phi i32 [ %add.i, %arraydestroy.body ], [ %_ZL5state.promoted, %arraydestroy.body.preheader ]
  %arraydestroy.elementPast = phi ptr [ %arraydestroy.element, %arraydestroy.body ], [ %delete.end, %arraydestroy.body.preheader ]
  %arraydestroy.element = getelementptr inbounds i8, ptr %arraydestroy.elementPast, i64 -32
  %mul.i = mul i32 %add.i3, 10
  %2 = load i32, ptr %arraydestroy.element, align 32, !tbaa !11
  %add.i = add i32 %mul.i, %2
  %arraydestroy.done = icmp eq ptr %arraydestroy.element, %call
  br i1 %arraydestroy.done, label %arraydestroy.done1.loopexit, label %arraydestroy.body

arraydestroy.done1.loopexit:                      ; preds = %arraydestroy.body
  store i32 %add.i, ptr @_ZL5state, align 4, !tbaa !5
  br label %arraydestroy.done1

arraydestroy.done1:                               ; preds = %arraydestroy.done1.loopexit, %entry
  %3 = getelementptr inbounds i8, ptr %call, i64 -32
  %4 = add i64 %delete.end.idx, 32
  tail call void @_ZdaPvmSt11align_val_t(ptr noundef %3, i64 noundef %4, i64 noundef 32) #5
  %5 = load i32, ptr @_ZL5state, align 4, !tbaa !5
  ret i32 %5
}

; Function Attrs: mustprogress noinline nounwind uwtable
define internal fastcc noalias noundef nonnull ptr @_ZL16make_large_arrayj(i32 noundef %value) unnamed_addr #1 {
entry:
  %call = tail call noalias noundef nonnull align 32 dereferenceable(96) ptr @_ZnamSt11align_val_t(i64 noundef 96, i64 noundef 32) #6
  %0 = getelementptr inbounds nuw i8, ptr %call, i64 24
  store i64 2, ptr %0, align 8
  %1 = getelementptr inbounds nuw i8, ptr %call, i64 32
  tail call void @llvm.memset.p0.i64(ptr noundef nonnull align 32 dereferenceable(32) %1, i8 0, i64 32, i1 false)
  store i32 %value, ptr %1, align 32, !tbaa !11
  %array.exp.next = getelementptr inbounds nuw i8, ptr %call, i64 64
  tail call void @llvm.memset.p0.i64(ptr noundef nonnull align 32 dereferenceable(32) %array.exp.next, i8 0, i64 32, i1 false)
  %add = add i32 %value, 1
  store i32 %add, ptr %array.exp.next, align 32, !tbaa !11
  ret ptr %1
}

; Function Attrs: nobuiltin nounwind
declare void @_ZdaPvmSt11align_val_t(ptr noundef, i64 noundef, i64 noundef) local_unnamed_addr #2

; Function Attrs: mustprogress nounwind uwtable
define dso_local i32 @new_virtual_delete(i32 noundef %value, i32 noundef %which) local_unnamed_addr #0 {
entry:
  store i32 0, ptr @_ZL5state, align 4, !tbaa !5
  %call = tail call fastcc noundef ptr @_ZL16make_polymorphicjj(i32 noundef %value, i32 noundef %which)
  %vtable = load ptr, ptr %call, align 8, !tbaa !13
  %vfn = getelementptr inbounds nuw i8, ptr %vtable, i64 8
  %0 = load ptr, ptr %vfn, align 8
  tail call void %0(ptr noundef nonnull align 8 dereferenceable(12) %call) #7
  %1 = load i32, ptr @_ZL5state, align 4, !tbaa !5
  ret i32 %1
}

; Function Attrs: mustprogress noinline nounwind uwtable
define internal fastcc noalias noundef nonnull ptr @_ZL16make_polymorphicjj(i32 noundef %value, i32 noundef %which) unnamed_addr #1 {
entry:
  %tobool.not = icmp eq i32 %which, 0
  %call1 = tail call noalias noundef nonnull dereferenceable(16) ptr @_Znwm(i64 noundef 16) #6
  store ptr getelementptr inbounds nuw inrange(-16, 16) (i8, ptr @_ZTV4Base, i64 16), ptr %call1, align 8, !tbaa !13
  %value.i = getelementptr inbounds nuw i8, ptr %call1, i64 8
  store i32 %value, ptr %value.i, align 8, !tbaa !15
  br i1 %tobool.not, label %cond.end, label %cond.true

cond.true:                                        ; preds = %entry
  store ptr getelementptr inbounds nuw inrange(-16, 16) (i8, ptr @_ZTV7Derived, i64 16), ptr %call1, align 8, !tbaa !13
  %extra.i = getelementptr inbounds nuw i8, ptr %call1, i64 12
  %add.i = add i32 %value, 1
  store i32 %add.i, ptr %extra.i, align 4, !tbaa !17
  br label %cond.end

cond.end:                                         ; preds = %entry, %cond.true
  ret ptr %call1
}

; Function Attrs: nobuiltin allocsize(0)
declare noundef nonnull ptr @_Znwm(i64 noundef) local_unnamed_addr #3

; Function Attrs: nobuiltin allocsize(0)
declare noundef nonnull ptr @_Znam(i64 noundef) local_unnamed_addr #3

; Function Attrs: nobuiltin allocsize(0)
declare noundef nonnull ptr @_ZnwmSt11align_val_t(i64 noundef, i64 noundef) local_unnamed_addr #3

; Function Attrs: mustprogress nocallback nofree nounwind willreturn memory(argmem: write)
declare void @llvm.memset.p0.i64(ptr writeonly captures(none), i8, i64, i1 immarg) #4

; Function Attrs: nobuiltin allocsize(0)
declare noundef nonnull ptr @_ZnamSt11align_val_t(i64 noundef, i64 noundef) local_unnamed_addr #3

; Function Attrs: mustprogress nounwind uwtable
define linkonce_odr dso_local void @_ZN7DerivedD2Ev(ptr noundef nonnull align 8 dereferenceable(16) %this) unnamed_addr #0 comdat align 2 {
entry:
  store ptr getelementptr inbounds nuw inrange(-16, 16) (i8, ptr @_ZTV7Derived, i64 16), ptr %this, align 8, !tbaa !13
  %0 = load i32, ptr @_ZL5state, align 4, !tbaa !5
  %mul = mul i32 %0, 10
  %extra = getelementptr inbounds nuw i8, ptr %this, i64 12
  %1 = load i32, ptr %extra, align 4, !tbaa !17
  %add = add i32 %mul, %1
  store i32 %add, ptr @_ZL5state, align 4, !tbaa !5
  store ptr getelementptr inbounds nuw inrange(-16, 16) (i8, ptr @_ZTV4Base, i64 16), ptr %this, align 8, !tbaa !13
  %mul.i = mul i32 %add, 10
  %value.i = getelementptr inbounds nuw i8, ptr %this, i64 8
  %2 = load i32, ptr %value.i, align 8, !tbaa !15
  %add.i = add i32 %2, %mul.i
  store i32 %add.i, ptr @_ZL5state, align 4, !tbaa !5
  ret void
}

; Function Attrs: mustprogress nounwind uwtable
define linkonce_odr dso_local void @_ZN7DerivedD0Ev(ptr noundef nonnull align 8 dereferenceable(16) %this) unnamed_addr #0 comdat align 2 {
entry:
  store ptr getelementptr inbounds nuw inrange(-16, 16) (i8, ptr @_ZTV7Derived, i64 16), ptr %this, align 8, !tbaa !13
  %0 = load i32, ptr @_ZL5state, align 4, !tbaa !5
  %mul.i = mul i32 %0, 10
  %extra.i = getelementptr inbounds nuw i8, ptr %this, i64 12
  %1 = load i32, ptr %extra.i, align 4, !tbaa !17
  %add.i = add i32 %mul.i, %1
  store i32 %add.i, ptr @_ZL5state, align 4, !tbaa !5
  store ptr getelementptr inbounds nuw inrange(-16, 16) (i8, ptr @_ZTV4Base, i64 16), ptr %this, align 8, !tbaa !13
  %mul.i.i = mul i32 %add.i, 10
  %value.i.i = getelementptr inbounds nuw i8, ptr %this, i64 8
  %2 = load i32, ptr %value.i.i, align 8, !tbaa !15
  %add.i.i = add i32 %2, %mul.i.i
  store i32 %add.i.i, ptr @_ZL5state, align 4, !tbaa !5
  tail call void @_ZdlPvm(ptr noundef %this, i64 noundef 16) #5
  ret void
}

; Function Attrs: mustprogress nounwind uwtable
define linkonce_odr dso_local void @_ZN4BaseD2Ev(ptr noundef nonnull align 8 dereferenceable(12) %this) unnamed_addr #0 comdat align 2 {
entry:
  store ptr getelementptr inbounds nuw inrange(-16, 16) (i8, ptr @_ZTV4Base, i64 16), ptr %this, align 8, !tbaa !13
  %0 = load i32, ptr @_ZL5state, align 4, !tbaa !5
  %mul = mul i32 %0, 10
  %value = getelementptr inbounds nuw i8, ptr %this, i64 8
  %1 = load i32, ptr %value, align 8, !tbaa !15
  %add = add i32 %mul, %1
  store i32 %add, ptr @_ZL5state, align 4, !tbaa !5
  ret void
}

; Function Attrs: mustprogress nounwind uwtable
define linkonce_odr dso_local void @_ZN4BaseD0Ev(ptr noundef nonnull align 8 dereferenceable(12) %this) unnamed_addr #0 comdat align 2 {
entry:
  store ptr getelementptr inbounds nuw inrange(-16, 16) (i8, ptr @_ZTV4Base, i64 16), ptr %this, align 8, !tbaa !13
  %0 = load i32, ptr @_ZL5state, align 4, !tbaa !5
  %mul.i = mul i32 %0, 10
  %value.i = getelementptr inbounds nuw i8, ptr %this, i64 8
  %1 = load i32, ptr %value.i, align 8, !tbaa !15
  %add.i = add i32 %mul.i, %1
  store i32 %add.i, ptr @_ZL5state, align 4, !tbaa !5
  tail call void @_ZdlPvm(ptr noundef %this, i64 noundef 16) #5
  ret void
}

attributes #0 = { mustprogress nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { mustprogress noinline nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #2 = { nobuiltin nounwind "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #3 = { nobuiltin allocsize(0) "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #4 = { mustprogress nocallback nofree nounwind willreturn memory(argmem: write) }
attributes #5 = { builtin nounwind }
attributes #6 = { builtin nounwind allocsize(0) }
attributes #7 = { nounwind }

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
!13 = !{!14, !14, i64 0}
!14 = !{!"vtable pointer", !8, i64 0}
!15 = !{!16, !6, i64 8}
!16 = !{!"_ZTS4Base", !6, i64 8}
!17 = !{!18, !6, i64 12}
!18 = !{!"_ZTS7Derived", !16, i64 0, !6, i64 12}
