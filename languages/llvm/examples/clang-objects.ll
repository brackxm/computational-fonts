; ModuleID = 'languages/llvm/examples/objects.cpp'
source_filename = "languages/llvm/examples/objects.cpp"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

$_ZN3Add3runEj = comdat any

$_ZN4Base3runEj = comdat any

$_ZN3Xor3runEj = comdat any

$_ZTV3Add = comdat any

$_ZTV4Base = comdat any

$_ZTV3Xor = comdat any

@_ZTV3Add = linkonce_odr dso_local unnamed_addr constant { [3 x ptr] } { [3 x ptr] [ptr null, ptr null, ptr @_ZN3Add3runEj] }, comdat, align 8
@_ZTV4Base = linkonce_odr dso_local unnamed_addr constant { [3 x ptr] } { [3 x ptr] [ptr null, ptr null, ptr @_ZN4Base3runEj] }, comdat, align 8
@_ZTV3Xor = linkonce_odr dso_local unnamed_addr constant { [3 x ptr] } { [3 x ptr] [ptr null, ptr null, ptr @_ZN3Xor3runEj] }, comdat, align 8

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable
define dso_local noundef ptr @_ZnwmPv(i64 noundef %0, ptr noundef readnone returned %1) local_unnamed_addr #0 {
  ret ptr %1
}

; Function Attrs: mustprogress nounwind uwtable
define dso_local noundef i32 @virtual_dispatch(i32 noundef %0, i32 noundef %1, i32 noundef %2) local_unnamed_addr #1 {
  %4 = alloca [16 x i8], align 8
  call void @llvm.lifetime.start.p0(i64 16, ptr nonnull %4) #6
  %5 = and i32 %0, 1
  %6 = icmp eq i32 %5, 0
  %7 = call ptr @llvm.launder.invariant.group.p0(ptr nonnull %4)
  %8 = call ptr @llvm.launder.invariant.group.p0(ptr nonnull %4)
  store ptr getelementptr inbounds inrange(-16, 8) (i8, ptr @_ZTV4Base, i64 16), ptr %8, align 8, !tbaa !8, !invariant.group !11
  %9 = call ptr @llvm.strip.invariant.group.p0(ptr nonnull %4)
  %10 = getelementptr inbounds i8, ptr %9, i64 8
  %11 = select i1 %6, ptr getelementptr inbounds inrange(-16, 8) (i8, ptr @_ZTV3Xor, i64 16), ptr getelementptr inbounds inrange(-16, 8) (i8, ptr @_ZTV3Add, i64 16)
  store ptr %11, ptr %7, align 8, !tbaa !8, !invariant.group !11
  store i32 %1, ptr %10, align 8, !tbaa !12
  %12 = load ptr, ptr %11, align 8, !invariant.load !11
  %13 = call noundef i32 %12(ptr noundef nonnull align 8 dereferenceable(12) %7, i32 noundef %2) #6
  call void @llvm.lifetime.end.p0(i64 16, ptr nonnull %4) #6
  ret i32 %13
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.start.p0(i64 immarg, ptr nocapture) #2

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(inaccessiblemem: readwrite)
declare ptr @llvm.launder.invariant.group.p0(ptr) #3

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.end.p0(i64 immarg, ptr nocapture) #2

; Function Attrs: mustprogress noinline nounwind uwtable
define dso_local noundef i32 @_Z6invokeP4Basej(ptr noundef %0, i32 noundef %1) local_unnamed_addr #4 {
  %3 = load ptr, ptr %0, align 8, !tbaa !8, !invariant.group !11
  %4 = load ptr, ptr %3, align 8, !invariant.load !11
  %5 = tail call noundef i32 %4(ptr noundef nonnull align 8 dereferenceable(12) %0, i32 noundef %1) #6
  ret i32 %5
}

