; ModuleID = 'checks.80379cb51e8e2ff-cgu.0'
source_filename = "checks.80379cb51e8e2ff-cgu.0"
target datalayout = "e-m:o-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx11.0.0"

; checks::bounded
; Function Attrs: nofree noinline nounwind
define internal fastcc noundef i32 @_ZN6checks7bounded17hbb97c3af3dd7cd7fE(i32 noundef %a, i32 noundef %b) unnamed_addr #0 {
start:
  %_3 = icmp ugt i32 %a, %b
  br i1 %_3, label %bb1, label %bb2

bb2:                                              ; preds = %start
  %_0.i1 = mul i32 %a, 3
  %_0.i = add i32 %_0.i1, %b
  ret i32 %_0.i

bb1:                                              ; preds = %start
  tail call void @abort() #3
  unreachable
}

; Function Attrs: nofree nounwind
define noundef i32 @rust_abort_guard(i32 noundef %a, i32 noundef %b) unnamed_addr #1 {
start:
; call checks::bounded
  %_0 = tail call fastcc noundef i32 @_ZN6checks7bounded17hbb97c3af3dd7cd7fE(i32 noundef %a, i32 noundef %b) #4
  ret i32 %_0
}

; Function Attrs: nofree nounwind
define noundef i32 @rust_checked_call(i32 noundef %which, i32 noundef %a, i32 noundef %b) unnamed_addr #1 {
start:
  %_4 = and i32 %which, 1
  %0 = icmp eq i32 %_4, 0
  br i1 %0, label %bb4, label %bb1

bb4:                                              ; preds = %start
  %1 = xor i32 %b, %a
  br label %bb5

bb1:                                              ; preds = %start
; call checks::bounded
  %_5 = tail call fastcc noundef i32 @_ZN6checks7bounded17hbb97c3af3dd7cd7fE(i32 noundef %a, i32 noundef %b) #4
  %_0.i = add i32 %_5, 9
  br label %bb5

bb5:                                              ; preds = %bb1, %bb4
  %_0.sroa.0.0 = phi i32 [ %1, %bb4 ], [ %_0.i, %bb1 ]
  ret i32 %_0.sroa.0.0
}

; Function Attrs: cold nofree noreturn nounwind
declare void @abort() unnamed_addr #2

attributes #0 = { nofree noinline nounwind "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #1 = { nofree nounwind "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #2 = { cold nofree noreturn nounwind "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #3 = { noreturn nounwind }
attributes #4 = { nounwind }

!llvm.module.flags = !{!0}
!llvm.ident = !{!1}

!0 = !{i32 8, !"PIC Level", i32 2}
!1 = !{!"rustc version 1.90.0 (1159e78c4 2025-09-14)"}
