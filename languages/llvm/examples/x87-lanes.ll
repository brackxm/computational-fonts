; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

target datalayout = "e-p:64:64-f80:128-v160:128"

declare <2 x x86_fp80> @llvm.vector.reverse.v2f80(<2 x x86_fp80>)
declare <4 x x86_fp80> @llvm.vector.interleave2.v4f80(<2 x x86_fp80>, <2 x x86_fp80>)
declare <2 x x86_fp80> @llvm.experimental.vector.compress.v2f80(
    <2 x x86_fp80>, <2 x i1>, <2 x x86_fp80>)
declare x86_fp80 @llvm.experimental.vector.extract.last.active.v2f80(
    <2 x x86_fp80>, <2 x i1>, x86_fp80)

declare void @llvm.masked.store.v2f80.p0(<2 x x86_fp80>, ptr, <2 x i1>)
declare <2 x x86_fp80> @llvm.masked.load.v2f80.p0(ptr, <2 x i1>, <2 x x86_fp80>)

define i80 @wire(<2 x i80> %raw, i2 %index) {
  %values = bitcast <2 x i80> %raw to <2 x x86_fp80>
  %reverse = call <2 x x86_fp80> @llvm.vector.reverse.v2f80(<2 x x86_fp80> %values)
  %interleaved = call <4 x x86_fp80> @llvm.vector.interleave2.v4f80(
      <2 x x86_fp80> %values, <2 x x86_fp80> %reverse)
  %lane = extractelement <4 x x86_fp80> %interleaved, i2 %index
  %bits = bitcast x86_fp80 %lane to i80
  ret i80 %bits
}

define { <2 x i80>, i80 } @select_lanes(<2 x i80> %raw, <2 x i1> %mask) {
  %values = bitcast <2 x i80> %raw to <2 x x86_fp80>
  %compact = call <2 x x86_fp80> @llvm.experimental.vector.compress.v2f80(
      <2 x x86_fp80> %values, <2 x i1> %mask, <2 x x86_fp80> splat (x86_fp80 -0.0))
  %last = call x86_fp80 @llvm.experimental.vector.extract.last.active.v2f80(
      <2 x x86_fp80> %values, <2 x i1> %mask, x86_fp80 -0.0)
  %front = bitcast <2 x x86_fp80> %compact to <2 x i80>
  %tail = bitcast x86_fp80 %last to i80
  %first = insertvalue { <2 x i80>, i80 } poison, <2 x i80> %front, 0
  %result = insertvalue { <2 x i80>, i80 } %first, i80 %tail, 1
  ret { <2 x i80>, i80 } %result
}

define { <2 x i80>, <2 x i80>, i8 } @masked(<2 x i80> %raw, <2 x i1> %mask) {
  %values = bitcast <2 x i80> %raw to <2 x x86_fp80>
  %memory = alloca [24 x i8], align 8
  store <2 x i80> zeroinitializer, ptr %memory, align 8
  %after = getelementptr i8, ptr %memory, i32 20
  store i8 91, ptr %after, align 1
  call void @llvm.masked.store.v2f80.p0(<2 x x86_fp80> %values, ptr align 8 %memory, <2 x i1> %mask)
  %physical = load <2 x i80>, ptr %memory, align 8
  %restored = call <2 x x86_fp80> @llvm.masked.load.v2f80.p0(
      ptr align 8 %memory, <2 x i1> %mask, <2 x x86_fp80> splat (x86_fp80 -0.0))
  %logical = bitcast <2 x x86_fp80> %restored to <2 x i80>
  %marker = load i8, ptr %after, align 1
  %a = insertvalue { <2 x i80>, <2 x i80>, i8 } poison, <2 x i80> %physical, 0
  %b = insertvalue { <2 x i80>, <2 x i80>, i8 } %a, <2 x i80> %logical, 1
  %result = insertvalue { <2 x i80>, <2 x i80>, i8 } %b, i8 %marker, 2
  ret { <2 x i80>, <2 x i80>, i8 } %result
}
