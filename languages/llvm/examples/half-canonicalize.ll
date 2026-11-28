; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare half @llvm.canonicalize.f16(half)

define internal half @canonicalize_flush_input(half %value) "denormal-fp-math"="ieee,preserve-sign" {
  %result = call half @llvm.canonicalize.f16(half %value)
  ret half %result
}

define internal half @canonicalize_flush_output(half %value) "denormal-fp-math"="positive-zero,ieee" {
  %result = call half @llvm.canonicalize.f16(half %value)
  ret half %result
}

define { half, half, half } @half_canonicalize(half %value) {
  %ieee = call half @llvm.canonicalize.f16(half %value)
  %flushed_input = call half @canonicalize_flush_input(half %value)
  %flushed_output = call half @canonicalize_flush_output(half %value)
  %r0 = insertvalue { half, half, half } poison, half %ieee, 0
  %r1 = insertvalue { half, half, half } %r0, half %flushed_input, 1
  %r2 = insertvalue { half, half, half } %r1, half %flushed_output, 2
  ret { half, half, half } %r2
}
