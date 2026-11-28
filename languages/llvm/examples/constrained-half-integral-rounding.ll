; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare half @llvm.experimental.constrained.ceil.f16(half, metadata)
declare half @llvm.experimental.constrained.floor.f16(half, metadata)
declare half @llvm.experimental.constrained.trunc.f16(half, metadata)
declare half @llvm.experimental.constrained.round.f16(half, metadata)
declare half @llvm.experimental.constrained.roundeven.f16(half, metadata)
declare half @llvm.experimental.constrained.rint.f16(half, metadata, metadata)
declare half @llvm.experimental.constrained.nearbyint.f16(half, metadata, metadata)
declare i8 @llvm.experimental.constrained.lround.i8.f16(half, metadata)
declare i8 @llvm.experimental.constrained.llround.i8.f16(half, metadata)
declare i8 @llvm.experimental.constrained.lrint.i8.f16(half, metadata, metadata)
declare i8 @llvm.experimental.constrained.llrint.i8.f16(half, metadata, metadata)

%result = type { <7 x half>, <4 x i8> }

define %result @constrained_half_integral_rounding(half %value) strictfp {
  %ceil = call half @llvm.experimental.constrained.ceil.f16(half %value, metadata !"fpexcept.ignore") strictfp
  %floor = call half @llvm.experimental.constrained.floor.f16(half %value, metadata !"fpexcept.ignore") strictfp
  %trunc = call half @llvm.experimental.constrained.trunc.f16(half %value, metadata !"fpexcept.ignore") strictfp
  %round = call half @llvm.experimental.constrained.round.f16(half %value, metadata !"fpexcept.ignore") strictfp
  %roundeven = call half @llvm.experimental.constrained.roundeven.f16(half %value, metadata !"fpexcept.ignore") strictfp
  %rint = call half @llvm.experimental.constrained.rint.f16(half %value,
      metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %nearbyint = call half @llvm.experimental.constrained.nearbyint.f16(half %value,
      metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %lround = call i8 @llvm.experimental.constrained.lround.i8.f16(half %value, metadata !"fpexcept.ignore") strictfp
  %llround = call i8 @llvm.experimental.constrained.llround.i8.f16(half %value, metadata !"fpexcept.ignore") strictfp
  %lrint = call i8 @llvm.experimental.constrained.lrint.i8.f16(half %value,
      metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %llrint = call i8 @llvm.experimental.constrained.llrint.i8.f16(half %value,
      metadata !"round.upward", metadata !"fpexcept.ignore") strictfp

  %f0 = insertelement <7 x half> poison, half %ceil, i32 0
  %f1 = insertelement <7 x half> %f0, half %floor, i32 1
  %f2 = insertelement <7 x half> %f1, half %trunc, i32 2
  %f3 = insertelement <7 x half> %f2, half %round, i32 3
  %f4 = insertelement <7 x half> %f3, half %roundeven, i32 4
  %f5 = insertelement <7 x half> %f4, half %rint, i32 5
  %halves = insertelement <7 x half> %f5, half %nearbyint, i32 6
  %i0 = insertelement <4 x i8> poison, i8 %lround, i32 0
  %i1 = insertelement <4 x i8> %i0, i8 %llround, i32 1
  %i2 = insertelement <4 x i8> %i1, i8 %lrint, i32 2
  %integers = insertelement <4 x i8> %i2, i8 %llrint, i32 3
  %r0 = insertvalue %result poison, <7 x half> %halves, 0
  %r1 = insertvalue %result %r0, <4 x i8> %integers, 1
  ret %result %r1
}
