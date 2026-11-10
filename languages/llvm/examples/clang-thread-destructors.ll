; ModuleID = 'languages/llvm/examples/thread-destructors.cpp'
source_filename = "languages/llvm/examples/thread-destructors.cpp"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

%struct.Item = type { i32 }
%struct.Stop = type { i32 }

$_ZN4ItemD2Ev = comdat any

$_ZN4StopD2Ev = comdat any

@_ZZ13tls_cpp_orderE5first = internal thread_local global %struct.Item { i32 1 }, align 4
@_ZGVZ13tls_cpp_orderE5first = internal thread_local unnamed_addr global i1 false, align 1
@__dso_handle = external hidden global i8
@_ZL8expected = internal unnamed_addr global i32 0, align 4
@_ZZ13tls_cpp_orderE6second = internal thread_local global %struct.Item { i32 2 }, align 4
@_ZGVZ13tls_cpp_orderE6second = internal thread_local unnamed_addr global i1 false, align 1
@_ZZ12tls_cpp_trapE6object = internal thread_local global %struct.Stop zeroinitializer, align 4
@_ZGVZ12tls_cpp_trapE6object = internal thread_local unnamed_addr global i1 false, align 1
@_ZL5state = internal unnamed_addr global i32 0, align 4
@_ZZL5touchjE6shared = internal thread_local global %struct.Item { i32 7 }, align 4
@_ZGVZL5touchjE6shared = internal thread_local unnamed_addr global i1 false, align 1

; Function Attrs: mustprogress nounwind uwtable
define dso_local noundef i32 @tls_cpp_order(i32 noundef %x, i32 noundef %choose) local_unnamed_addr #0 {
entry:
  %.b = load i1, ptr @_ZGVZ13tls_cpp_orderE5first, align 1
  br i1 %.b, label %init.end, label %init.check, !prof !5

init.check:                                       ; preds = %entry
  %0 = tail call i32 @__cxa_thread_atexit(ptr nonnull @_ZN4ItemD2Ev, ptr nonnull @_ZZ13tls_cpp_orderE5first, ptr nonnull @__dso_handle) #1
  store i1 true, ptr @_ZGVZ13tls_cpp_orderE5first, align 1
  br label %init.end

init.end:                                         ; preds = %init.check, %entry
  %1 = tail call align 4 ptr @llvm.threadlocal.address.p0(ptr align 4 @_ZZ13tls_cpp_orderE5first)
  store i32 %x, ptr %1, align 4, !tbaa !6
  store i32 %x, ptr @_ZL8expected, align 4, !tbaa !11
  %tobool.not = icmp eq i32 %choose, 0
  br i1 %tobool.not, label %if.end, label %if.then

if.then:                                          ; preds = %init.end
  %.b13 = load i1, ptr @_ZGVZ13tls_cpp_orderE6second, align 1
  br i1 %.b13, label %init.end3, label %init.check2, !prof !5

init.check2:                                      ; preds = %if.then
  %2 = tail call i32 @__cxa_thread_atexit(ptr nonnull @_ZN4ItemD2Ev, ptr nonnull @_ZZ13tls_cpp_orderE6second, ptr nonnull @__dso_handle) #1
  store i1 true, ptr @_ZGVZ13tls_cpp_orderE6second, align 1
  br label %init.end3

init.end3:                                        ; preds = %init.check2, %if.then
  %add = add i32 %x, 1
  %3 = tail call align 4 ptr @llvm.threadlocal.address.p0(ptr align 4 @_ZZ13tls_cpp_orderE6second)
  store i32 %add, ptr %3, align 4, !tbaa !6
  %mul = mul i32 %add, 10
  %add6 = add i32 %mul, %x
  store i32 %add6, ptr @_ZL8expected, align 4, !tbaa !11
  br label %if.end

if.end:                                           ; preds = %init.end3, %init.end
  %call = tail call i32 @atexit(ptr noundef nonnull @_ZL6verifyv) #1
  %add7 = add i32 %x, 7
  ret i32 %add7
}

; Function Attrs: mustprogress nounwind uwtable
define linkonce_odr dso_local void @_ZN4ItemD2Ev(ptr noundef nonnull align 4 dereferenceable(4) %this) unnamed_addr #0 comdat align 2 {
entry:
  %0 = load i32, ptr @_ZL5state, align 4, !tbaa !11
  %mul = mul i32 %0, 10
  %1 = load i32, ptr %this, align 4, !tbaa !6
  %add = add i32 %mul, %1
  store i32 %add, ptr @_ZL5state, align 4, !tbaa !11
  ret void
}

; Function Attrs: nounwind
declare i32 @__cxa_thread_atexit(ptr, ptr, ptr) local_unnamed_addr #1

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare nonnull ptr @llvm.threadlocal.address.p0(ptr nonnull) #2

; Function Attrs: nofree
declare i32 @atexit(ptr noundef) local_unnamed_addr #3

; Function Attrs: mustprogress nounwind memory(read, argmem: none, inaccessiblemem: write) uwtable
define internal void @_ZL6verifyv() #4 {
entry:
  %0 = load i32, ptr @_ZL5state, align 4, !tbaa !11
  %1 = load i32, ptr @_ZL8expected, align 4, !tbaa !11
  %cmp.not = icmp eq i32 %0, %1
  br i1 %cmp.not, label %if.end, label %if.then

