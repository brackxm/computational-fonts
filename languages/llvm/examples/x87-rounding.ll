; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare x86_fp80 @llvm.roundeven.f80(x86_fp80)
declare x86_fp80 @llvm.round.f80(x86_fp80)
declare i64 @llvm.lrint.i64.f80(x86_fp80)
declare i64 @llvm.llround.i64.f80(x86_fp80)

define { i80, i80 } @round_integrals(i80 %raw) {
  %value = bitcast i80 %raw to x86_fp80
  %even = call x86_fp80 @llvm.roundeven.f80(x86_fp80 %value)
  %away = call x86_fp80 @llvm.round.f80(x86_fp80 %value)
  %even_bits = bitcast x86_fp80 %even to i80
  %away_bits = bitcast x86_fp80 %away to i80
  %first = insertvalue { i80, i80 } poison, i80 %even_bits, 0
  %result = insertvalue { i80, i80 } %first, i80 %away_bits, 1
  ret { i80, i80 } %result
}

define { i64, i64 } @round_integers(i80 %raw) {
  %value = bitcast i80 %raw to x86_fp80
  %even = call i64 @llvm.lrint.i64.f80(x86_fp80 %value)
  %away = call i64 @llvm.llround.i64.f80(x86_fp80 %value)
  %first = insertvalue { i64, i64 } poison, i64 %even, 0
  %result = insertvalue { i64, i64 } %first, i64 %away, 1
  ret { i64, i64 } %result
}
