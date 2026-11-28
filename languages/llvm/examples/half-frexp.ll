; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare { half, i32 } @llvm.frexp.f16.i32(half)

define { half, i32 } @half_frexp(half %value) {
  %parts = call { half, i32 } @llvm.frexp.f16.i32(half %value)
  ret { half, i32 } %parts
}
