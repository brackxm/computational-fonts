; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; One font serves every runtime allocation count within its byte cap.
declare ptr @llvm.stacksave.p0()
declare void @llvm.stackrestore.p0(ptr)
define i8 @stack_echo(i8 %count, i8 %value) {
entry:
  %saved = call ptr @llvm.stacksave.p0()
  %array = alloca i8, i8 %count
  %last = sub i8 %count, 1
  %pointer = getelementptr inbounds i8, ptr %array, i8 %last
  store i8 %value, ptr %pointer
  %result = load i8, ptr %pointer
  call void @llvm.stackrestore.p0(ptr %saved)
  ret i8 %result
}
