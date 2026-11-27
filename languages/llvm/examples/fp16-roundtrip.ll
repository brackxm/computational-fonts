; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare i16 @llvm.convert.to.fp16.f64(double)
declare float @llvm.convert.from.fp16.f32(i16)
declare double @llvm.convert.from.fp16.f64(i16)

%fp16_result = type { i16, i32, i64 }

define %fp16_result @fp16_roundtrip(i64 %bits) {
  %source = bitcast i64 %bits to double
  %packed = call i16 @llvm.convert.to.fp16.f64(double %source)
  %single = call float @llvm.convert.from.fp16.f32(i16 %packed)
  %wide = call double @llvm.convert.from.fp16.f64(i16 %packed)
  %single_bits = bitcast float %single to i32
  %wide_bits = bitcast double %wide to i64
  %r0 = insertvalue %fp16_result poison, i16 %packed, 0
  %r1 = insertvalue %fp16_result %r0, i32 %single_bits, 1
  %r2 = insertvalue %fp16_result %r1, i64 %wide_bits, 2
  ret %fp16_result %r2
}
