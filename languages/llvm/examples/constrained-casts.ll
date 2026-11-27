; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare float @llvm.experimental.constrained.fptrunc.f32.f64(double, metadata, metadata)
declare i32 @llvm.experimental.constrained.fptosi.i32.f32(float, metadata)
declare i32 @llvm.experimental.constrained.fptoui.i32.f32(float, metadata)
declare float @llvm.experimental.constrained.sitofp.f32.i32(i32, metadata, metadata)
declare float @llvm.experimental.constrained.uitofp.f32.i32(i32, metadata, metadata)

define <5 x i32> @constrained_casts(i64 %source, i32 %integer) strictfp {
  %wide = bitcast i64 %source to double
  %narrow = call float @llvm.experimental.constrained.fptrunc.f32.f64(double %wide,
                                                                    metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %signed = call i32 @llvm.experimental.constrained.fptosi.i32.f32(float %narrow, metadata !"fpexcept.ignore") strictfp
  %unsigned = call i32 @llvm.experimental.constrained.fptoui.i32.f32(float %narrow, metadata !"fpexcept.ignore") strictfp
  %from_signed = call float @llvm.experimental.constrained.sitofp.f32.i32(i32 %integer,
                                                                        metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %from_unsigned = call float @llvm.experimental.constrained.uitofp.f32.i32(i32 %integer,
                                                                          metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %narrow_bits = bitcast float %narrow to i32
  %signed_bits = bitcast float %from_signed to i32
  %unsigned_bits = bitcast float %from_unsigned to i32
  %r0 = insertelement <5 x i32> poison, i32 %narrow_bits, i32 0
  %r1 = insertelement <5 x i32> %r0, i32 %signed, i32 1
  %r2 = insertelement <5 x i32> %r1, i32 %unsigned, i32 2
  %r3 = insertelement <5 x i32> %r2, i32 %signed_bits, i32 3
  %r4 = insertelement <5 x i32> %r3, i32 %unsigned_bits, i32 4
  ret <5 x i32> %r4
}
