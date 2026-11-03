; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Lane registers, a wire shuffle and runtime element selection.
define <4 x i8> @vector_shuffle(<4 x i8> %input) {
  %reverse = shufflevector <4 x i8> %input, <4 x i8> poison, <4 x i32> <i32 3, i32 2, i32 1, i32 0>
  %result = add <4 x i8> %reverse, <i8 1, i8 2, i8 3, i8 4>
  ret <4 x i8> %result
}

define i8 @vector_lane(<4 x i8> %input, i8 %index) {
  %result = extractelement <4 x i8> %input, i8 %index
  ret i8 %result
}
