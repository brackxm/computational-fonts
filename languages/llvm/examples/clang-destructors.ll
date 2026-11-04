; ModuleID = 'languages/llvm/examples/destructors.cpp'
source_filename = "languages/llvm/examples/destructors.cpp"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

%struct.Item = type { i32 }
%struct.Checked = type { i32 }

$_ZN4ItemD2Ev = comdat any

$_ZN7CheckedD2Ev = comdat any

@_ZZ13local_cleanupE5first = internal global %struct.Item zeroinitializer, align 4
@_ZGVZ13local_cleanupE5first = internal global i64 0, align 8
@__dso_handle = external hidden global i8
@_ZZ13local_cleanupE6second = internal global %struct.Item zeroinitializer, align 4
@_ZGVZ13local_cleanupE6second = internal global i64 0, align 8
@_ZL5state = internal unnamed_addr global i32 0, align 4
@_ZZ19conditional_cleanupE5first = internal global %struct.Item zeroinitializer, align 4
@_ZGVZ19conditional_cleanupE5first = internal global i64 0, align 8
@_ZZ19conditional_cleanupE6second = internal global %struct.Item zeroinitializer, align 4
@_ZGVZ19conditional_cleanupE6second = internal global i64 0, align 8
@_ZL11first_value = internal global i32 0, align 4
@_ZL12second_value = internal global i32 0, align 4
@_ZL9first_dso = internal global i8 0, align 1
@_ZL10second_dso = internal global i8 0, align 1
@_ZZ17automatic_cleanupE4item = internal global %struct.Checked zeroinitializer, align 4
@_ZGVZ17automatic_cleanupE4item = internal global i64 0, align 8

; Function Attrs: mustprogress nounwind uwtable
define dso_local i32 @local_cleanup(i32 noundef %a, i32 noundef %b) local_unnamed_addr #0 {
entry:
  %0 = load atomic i8, ptr @_ZGVZ13local_cleanupE5first acquire, align 8
  %guard.uninitialized = icmp eq i8 %0, 0
  br i1 %guard.uninitialized, label %init.check, label %init.end, !prof !5

init.check:                                       ; preds = %entry
  %1 = tail call i32 @__cxa_guard_acquire(ptr nonnull @_ZGVZ13local_cleanupE5first) #6
  %tobool.not = icmp eq i32 %1, 0
  br i1 %tobool.not, label %init.end, label %init

init:                                             ; preds = %init.check
  store i32 %a, ptr @_ZZ13local_cleanupE5first, align 4, !tbaa !6
  %2 = tail call i32 @__cxa_atexit(ptr nonnull @_ZN4ItemD2Ev, ptr nonnull @_ZZ13local_cleanupE5first, ptr nonnull @__dso_handle) #6
  tail call void @__cxa_guard_release(ptr nonnull @_ZGVZ13local_cleanupE5first) #6
  br label %init.end

init.end:                                         ; preds = %init, %init.check, %entry
  %3 = load atomic i8, ptr @_ZGVZ13local_cleanupE6second acquire, align 8
  %guard.uninitialized1 = icmp eq i8 %3, 0
  br i1 %guard.uninitialized1, label %init.check2, label %init.end5, !prof !5

init.check2:                                      ; preds = %init.end
  %4 = tail call i32 @__cxa_guard_acquire(ptr nonnull @_ZGVZ13local_cleanupE6second) #6
  %tobool3.not = icmp eq i32 %4, 0
  br i1 %tobool3.not, label %init.end5, label %init4

init4:                                            ; preds = %init.check2
  store i32 %b, ptr @_ZZ13local_cleanupE6second, align 4, !tbaa !6
  %5 = tail call i32 @__cxa_atexit(ptr nonnull @_ZN4ItemD2Ev, ptr nonnull @_ZZ13local_cleanupE6second, ptr nonnull @__dso_handle) #6
  tail call void @__cxa_guard_release(ptr nonnull @_ZGVZ13local_cleanupE6second) #6
  br label %init.end5

init.end5:                                        ; preds = %init4, %init.check2, %init.end
  tail call void @__cxa_finalize(ptr noundef nonnull @__dso_handle) #6
  %6 = load i32, ptr @_ZL5state, align 4, !tbaa !11
  ret i32 %6
}

; Function Attrs: nofree nounwind
declare i32 @__cxa_guard_acquire(ptr) local_unnamed_addr #1

; Function Attrs: mustprogress nounwind uwtable
define linkonce_odr dso_local void @_ZN4ItemD2Ev(ptr noundef nonnull align 4 dereferenceable(4) %this) unnamed_addr #0 comdat align 2 {
entry:
  %0 = load i32, ptr @_ZL5state, align 4, !tbaa !11
  %mul.i = mul i32 %0, 10
  %1 = load i32, ptr %this, align 4, !tbaa !11
  %add.i = add i32 %mul.i, %1
  store i32 %add.i, ptr @_ZL5state, align 4, !tbaa !11
  ret void
}

