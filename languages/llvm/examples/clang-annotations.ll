; ModuleID = 'languages/llvm/examples/annotations.c'
source_filename = "languages/llvm/examples/annotations.c"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

%struct.Annotated = type { i32 }

@.str = private unnamed_addr constant [10 x i8] c"value-tag\00", section "llvm.metadata"
@.str.1 = private unnamed_addr constant [38 x i8] c"languages/llvm/examples/annotations.c\00", section "llvm.metadata"
@.str.2 = private unnamed_addr constant [10 x i8] c"local-tag\00", section "llvm.metadata"
@.args = private unnamed_addr constant { i32 } { i32 7 }, section "llvm.metadata"
@.str.3 = private unnamed_addr constant [10 x i8] c"field-tag\00", section "llvm.metadata"

; Function Attrs: nounwind uwtable
define dso_local i32 @annotated_value(i32 noundef %x) #0 {
entry:
  %x.addr = alloca i32, align 4
  store i32 %x, ptr %x.addr, align 4, !tbaa !5
  %0 = load i32, ptr %x.addr, align 4, !tbaa !5
  %1 = call i32 @llvm.annotation.i32.p0(i32 %0, ptr @.str, ptr @.str.1, i32 6)
  %add = add i32 %1, 3
  ret i32 %add
}

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(inaccessiblemem: readwrite)
declare i32 @llvm.annotation.i32.p0(i32, ptr, ptr, i32) #1

; Function Attrs: nounwind uwtable
define dso_local i32 @annotated_variable(i32 noundef %x) #0 {
entry:
  %x.addr = alloca i32, align 4
  %y = alloca i32, align 4
  store i32 %x, ptr %x.addr, align 4, !tbaa !5
  call void @llvm.var.annotation.p0.p0(ptr %y, ptr @.str.2, ptr @.str.1, i32 9, ptr @.args)
  %0 = load i32, ptr %x.addr, align 4, !tbaa !5
  store i32 %0, ptr %y, align 4, !tbaa !5
  %1 = load i32, ptr %y, align 4, !tbaa !5
  %add = add i32 %1, 5
  ret i32 %add
}

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(inaccessiblemem: readwrite)
declare void @llvm.var.annotation.p0.p0(ptr, ptr, ptr, i32, ptr) #1

; Function Attrs: nounwind uwtable
define dso_local i32 @annotated_field(i32 noundef %x) #0 {
entry:
  %x.addr = alloca i32, align 4
  %d = alloca %struct.Annotated, align 4
  store i32 %x, ptr %x.addr, align 4, !tbaa !5
  %0 = load i32, ptr %x.addr, align 4, !tbaa !5
  %x1 = getelementptr inbounds nuw %struct.Annotated, ptr %d, i32 0, i32 0
  %1 = call ptr @llvm.ptr.annotation.p0.p0(ptr %x1, ptr @.str.3, ptr @.str.1, i32 4, ptr null)
  store i32 %0, ptr %1, align 4, !tbaa !9
  %x2 = getelementptr inbounds nuw %struct.Annotated, ptr %d, i32 0, i32 0
  %2 = call ptr @llvm.ptr.annotation.p0.p0(ptr %x2, ptr @.str.3, ptr @.str.1, i32 4, ptr null)
  %3 = load i32, ptr %2, align 4, !tbaa !9
  %add = add i32 %3, 7
  ret i32 %add
}

; Function Attrs: nocallback nofree nosync nounwind willreturn memory(inaccessiblemem: readwrite)
declare ptr @llvm.ptr.annotation.p0.p0(ptr, ptr, ptr, i32, ptr) #1

attributes #0 = { nounwind uwtable "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { nocallback nofree nosync nounwind willreturn memory(inaccessiblemem: readwrite) }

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
!9 = !{!10, !6, i64 0}
!10 = !{!"Annotated", !6, i64 0}
