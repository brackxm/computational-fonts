; ModuleID = 'languages/llvm/examples/fake-use.c'
source_filename = "languages/llvm/examples/fake-use.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(inaccessiblemem: readwrite) uwtable
define dso_local noundef i32 @live_scalar(i32 noundef %x) local_unnamed_addr #0 {
entry:
  %add = add i32 %x, 3
  %xor = xor i32 %add, 85
  notail call void (...) @llvm.fake.use(i32 %add) #2
  notail call void (...) @llvm.fake.use(i32 %x) #2
  ret i32 %xor
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(inaccessiblemem: readwrite)
declare void @llvm.fake.use(...) #1

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(inaccessiblemem: readwrite) uwtable
define dso_local i32 @live_pointer(i32 noundef %x, i32 noundef %choose) local_unnamed_addr #0 {
entry:
  %a = alloca i32, align 4
  %b = alloca i32, align 4
  %add = add i32 %x, 1
  store i32 %add, ptr %a, align 4, !tbaa !5
  %add1 = add i32 %x, 7
  store i32 %add1, ptr %b, align 4, !tbaa !5
  %tobool.not = icmp eq i32 %choose, 0
  %b.a = select i1 %tobool.not, ptr %a, ptr %b
  %0 = load i32, ptr %b.a, align 4, !tbaa !5
  notail call void (...) @llvm.fake.use(ptr nonnull %b.a) #2
  notail call void (...) @llvm.fake.use(i32 %add1) #2
  notail call void (...) @llvm.fake.use(i32 %add) #2
  notail call void (...) @llvm.fake.use(i32 %choose) #2
  notail call void (...) @llvm.fake.use(i32 %x) #2
  ret i32 %0
}

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(inaccessiblemem: readwrite) uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { mustprogress nocallback nofree nosync nounwind willreturn memory(inaccessiblemem: readwrite) }
attributes #2 = { nounwind }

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
