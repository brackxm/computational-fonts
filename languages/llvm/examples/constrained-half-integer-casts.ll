; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare half @llvm.experimental.constrained.sitofp.f16.i32(i32, metadata, metadata)
declare half @llvm.experimental.constrained.uitofp.f16.i32(i32, metadata, metadata)
declare i8 @llvm.experimental.constrained.fptosi.i8.f16(half, metadata)
declare i8 @llvm.experimental.constrained.fptoui.i8.f16(half, metadata)

%result = type { <5 x half>, <5 x half>, i8, i8 }

define %result @constrained_half_integer_casts(i32 %integer, half %signed_value, half %unsigned_value) strictfp {
  %sn = call half @llvm.experimental.constrained.sitofp.f16.i32(i32 %integer,
      metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %sa = call half @llvm.experimental.constrained.sitofp.f16.i32(i32 %integer,
      metadata !"round.tonearestaway", metadata !"fpexcept.ignore") strictfp
  %su = call half @llvm.experimental.constrained.sitofp.f16.i32(i32 %integer,
      metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %sd = call half @llvm.experimental.constrained.sitofp.f16.i32(i32 %integer,
      metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %sz = call half @llvm.experimental.constrained.sitofp.f16.i32(i32 %integer,
      metadata !"round.towardzero", metadata !"fpexcept.ignore") strictfp
  %un = call half @llvm.experimental.constrained.uitofp.f16.i32(i32 %integer,
      metadata !"round.tonearest", metadata !"fpexcept.ignore") strictfp
  %ua = call half @llvm.experimental.constrained.uitofp.f16.i32(i32 %integer,
      metadata !"round.tonearestaway", metadata !"fpexcept.ignore") strictfp
  %uu = call half @llvm.experimental.constrained.uitofp.f16.i32(i32 %integer,
      metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %ud = call half @llvm.experimental.constrained.uitofp.f16.i32(i32 %integer,
      metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %uz = call half @llvm.experimental.constrained.uitofp.f16.i32(i32 %integer,
      metadata !"round.towardzero", metadata !"fpexcept.ignore") strictfp
  %to_signed = call i8 @llvm.experimental.constrained.fptosi.i8.f16(half %signed_value, metadata !"fpexcept.ignore") strictfp
  %to_unsigned = call i8 @llvm.experimental.constrained.fptoui.i8.f16(half %unsigned_value, metadata !"fpexcept.ignore") strictfp

  %s0 = insertelement <5 x half> poison, half %sn, i32 0
  %s1 = insertelement <5 x half> %s0, half %sa, i32 1
  %s2 = insertelement <5 x half> %s1, half %su, i32 2
  %s3 = insertelement <5 x half> %s2, half %sd, i32 3
  %signed_halves = insertelement <5 x half> %s3, half %sz, i32 4
  %u0 = insertelement <5 x half> poison, half %un, i32 0
  %u1 = insertelement <5 x half> %u0, half %ua, i32 1
  %u2 = insertelement <5 x half> %u1, half %uu, i32 2
  %u3 = insertelement <5 x half> %u2, half %ud, i32 3
  %unsigned_halves = insertelement <5 x half> %u3, half %uz, i32 4
  %r0 = insertvalue %result poison, <5 x half> %signed_halves, 0
  %r1 = insertvalue %result %r0, <5 x half> %unsigned_halves, 1
  %r2 = insertvalue %result %r1, i8 %to_signed, 2
  %r3 = insertvalue %result %r2, i8 %to_unsigned, 3
  ret %result %r3
}