; Function Attrs: nofree nounwind
declare i32 @__cxa_atexit(ptr, ptr, ptr) local_unnamed_addr #1

; Function Attrs: nofree nounwind
declare void @__cxa_guard_release(ptr) local_unnamed_addr #1

declare void @__cxa_finalize(ptr noundef) local_unnamed_addr #2

; Function Attrs: mustprogress nounwind uwtable
define dso_local i32 @conditional_cleanup(i32 noundef %which, i32 noundef %a, i32 noundef %b) local_unnamed_addr #0 {
entry:
  %0 = load atomic i8, ptr @_ZGVZ19conditional_cleanupE5first acquire, align 8
  %guard.uninitialized = icmp eq i8 %0, 0
  br i1 %guard.uninitialized, label %init.check, label %init.end, !prof !5

init.check:                                       ; preds = %entry
  %1 = tail call i32 @__cxa_guard_acquire(ptr nonnull @_ZGVZ19conditional_cleanupE5first) #6
  %tobool.not = icmp eq i32 %1, 0
  br i1 %tobool.not, label %init.end, label %init

init:                                             ; preds = %init.check
  store i32 %a, ptr @_ZZ19conditional_cleanupE5first, align 4, !tbaa !6
  %2 = tail call i32 @__cxa_atexit(ptr nonnull @_ZN4ItemD2Ev, ptr nonnull @_ZZ19conditional_cleanupE5first, ptr nonnull @__dso_handle) #6
  tail call void @__cxa_guard_release(ptr nonnull @_ZGVZ19conditional_cleanupE5first) #6
  br label %init.end

init.end:                                         ; preds = %init, %init.check, %entry
  %tobool1.not = icmp eq i32 %which, 0
  br i1 %tobool1.not, label %if.end, label %if.then

if.then:                                          ; preds = %init.end
  %3 = load atomic i8, ptr @_ZGVZ19conditional_cleanupE6second acquire, align 8
  %guard.uninitialized2 = icmp eq i8 %3, 0
  br i1 %guard.uninitialized2, label %init.check3, label %if.end, !prof !5

init.check3:                                      ; preds = %if.then
  %4 = tail call i32 @__cxa_guard_acquire(ptr nonnull @_ZGVZ19conditional_cleanupE6second) #6
  %tobool4.not = icmp eq i32 %4, 0
  br i1 %tobool4.not, label %if.end, label %init5

init5:                                            ; preds = %init.check3
  store i32 %b, ptr @_ZZ19conditional_cleanupE6second, align 4, !tbaa !6
  %5 = tail call i32 @__cxa_atexit(ptr nonnull @_ZN4ItemD2Ev, ptr nonnull @_ZZ19conditional_cleanupE6second, ptr nonnull @__dso_handle) #6
  tail call void @__cxa_guard_release(ptr nonnull @_ZGVZ19conditional_cleanupE6second) #6
  br label %if.end

if.end:                                           ; preds = %if.then, %init.check3, %init5, %init.end
  tail call void @__cxa_finalize(ptr noundef nonnull @__dso_handle) #6
  %6 = load i32, ptr @_ZL5state, align 4, !tbaa !11
  ret i32 %6
}

; Function Attrs: mustprogress nounwind uwtable
define dso_local i32 @scoped_cleanup(i32 noundef %which, i32 noundef %a, i32 noundef %b) local_unnamed_addr #0 {
entry:
  store i32 %a, ptr @_ZL11first_value, align 4, !tbaa !11
  store i32 %b, ptr @_ZL12second_value, align 4, !tbaa !11
  %call = tail call i32 @__cxa_atexit(ptr noundef nonnull @_ZL6recordPv, ptr noundef nonnull @_ZL11first_value, ptr noundef nonnull @_ZL9first_dso)
  %call1 = tail call i32 @__cxa_atexit(ptr noundef nonnull @_ZL6recordPv, ptr noundef nonnull @_ZL12second_value, ptr noundef nonnull @_ZL10second_dso)
  %tobool.not = icmp eq i32 %which, 0
  %cond = select i1 %tobool.not, ptr @_ZL10second_dso, ptr @_ZL9first_dso
  tail call void @__cxa_finalize(ptr noundef nonnull %cond) #6
  tail call void @__cxa_finalize(ptr noundef nonnull %cond) #6
  %0 = load i32, ptr @_ZL5state, align 4, !tbaa !11
  ret i32 %0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(readwrite, argmem: read, inaccessiblemem: none) uwtable
define internal void @_ZL6recordPv(ptr noundef readonly captures(none) %p) #3 {
entry:
  %0 = load i32, ptr @_ZL5state, align 4, !tbaa !11
  %mul = mul i32 %0, 10
  %1 = load i32, ptr %p, align 4, !tbaa !11
  %add = add i32 %mul, %1
  store i32 %add, ptr @_ZL5state, align 4, !tbaa !11
  ret void
}

