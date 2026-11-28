; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare half @llvm.sqrt.f16(half)

define half @half_square_root(half %value) {
  %root = call half @llvm.sqrt.f16(half %value)
  ret half %root
}
