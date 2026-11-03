; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Runtime indexed memory and pointer selection, never input/output enumeration.
@callbacks = constant [4 x ptr] [ptr @add3, ptr @mul5, ptr @xor7, ptr @sub2]
define internal i32 @add3(i32 %v) { %r = add i32 %v, 3
  ret i32 %r }
define internal i32 @mul5(i32 %v) { %r = mul i32 %v, 5
  ret i32 %r }
define internal i32 @xor7(i32 %v) { %r = xor i32 %v, 7
  ret i32 %r }
define internal i32 @sub2(i32 %v) { %r = sub i32 %v, 2
  ret i32 %r }
declare <4 x ptr> @llvm.masked.gather.v4p0.v4p0(<4 x ptr>, i32, <4 x i1>, <4 x ptr>)
declare <4 x ptr> @llvm.experimental.vector.compress.v4p0(<4 x ptr>, <4 x i1>, <4 x ptr>)
declare <4 x i32> @llvm.masked.gather.v4i32.v4p0(<4 x ptr>, i32, <4 x i1>, <4 x i32>)
declare void @llvm.masked.scatter.v4i32.v4p0(<4 x i32>, <4 x ptr>, i32, <4 x i1>)

define i32 @gathered_call(i32 %value, i32 %indices, i32 %mask, i32 %slot) {
  %bytes = bitcast i32 %indices to <4 x i8>
  %limited = and <4 x i8> %bytes, <i8 3, i8 3, i8 3, i8 3>
  %p = getelementptr ptr, ptr @callbacks, <4 x i8> %limited
  %low = trunc i32 %mask to i4
  %enabled = bitcast i4 %low to <4 x i1>
  %selected = call <4 x ptr> @llvm.masked.gather.v4p0.v4p0(<4 x ptr> %p, i32 8, <4 x i1> %enabled, <4 x ptr> zeroinitializer)
  %buffer = alloca <4 x ptr>, align 8
  store <4 x ptr> %selected, ptr %buffer, align 8
  %roundtrip = load <4 x ptr>, ptr %buffer, align 8
  %index = and i32 %slot, 3
  %callback = extractelement <4 x ptr> %roundtrip, i32 %index
  %valid = icmp ne ptr %callback, null
  br i1 %valid, label %invoke, label %empty
invoke:
  %r = call i32 %callback(i32 %value)
  ret i32 %r
empty:
  ret i32 0
}

define i32 @compressed_call(i32 %value, i32 %mask, i32 %slot) {
  %low = trunc i32 %mask to i4
  %enabled = bitcast i4 %low to <4 x i1>
  %selected = call <4 x ptr> @llvm.experimental.vector.compress.v4p0(<4 x ptr> <ptr @add3, ptr @mul5, ptr @xor7, ptr @sub2>, <4 x i1> %enabled, <4 x ptr> zeroinitializer)
  %index = and i32 %slot, 3
  %callback = extractelement <4 x ptr> %selected, i32 %index
  %valid = icmp ne ptr %callback, null
  br i1 %valid, label %invoke, label %empty
invoke:
  %r = call i32 %callback(i32 %value)
  ret i32 %r
empty:
  ret i32 0
}

; Bytes in indices are unsigned array indices; disabled indices can be invalid.
define <4 x i32> @gather_values(<4 x i32> %data, i32 %indices, i32 %mask) {
  %buffer = alloca <4 x i32>, align 4
  store <4 x i32> %data, ptr %buffer, align 4
  %bytes = bitcast i32 %indices to <4 x i8>
  %wide = zext <4 x i8> %bytes to <4 x i32>
  %p = getelementptr i32, ptr %buffer, <4 x i32> %wide
  %low = trunc i32 %mask to i4
  %enabled = bitcast i4 %low to <4 x i1>
  %r = call <4 x i32> @llvm.masked.gather.v4i32.v4p0(<4 x ptr> %p, i32 4, <4 x i1> %enabled, <4 x i32> zeroinitializer)
  ret <4 x i32> %r
}

; Overlapping destinations are written in lane order; the last enabled one wins.
define <4 x i32> @scatter_values(<4 x i32> %data, i32 %indices, i32 %mask) {
  %buffer = alloca <4 x i32>, align 4
  store <4 x i32> zeroinitializer, ptr %buffer, align 4
  %bytes = bitcast i32 %indices to <4 x i8>
  %wide = zext <4 x i8> %bytes to <4 x i32>
  %p = getelementptr i32, ptr %buffer, <4 x i32> %wide
  %low = trunc i32 %mask to i4
  %enabled = bitcast i4 %low to <4 x i1>
  call void @llvm.masked.scatter.v4i32.v4p0(<4 x i32> %data, <4 x ptr> %p, i32 4, <4 x i1> %enabled)
  %r = load <4 x i32>, ptr %buffer, align 4
  ret <4 x i32> %r
}
