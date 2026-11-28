; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare float @llvm.experimental.constrained.sitofp.f32.i64(i64, metadata, metadata)
declare float @llvm.experimental.constrained.uitofp.f32.i64(i64, metadata, metadata)

define <5 x i32> @constrained_directed_integer_to_float(i64 %bits) strictfp {
  %signed_down = call float @llvm.experimental.constrained.sitofp.f32.i64(i64 %bits,
      metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %signed_up = call float @llvm.experimental.constrained.sitofp.f32.i64(i64 %bits,
      metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %unsigned_zero = call float @llvm.experimental.constrained.uitofp.f32.i64(i64 %bits,
      metadata !"round.towardzero", metadata !"fpexcept.ignore") strictfp
  %unsigned_even = call float @llvm.experimental.constrained.uitofp.f32.i64(i64 %bits,
      metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %unsigned_away = call float @llvm.experimental.constrained.uitofp.f32.i64(i64 %bits,
      metadata !"round.tonearestaway", metadata !"fpexcept.ignore") strictfp
  %signed_down_bits = bitcast float %signed_down to i32
  %signed_up_bits = bitcast float %signed_up to i32
  %unsigned_zero_bits = bitcast float %unsigned_zero to i32
  %unsigned_even_bits = bitcast float %unsigned_even to i32
  %unsigned_away_bits = bitcast float %unsigned_away to i32
  %r0 = insertelement <5 x i32> poison, i32 %signed_down_bits, i32 0
  %r1 = insertelement <5 x i32> %r0, i32 %signed_up_bits, i32 1
  %r2 = insertelement <5 x i32> %r1, i32 %unsigned_zero_bits, i32 2
  %r3 = insertelement <5 x i32> %r2, i32 %unsigned_even_bits, i32 3
  %r4 = insertelement <5 x i32> %r3, i32 %unsigned_away_bits, i32 4
  ret <5 x i32> %r4
}
