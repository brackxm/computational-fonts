; ModuleID = 'languages/llvm/examples/thread-local.c'
source_filename = "languages/llvm/examples/thread-local.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

@tls_counter = dso_local thread_local local_unnamed_addr global i32 7, align 4
@tls_values = dso_local thread_local global [2 x i32] [i32 11, i32 19], align 4
@tls_callback_slot = dso_local thread_local local_unnamed_addr global ptr @add, align 8
@tls_cursor = dso_local thread_local local_unnamed_addr global ptr null, align 8

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(readwrite, argmem: none, inaccessiblemem: none) uwtable
define internal i32 @add(i32 noundef %x) #0 {
entry:
  %0 = tail call align 4 ptr @llvm.threadlocal.address.p0(ptr align 4 @tls_counter)
  %1 = load i32, ptr %0, align 4, !tbaa !5
  %add = add i32 %1, %x
  store i32 %add, ptr %0, align 4, !tbaa !5
  ret i32 %add
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(readwrite, argmem: none, inaccessiblemem: none) uwtable
define dso_local i32 @tls_accumulate(i32 noundef %x) local_unnamed_addr #0 {
entry:
  %0 = tail call align 4 ptr @llvm.threadlocal.address.p0(ptr align 4 @tls_counter)
  %1 = load i32, ptr %0, align 4, !tbaa !5
  %add.i = add i32 %1, %x
  %add.i2 = add i32 %add.i, 3
  store i32 %add.i2, ptr %0, align 4, !tbaa !5
  %mul = mul i32 %add.i, 100
  %add = add i32 %mul, %add.i2
  ret i32 %add
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(readwrite, argmem: none, inaccessiblemem: none) uwtable
define dso_local i32 @tls_pointer(i32 noundef %index, i32 noundef %delta) local_unnamed_addr #0 {
entry:
  %0 = tail call align 8 ptr @llvm.threadlocal.address.p0(ptr align 8 @tls_cursor)
  %1 = load ptr, ptr %0, align 8, !tbaa !9
  %cmp = icmp eq ptr %1, null
  %2 = tail call align 4 ptr @llvm.threadlocal.address.p0(ptr align 4 @tls_values)
  %and = and i32 %index, 1
  %idxprom = zext nneg i32 %and to i64
  %arrayidx = getelementptr inbounds nuw i32, ptr %2, i64 %idxprom
  store ptr %arrayidx, ptr %0, align 8, !tbaa !9
  %3 = load i32, ptr %arrayidx, align 4, !tbaa !5
  %add = add i32 %3, %delta
  store i32 %add, ptr %arrayidx, align 4, !tbaa !5
  %and1 = xor i32 %and, 1
  %idxprom2 = zext nneg i32 %and1 to i64
  %arrayidx3 = getelementptr inbounds nuw i32, ptr %2, i64 %idxprom2
  %4 = load i32, ptr %arrayidx3, align 4, !tbaa !5
  %mul = mul i32 %4, 100
  %mul5 = select i1 %cmp, i32 10000, i32 0
  %add4 = add i32 %add, %mul5
  %add6 = add i32 %add4, %mul
  ret i32 %add6
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare nonnull ptr @llvm.threadlocal.address.p0(ptr nonnull) #1

; Function Attrs: nounwind uwtable
define dso_local i32 @tls_callback(i32 noundef %x, i32 noundef %choose) local_unnamed_addr #2 {
entry:
  %and = and i32 %choose, 1
  %tobool.not = icmp eq i32 %and, 0
  br i1 %tobool.not, label %if.end, label %if.then

if.then:                                          ; preds = %entry
  %0 = tail call align 8 ptr @llvm.threadlocal.address.p0(ptr align 8 @tls_callback_slot)
  store ptr @multiply, ptr %0, align 8, !tbaa !12
  br label %if.end

if.end:                                           ; preds = %if.then, %entry
  %1 = tail call align 8 ptr @llvm.threadlocal.address.p0(ptr align 8 @tls_callback_slot)
  %2 = load ptr, ptr %1, align 8, !tbaa !12
  %call = tail call i32 %2(i32 noundef %x) #3
  store ptr @add, ptr %1, align 8, !tbaa !12
  %3 = tail call align 4 ptr @llvm.threadlocal.address.p0(ptr align 4 @tls_counter)
  %4 = load i32, ptr %3, align 4, !tbaa !5
  %add.i = add i32 %4, 3
  store i32 %add.i, ptr %3, align 4, !tbaa !5
  %mul = mul i32 %add.i, 100
  %add = add i32 %mul, %call
  ret i32 %add
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(readwrite, argmem: none, inaccessiblemem: none) uwtable
define internal i32 @multiply(i32 noundef %x) #0 {
entry:
  %0 = tail call align 4 ptr @llvm.threadlocal.address.p0(ptr align 4 @tls_counter)
  %1 = load i32, ptr %0, align 4, !tbaa !5
  %mul = mul i32 %1, %x
  store i32 %mul, ptr %0, align 4, !tbaa !5
  ret i32 %mul
}

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(readwrite, argmem: none, inaccessiblemem: none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none) }
attributes #2 = { nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #3 = { nounwind }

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
!10 = !{!"p1 int", !11, i64 0}
!11 = !{!"any pointer", !7, i64 0}
!12 = !{!11, !11, i64 0}
