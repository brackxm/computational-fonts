; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Per-iteration disjoint accesses may alias across adjacent iterations.
declare void @llvm.experimental.noalias.scope.decl(metadata)

define i32 @scope_shift(i32 %x) {
entry:
  %a = alloca [3 x i32], align 4
  store [3 x i32] zeroinitializer, ptr %a, align 4
  store i32 %x, ptr %a, align 4
  br label %loop
loop:
  %i = phi i32 [0, %entry], [%next, %loop]
  call void @llvm.experimental.noalias.scope.decl(metadata !2)
  %p = getelementptr [3 x i32], ptr %a, i32 0, i32 %i
  %next = add i32 %i, 1
  %q = getelementptr [3 x i32], ptr %a, i32 0, i32 %next
  %old = load i32, ptr %p, align 4, !alias.scope !2
  %new = add i32 %old, 1
  store i32 %new, ptr %q, align 4, !noalias !2
  %more = icmp ult i32 %next, 2
  br i1 %more, label %loop, label %done
done:
  %last = getelementptr [3 x i32], ptr %a, i32 0, i32 2
  %r = load i32, ptr %last, align 4
  ret i32 %r
}

define i32 @scope_branch(i32 %x, i1 %choose) {
  br i1 %choose, label %yes, label %no
yes:
  call void @llvm.experimental.noalias.scope.decl(metadata !2)
  %a = add i32 %x, 3
  ret i32 %a
no:
  call void @llvm.experimental.noalias.scope.decl(metadata !2)
  %b = xor i32 %x, 85
  ret i32 %b
}

define i32 @plus(i32 %x) { %r = add i32 %x, 7
  ret i32 %r }
define i32 @mask(i32 %x) { %r = xor i32 %x, 85
  ret i32 %r }
define i32 @scope_callback(i32 %x, i1 %choose) {
  call void @llvm.experimental.noalias.scope.decl(metadata !2)
  %p = select i1 %choose, ptr @plus, ptr @mask
  %r = call i32 %p(i32 %x), !callees !3
  ret i32 %r
}

!0 = distinct !{!0, !"domain"}
!1 = distinct !{!1, !0, !"scope"}
!2 = !{!1}
!3 = !{ptr @plus, ptr @mask}