; Function Attrs: mustprogress nounwind uwtable
define dso_local noundef i32 @virtual_reconstruct(i32 noundef %0, i32 noundef %1, i32 noundef %2) local_unnamed_addr #1 {
  %4 = alloca [16 x i8], align 8
  call void @llvm.lifetime.start.p0(i64 16, ptr nonnull %4) #6
  %5 = call ptr @llvm.launder.invariant.group.p0(ptr nonnull %4)
  %6 = call ptr @llvm.launder.invariant.group.p0(ptr nonnull %4)
  store ptr getelementptr inbounds inrange(-16, 8) (i8, ptr @_ZTV4Base, i64 16), ptr %6, align 8, !tbaa !8, !invariant.group !11
  store ptr getelementptr inbounds inrange(-16, 8) (i8, ptr @_ZTV3Add, i64 16), ptr %5, align 8, !tbaa !8, !invariant.group !11
  %7 = call ptr @llvm.strip.invariant.group.p0(ptr nonnull %4)
  %8 = getelementptr inbounds i8, ptr %7, i64 8
  store i32 %0, ptr %8, align 8, !tbaa !12
  %9 = call noundef i32 @_Z6invokeP4Basej(ptr noundef nonnull %5, i32 noundef %2)
  %10 = call ptr @llvm.launder.invariant.group.p0(ptr nonnull %4)
  %11 = call ptr @llvm.launder.invariant.group.p0(ptr nonnull %4)
  store ptr getelementptr inbounds inrange(-16, 8) (i8, ptr @_ZTV4Base, i64 16), ptr %11, align 8, !tbaa !8, !invariant.group !11
  store ptr getelementptr inbounds inrange(-16, 8) (i8, ptr @_ZTV3Xor, i64 16), ptr %10, align 8, !tbaa !8, !invariant.group !11
  store i32 %1, ptr %8, align 8, !tbaa !12
  %12 = call noundef i32 @_Z6invokeP4Basej(ptr noundef nonnull %10, i32 noundef %2)
  %13 = add i32 %12, %9
  call void @llvm.lifetime.end.p0(i64 16, ptr nonnull %4) #6
  ret i32 %13
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare ptr @llvm.strip.invariant.group.p0(ptr) #5

; Function Attrs: mustprogress noinline nounwind uwtable
define linkonce_odr dso_local noundef i32 @_ZN3Add3runEj(ptr noundef nonnull align 8 dereferenceable(12) %0, i32 noundef %1) unnamed_addr #4 comdat align 2 {
  %3 = tail call ptr @llvm.strip.invariant.group.p0(ptr nonnull %0)
  %4 = getelementptr inbounds i8, ptr %3, i64 8
  %5 = load i32, ptr %4, align 8, !tbaa !12
  %6 = add i32 %5, %1
  ret i32 %6
}

; Function Attrs: mustprogress nounwind uwtable
define linkonce_odr dso_local noundef i32 @_ZN4Base3runEj(ptr noundef nonnull align 8 dereferenceable(12) %0, i32 noundef %1) unnamed_addr #1 comdat align 2 {
  %3 = tail call ptr @llvm.strip.invariant.group.p0(ptr nonnull %0)
  %4 = getelementptr inbounds i8, ptr %3, i64 8
  %5 = load i32, ptr %4, align 8, !tbaa !12
  %6 = add i32 %5, %1
  ret i32 %6
}

; Function Attrs: mustprogress noinline nounwind uwtable
define linkonce_odr dso_local noundef i32 @_ZN3Xor3runEj(ptr noundef nonnull align 8 dereferenceable(12) %0, i32 noundef %1) unnamed_addr #4 comdat align 2 {
  %3 = tail call ptr @llvm.strip.invariant.group.p0(ptr nonnull %0)
  %4 = getelementptr inbounds i8, ptr %3, i64 8
  %5 = load i32, ptr %4, align 8, !tbaa !12
  %6 = xor i32 %5, %1
  ret i32 %6
}

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { mustprogress nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #2 = { mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #3 = { mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(inaccessiblemem: readwrite) }
attributes #4 = { mustprogress noinline nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #5 = { mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none) }
attributes #6 = { nounwind }

!llvm.module.flags = !{!0, !1, !3, !4, !5, !6}
!llvm.ident = !{!7}

!0 = !{i32 1, !"StrictVTablePointers", i32 1}
!1 = !{i32 3, !"StrictVTablePointersRequirement", !2}
!2 = !{!"StrictVTablePointers", i32 1}
!3 = !{i32 1, !"wchar_size", i32 4}
!4 = !{i32 8, !"PIC Level", i32 2}
!5 = !{i32 7, !"PIE Level", i32 2}
!6 = !{i32 7, !"uwtable", i32 2}
!7 = !{!"Apple clang version 17.0.0 (clang-1700.6.4.2)"}
!8 = !{!9, !9, i64 0}
!9 = !{!"vtable pointer", !10, i64 0}
!10 = !{!"Simple C++ TBAA"}
!11 = !{}
!12 = !{!13, !14, i64 8}
!13 = !{!"_ZTS4Base", !14, i64 8}
!14 = !{!"int", !15, i64 0}
!15 = !{!"omnipotent char", !10, i64 0}
