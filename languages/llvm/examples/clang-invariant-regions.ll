; ModuleID = 'languages/llvm/examples/invariant-regions.cpp'
source_filename = "languages/llvm/examples/invariant-regions.cpp"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

%struct.Pair = type { i32, i32 }

@_ZZL3getjE5value = internal global i32 0, align 4
@_ZGVZL3getjE5value = internal global i64 0, align 8
@_ZZL8get_pairjjE5value = internal global %struct.Pair zeroinitializer, align 4
@_ZGVZL8get_pairjjE5value = internal global i64 0, align 8

; Function Attrs: mustprogress nofree nounwind uwtable
define dso_local i32 @invariant_static(i32 noundef %first, i32 noundef %second) local_unnamed_addr #0 {
entry:
  %0 = load atomic i8, ptr @_ZGVZL3getjE5value acquire, align 8
  %guard.uninitialized.i = icmp eq i8 %0, 0
  br i1 %guard.uninitialized.i, label %init.check.i, label %_ZL3getj.exit, !prof !5

init.check.i:                                     ; preds = %entry
  %1 = tail call i32 @__cxa_guard_acquire(ptr nonnull @_ZGVZL3getjE5value) #3
  %tobool.not.i = icmp eq i32 %1, 0
  br i1 %tobool.not.i, label %_ZL3getj.exit, label %init.i

init.i:                                           ; preds = %init.check.i
  %add.i = add i32 %first, 7
  store i32 %add.i, ptr @_ZZL3getjE5value, align 4, !tbaa !6
  %2 = tail call ptr @llvm.invariant.start.p0(i64 4, ptr nonnull @_ZZL3getjE5value)
  tail call void @__cxa_guard_release(ptr nonnull @_ZGVZL3getjE5value) #3
  br label %_ZL3getj.exit

_ZL3getj.exit:                                    ; preds = %entry, %init.check.i, %init.i
  %3 = load i32, ptr @_ZZL3getjE5value, align 4, !tbaa !6
  %4 = load atomic i8, ptr @_ZGVZL3getjE5value acquire, align 8
  %guard.uninitialized.i2 = icmp eq i8 %4, 0
  br i1 %guard.uninitialized.i2, label %init.check.i3, label %_ZL3getj.exit7, !prof !5

init.check.i3:                                    ; preds = %_ZL3getj.exit
  %5 = tail call i32 @__cxa_guard_acquire(ptr nonnull @_ZGVZL3getjE5value) #3
  %tobool.not.i4 = icmp eq i32 %5, 0
  br i1 %tobool.not.i4, label %_ZL3getj.exit7, label %init.i5

init.i5:                                          ; preds = %init.check.i3
  %add.i6 = add i32 %second, 7
  store i32 %add.i6, ptr @_ZZL3getjE5value, align 4, !tbaa !6
  %6 = tail call ptr @llvm.invariant.start.p0(i64 4, ptr nonnull @_ZZL3getjE5value)
  tail call void @__cxa_guard_release(ptr nonnull @_ZGVZL3getjE5value) #3
  br label %_ZL3getj.exit7

_ZL3getj.exit7:                                   ; preds = %_ZL3getj.exit, %init.check.i3, %init.i5
  %7 = load i32, ptr @_ZZL3getjE5value, align 4, !tbaa !6
  %mul = mul i32 %3, 100
  %add = add i32 %7, %mul
  ret i32 %add
}

; Function Attrs: mustprogress nofree nounwind uwtable
define dso_local i32 @invariant_record(i32 noundef %first, i32 noundef %second) local_unnamed_addr #0 {
entry:
  %0 = load atomic i8, ptr @_ZGVZL8get_pairjjE5value acquire, align 8
  %guard.uninitialized.i = icmp eq i8 %0, 0
  br i1 %guard.uninitialized.i, label %init.check.i, label %_ZL8get_pairjj.exit, !prof !5

init.check.i:                                     ; preds = %entry
  %1 = tail call i32 @__cxa_guard_acquire(ptr nonnull @_ZGVZL8get_pairjjE5value) #3
  %tobool.not.i = icmp eq i32 %1, 0
  br i1 %tobool.not.i, label %_ZL8get_pairjj.exit, label %init.i

init.i:                                           ; preds = %init.check.i
  store i32 %first, ptr @_ZZL8get_pairjjE5value, align 4, !tbaa !10
  store i32 %second, ptr getelementptr inbounds nuw (i8, ptr @_ZZL8get_pairjjE5value, i64 4), align 4, !tbaa !12
  %2 = tail call ptr @llvm.invariant.start.p0(i64 8, ptr nonnull @_ZZL8get_pairjjE5value)
  tail call void @__cxa_guard_release(ptr nonnull @_ZGVZL8get_pairjjE5value) #3
  br label %_ZL8get_pairjj.exit

_ZL8get_pairjj.exit:                              ; preds = %entry, %init.check.i, %init.i
  %3 = load i32, ptr @_ZZL8get_pairjjE5value, align 4, !tbaa !10
  %4 = load atomic i8, ptr @_ZGVZL8get_pairjjE5value acquire, align 8
  %guard.uninitialized.i6 = icmp eq i8 %4, 0
  br i1 %guard.uninitialized.i6, label %init.check.i7, label %_ZL8get_pairjj.exit10, !prof !5

init.check.i7:                                    ; preds = %_ZL8get_pairjj.exit
  %5 = tail call i32 @__cxa_guard_acquire(ptr nonnull @_ZGVZL8get_pairjjE5value) #3
  %tobool.not.i8 = icmp eq i32 %5, 0
  br i1 %tobool.not.i8, label %_ZL8get_pairjj.exit10, label %init.i9

init.i9:                                          ; preds = %init.check.i7
  store i32 %second, ptr @_ZZL8get_pairjjE5value, align 4, !tbaa !10
  store i32 %first, ptr getelementptr inbounds nuw (i8, ptr @_ZZL8get_pairjjE5value, i64 4), align 4, !tbaa !12
  %6 = tail call ptr @llvm.invariant.start.p0(i64 8, ptr nonnull @_ZZL8get_pairjjE5value)
  tail call void @__cxa_guard_release(ptr nonnull @_ZGVZL8get_pairjjE5value) #3
  br label %_ZL8get_pairjj.exit10

_ZL8get_pairjj.exit10:                            ; preds = %_ZL8get_pairjj.exit, %init.check.i7, %init.i9
  %7 = load i32, ptr getelementptr inbounds nuw (i8, ptr @_ZZL8get_pairjjE5value, i64 4), align 4, !tbaa !12
  %mul = mul i32 %3, 100
  %add = add i32 %7, %mul
  ret i32 %add
}

; Function Attrs: nofree nounwind
declare i32 @__cxa_guard_acquire(ptr) local_unnamed_addr #1

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare ptr @llvm.invariant.start.p0(i64 immarg, ptr captures(none)) #2

; Function Attrs: nofree nounwind
declare void @__cxa_guard_release(ptr) local_unnamed_addr #1

attributes #0 = { mustprogress nofree nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { nofree nounwind }
attributes #2 = { mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #3 = { nounwind }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
!5 = !{!"branch_weights", i32 1, i32 1048575}
!6 = !{!7, !7, i64 0}
!7 = !{!"int", !8, i64 0}
!8 = !{!"omnipotent char", !9, i64 0}
!9 = !{!"Simple C++ TBAA"}
!10 = !{!11, !7, i64 0}
!11 = !{!"_ZTS4Pair", !7, i64 0, !7, i64 4}
!12 = !{!11, !7, i64 4}
