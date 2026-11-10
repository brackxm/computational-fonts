; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Single-value liveness hints consume neither poison nor pointer bytes.
declare void @llvm.fake.use(...)

define i32 @fake_use_aggregate(i32 %x) {
  %pair = insertvalue {i32, i65} poison, i32 %x, 0
  call void (...) @llvm.fake.use({i32, i65} %pair)
  %lanes = insertelement <3 x i32> poison, i32 %x, i32 1
  call void (...) @llvm.fake.use(<3 x i32> %lanes)
  %r = add i32 %x, 9
  ret i32 %r
}

define i32 @fake_use_pointer(i32 %x, i32 %index) {
  %p = alloca [2 x i32], align 4
  store [2 x i32] [i32 7, i32 19], ptr %p, align 4
  %q = getelementptr [2 x i32], ptr %p, i32 0, i32 %index
  call void (...) @llvm.fake.use(ptr %q)
  %slot = getelementptr [2 x i32], ptr %p, i32 0, i32 1
  store i32 %x, ptr %slot, align 4
  %r = load i32, ptr %slot, align 4
  ret i32 %r
}

define i32 @fake_use_guard(i32 %x, i1 %run) {
  br i1 %run, label %use, label %done
use:
  %p = add nsw i8 127, 1
  call void (...) @llvm.fake.use(i8 noundef %p)
  br label %done
done:
  ret i32 %x
}
