; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare half @llvm.ldexp.f16.i32(half, i32)

define half @half_ldexp(half %value, i32 %scale) {
  %result = call half @llvm.ldexp.f16.i32(half %value, i32 %scale)
  ret half %result
}