if.then:                                          ; preds = %entry
  tail call void @llvm.trap()
  unreachable

if.end:                                           ; preds = %entry
  ret void
}

; Function Attrs: mustprogress nounwind uwtable
define dso_local i32 @tls_cpp_shared(i32 noundef %x) local_unnamed_addr #0 {
entry:
  %.b.i = load i1, ptr @_ZGVZL5touchjE6shared, align 1
  br i1 %.b.i, label %_ZL5touchj.exit, label %init.check.i, !prof !5

init.check.i:                                     ; preds = %entry
  %0 = tail call i32 @__cxa_thread_atexit(ptr nonnull @_ZN4ItemD2Ev, ptr nonnull @_ZZL5touchjE6shared, ptr nonnull @__dso_handle) #1
  store i1 true, ptr @_ZGVZL5touchjE6shared, align 1
  br label %_ZL5touchj.exit

_ZL5touchj.exit:                                  ; preds = %entry, %init.check.i
  %1 = tail call align 4 ptr @llvm.threadlocal.address.p0(ptr align 4 @_ZZL5touchjE6shared)
  %2 = load i32, ptr %1, align 4, !tbaa !6
  %add.i = add i32 %2, %x
  store i32 %add.i, ptr %1, align 4, !tbaa !6
  %.b.i4 = load i1, ptr @_ZGVZL5touchjE6shared, align 1
  br i1 %.b.i4, label %_ZL5touchj.exit7, label %init.check.i5, !prof !5

init.check.i5:                                    ; preds = %_ZL5touchj.exit
  %3 = tail call i32 @__cxa_thread_atexit(ptr nonnull @_ZN4ItemD2Ev, ptr nonnull @_ZZL5touchjE6shared, ptr nonnull @__dso_handle) #1
  store i1 true, ptr @_ZGVZL5touchjE6shared, align 1
  br label %_ZL5touchj.exit7

_ZL5touchj.exit7:                                 ; preds = %_ZL5touchj.exit, %init.check.i5
  %4 = load i32, ptr %1, align 4, !tbaa !6
  %add.i6 = add i32 %4, 3
  store i32 %add.i6, ptr %1, align 4, !tbaa !6
  store i32 %add.i6, ptr @_ZL8expected, align 4, !tbaa !11
  %call2 = tail call i32 @atexit(ptr noundef nonnull @_ZL6verifyv) #1
  %mul = mul i32 %add.i, 100
  %add = add i32 %add.i6, %mul
  ret i32 %add
}

; Function Attrs: mustprogress nounwind uwtable
define dso_local noundef i32 @tls_cpp_trap(i32 noundef %x) local_unnamed_addr #0 {
entry:
  %.b = load i1, ptr @_ZGVZ12tls_cpp_trapE6object, align 1
  br i1 %.b, label %init.end, label %init.check, !prof !5

init.check:                                       ; preds = %entry
  %0 = tail call i32 @__cxa_thread_atexit(ptr nonnull @_ZN4StopD2Ev, ptr nonnull @_ZZ12tls_cpp_trapE6object, ptr nonnull @__dso_handle) #1
  store i1 true, ptr @_ZGVZ12tls_cpp_trapE6object, align 1
  br label %init.end

init.end:                                         ; preds = %init.check, %entry
  %1 = tail call align 4 ptr @llvm.threadlocal.address.p0(ptr align 4 @_ZZ12tls_cpp_trapE6object)
  store i32 %x, ptr %1, align 4, !tbaa !12
  %add = add i32 %x, 1
  ret i32 %add
}

; Function Attrs: mustprogress nounwind uwtable
define linkonce_odr dso_local void @_ZN4StopD2Ev(ptr noundef nonnull align 4 dereferenceable(4) %this) unnamed_addr #0 comdat align 2 {
entry:
  %0 = load i32, ptr %this, align 4, !tbaa !12
  %cmp = icmp eq i32 %0, 13
  br i1 %cmp, label %if.then, label %if.end

if.then:                                          ; preds = %entry
  tail call void @llvm.trap()
  unreachable

if.end:                                           ; preds = %entry
  ret void
}

; Function Attrs: cold noreturn nounwind memory(inaccessiblemem: write)
declare void @llvm.trap() #5

attributes #0 = { mustprogress nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { nounwind }
attributes #2 = { mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none) }
attributes #3 = { nofree "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #4 = { mustprogress nounwind memory(read, argmem: none, inaccessiblemem: write) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #5 = { cold noreturn nounwind memory(inaccessiblemem: write) }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
!5 = !{!"branch_weights", i32 1023, i32 1}
!6 = !{!7, !8, i64 0}
!7 = !{!"_ZTS4Item", !8, i64 0}
!8 = !{!"int", !9, i64 0}
!9 = !{!"omnipotent char", !10, i64 0}
!10 = !{!"Simple C++ TBAA"}
!11 = !{!8, !8, i64 0}
!12 = !{!13, !8, i64 0}
!13 = !{!"_ZTS4Stop", !8, i64 0}