; Function Attrs: mustprogress nounwind uwtable
define dso_local i32 @nested_cleanup(i32 noundef %a, i32 noundef %b) local_unnamed_addr #0 {
entry:
  store i32 %a, ptr @_ZL11first_value, align 4, !tbaa !11
  store i32 %b, ptr @_ZL12second_value, align 4, !tbaa !11
  %call = tail call i32 @__cxa_atexit(ptr noundef nonnull @_ZL6recordPv, ptr noundef nonnull @_ZL11first_value, ptr noundef nonnull @__dso_handle)
  %call1 = tail call i32 @__cxa_atexit(ptr noundef nonnull @_ZL13outer_cleanupPv, ptr noundef nonnull @_ZL11first_value, ptr noundef nonnull @__dso_handle)
  tail call void @__cxa_finalize(ptr noundef nonnull @__dso_handle) #6
  %0 = load i32, ptr @_ZL5state, align 4, !tbaa !11
  ret i32 %0
}

; Function Attrs: mustprogress nounwind uwtable
define internal void @_ZL13outer_cleanupPv(ptr noundef readonly captures(none) %p) #0 {
entry:
  %0 = load i32, ptr @_ZL5state, align 4, !tbaa !11
  %mul.i = mul i32 %0, 10
  %1 = load i32, ptr %p, align 4, !tbaa !11
  %add.i = add i32 %mul.i, %1
  store i32 %add.i, ptr @_ZL5state, align 4, !tbaa !11
  %call = tail call i32 @__cxa_atexit(ptr noundef nonnull @_ZL6recordPv, ptr noundef nonnull @_ZL12second_value, ptr noundef nonnull @__dso_handle)
  tail call void @__cxa_finalize(ptr noundef nonnull @__dso_handle) #6
  ret void
}

; Function Attrs: mustprogress nofree nounwind uwtable
define dso_local noundef i32 @automatic_cleanup(i32 noundef %value) local_unnamed_addr #4 {
entry:
  %0 = load atomic i8, ptr @_ZGVZ17automatic_cleanupE4item acquire, align 8
  %guard.uninitialized = icmp eq i8 %0, 0
  br i1 %guard.uninitialized, label %init.check, label %init.end, !prof !5

init.check:                                       ; preds = %entry
  %1 = tail call i32 @__cxa_guard_acquire(ptr nonnull @_ZGVZ17automatic_cleanupE4item) #6
  %tobool.not = icmp eq i32 %1, 0
  br i1 %tobool.not, label %init.end, label %init

init:                                             ; preds = %init.check
  store i32 %value, ptr @_ZZ17automatic_cleanupE4item, align 4, !tbaa !12
  %2 = tail call i32 @__cxa_atexit(ptr nonnull @_ZN7CheckedD2Ev, ptr nonnull @_ZZ17automatic_cleanupE4item, ptr nonnull @__dso_handle) #6
  tail call void @__cxa_guard_release(ptr nonnull @_ZGVZ17automatic_cleanupE4item) #6
  br label %init.end

init.end:                                         ; preds = %init, %init.check, %entry
  %xor = xor i32 %value, 7
  ret i32 %xor
}

; Function Attrs: mustprogress nounwind uwtable
define linkonce_odr dso_local void @_ZN7CheckedD2Ev(ptr noundef nonnull align 4 dereferenceable(4) %this) unnamed_addr #0 comdat align 2 {
entry:
  %0 = load i32, ptr %this, align 4, !tbaa !12
  %cmp = icmp eq i32 %0, -1
  br i1 %cmp, label %if.then, label %if.end

if.then:                                          ; preds = %entry
  tail call void @llvm.trap()
  unreachable

if.end:                                           ; preds = %entry
  %add = add i32 %0, 100
  store i32 %add, ptr @_ZL5state, align 4, !tbaa !11
  ret void
}

; Function Attrs: cold noreturn nounwind memory(inaccessiblemem: write)
declare void @llvm.trap() #5

attributes #0 = { mustprogress nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { nofree nounwind }
attributes #2 = { "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #3 = { mustprogress nofree norecurse nosync nounwind willreturn memory(readwrite, argmem: read, inaccessiblemem: none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #4 = { mustprogress nofree nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #5 = { cold noreturn nounwind memory(inaccessiblemem: write) }
attributes #6 = { nounwind }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
!5 = !{!"branch_weights", i32 1, i32 1048575}
!6 = !{!7, !8, i64 0}
!7 = !{!"_ZTS4Item", !8, i64 0}
!8 = !{!"int", !9, i64 0}
!9 = !{!"omnipotent char", !10, i64 0}
!10 = !{!"Simple C++ TBAA"}
!11 = !{!8, !8, i64 0}
!12 = !{!13, !8, i64 0}
!13 = !{!"_ZTS7Checked", !8, i64 0}
