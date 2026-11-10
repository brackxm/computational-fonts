; ModuleID = 'languages/llvm/examples/atomic-memory.c'
source_filename = "languages/llvm/examples/atomic-memory.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: mustprogress nofree nosync nounwind willreturn memory(none) uwtable
define dso_local i64 @atomic_copy_word(i64 noundef %word, i32 noundef %raw) local_unnamed_addr #0 {
entry:
  %source = alloca [8 x i8], align 16
  %dest = alloca [8 x i8], align 16
  store i64 %word, ptr %source, align 16
  store i64 1229782938247303441, ptr %dest, align 16
  %and = and i32 %raw, 1
  %tobool.not = icmp eq i32 %and, 0
  %cond = select i1 %tobool.not, i64 4, i64 8
  call void @llvm.memcpy.element.unordered.atomic.p0.p0.i64(ptr noundef nonnull align 16 %dest, ptr noundef nonnull align 16 %source, i64 noundef %cond, i32 noundef 4)
  %result.0.copyload = load i64, ptr %dest, align 16
  ret i64 %result.0.copyload
}

; Function Attrs: mustprogress nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.memcpy.element.unordered.atomic.p0.p0.i64(ptr writeonly captures(none), ptr readonly captures(none), i64, i32 immarg) #1

; Function Attrs: mustprogress nofree nosync nounwind willreturn memory(none) uwtable
define dso_local i64 @atomic_move_word(i64 noundef %word, i32 noundef %direction) local_unnamed_addr #0 {
entry:
  %data = alloca [16 x i8], align 16
  store i64 %word, ptr %data, align 16
  %add.ptr = getelementptr inbounds nuw i8, ptr %data, i64 8
  store i64 1663540288323457296, ptr %add.ptr, align 8
  %and = shl i32 %direction, 2
  %cond = and i32 %and, 4
  %add.ptr3 = getelementptr inbounds nuw i8, ptr %data, i64 4
  %idx.ext = zext nneg i32 %cond to i64
  %idx.neg = sub nsw i64 0, %idx.ext
  %add.ptr4 = getelementptr inbounds i8, ptr %add.ptr3, i64 %idx.neg
  %add.ptr7 = getelementptr inbounds nuw i8, ptr %data, i64 %idx.ext
  call void @llvm.memmove.element.unordered.atomic.p0.p0.i64(ptr noundef nonnull align 4 %add.ptr4, ptr noundef nonnull align 4 %add.ptr7, i64 noundef 8, i32 noundef 4)
  %result.0.copyload = load i64, ptr %data, align 16
  ret i64 %result.0.copyload
}

; Function Attrs: mustprogress nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.memmove.element.unordered.atomic.p0.p0.i64(ptr writeonly captures(none), ptr readonly captures(none), i64, i32 immarg) #1

; Function Attrs: mustprogress nofree nosync nounwind willreturn memory(none) uwtable
define dso_local i64 @atomic_set_word(i64 noundef %word, i32 noundef %fill, i32 noundef %raw) local_unnamed_addr #0 {
entry:
  %data = alloca [8 x i8], align 16
  store i64 %word, ptr %data, align 16
  %conv = trunc i32 %fill to i8
  %and = and i32 %raw, 1
  %tobool.not = icmp eq i32 %and, 0
  %cond = select i1 %tobool.not, i64 4, i64 8
  call void @llvm.memset.element.unordered.atomic.p0.i64(ptr noundef nonnull align 16 %data, i8 noundef zeroext %conv, i64 noundef %cond, i32 noundef 4)
  %result.0.copyload = load i64, ptr %data, align 16
  ret i64 %result.0.copyload
}

; Function Attrs: mustprogress nosync nounwind willreturn memory(argmem: write)
declare void @llvm.memset.element.unordered.atomic.p0.i64(ptr writeonly captures(none), i8, i64, i32 immarg) #2

attributes #0 = { mustprogress nofree nosync nounwind willreturn memory(none) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { mustprogress nosync nounwind willreturn memory(argmem: readwrite) }
attributes #2 = { mustprogress nosync nounwind willreturn memory(argmem: write) }

!llvm.module.flags = !{!0, !1, !2, !3}
!llvm.ident = !{!4}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{!"nixpkgs-AMD clang version 22.0.0 (https://github.com/ROCm/llvm-project/tree/rocm-7.2.3 rocm-7.2.3)"}
