; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <2 x i1> @llvm.experimental.constrained.fcmp.v2f16(<2 x half>, <2 x half>, metadata, metadata)
declare <2 x i1> @llvm.experimental.constrained.fcmps.v2f16(<2 x half>, <2 x half>, metadata, metadata)

%result = type { <2 x i1>, <2 x i1>, <2 x i1> }

define %result @constrained_half_comparisons(<2 x half> %left, <2 x half> %right)
    strictfp "denormal-fp-math"="ieee,preserve-sign" "denormal-fp-math-f32"="dynamic" {
  %equal = call <2 x i1> @llvm.experimental.constrained.fcmp.v2f16(<2 x half> %left, <2 x half> %right,
      metadata !"oeq", metadata !"fpexcept.ignore") strictfp
  %unordered = call <2 x i1> @llvm.experimental.constrained.fcmps.v2f16(<2 x half> %left, <2 x half> %right,
      metadata !"uno", metadata !"fpexcept.ignore") strictfp
  %less = call <2 x i1> @llvm.experimental.constrained.fcmp.v2f16(<2 x half> %left, <2 x half> %right,
      metadata !"olt", metadata !"fpexcept.ignore") strictfp
  %r0 = insertvalue %result poison, <2 x i1> %equal, 0
  %r1 = insertvalue %result %r0, <2 x i1> %unordered, 1
  %r2 = insertvalue %result %r1, <2 x i1> %less, 2
  ret %result %r2
}
