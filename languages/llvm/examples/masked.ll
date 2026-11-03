; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Predicated byte memory and a runtime prefix counter, all evaluated by GSUB.
declare void @llvm.masked.compressstore.v4i8(<4 x i8>, ptr, <4 x i1>)
declare <4 x i8> @llvm.masked.expandload.v4i8(ptr, <4 x i1>, <4 x i8>)
declare void @llvm.masked.store.v4i8.p0(<4 x i8>, ptr, i32, <4 x i1>)
declare <4 x i8> @llvm.masked.load.v4i8.p0(ptr, i32, <4 x i1>, <4 x i8>)
declare <4 x i8> @llvm.experimental.vector.compress.v4i8(<4 x i8>, <4 x i1>, <4 x i8>)

define i32 @packed_word(i32 %word, i32 %mask) {
  %data = bitcast i32 %word to <4 x i8>
  %bits = trunc i32 %mask to i4
  %predicate = bitcast i4 %bits to <4 x i1>
  %out = alloca i32, align 1
  store i32 0, ptr %out, align 1
  call void @llvm.masked.compressstore.v4i8(<4 x i8> %data, ptr %out, <4 x i1> %predicate)
  %result = load i32, ptr %out, align 1
  ret i32 %result
}

define i32 @expanded_word(i32 %word, i32 %mask, i32 %fallback) {
  %in = alloca i32, align 1
  store i32 %word, ptr %in, align 1
  %bits = trunc i32 %mask to i4
  %predicate = bitcast i4 %bits to <4 x i1>
  %byte = trunc i32 %fallback to i8
  %first = insertelement <4 x i8> poison, i8 %byte, i32 0
  %pass = shufflevector <4 x i8> %first, <4 x i8> poison, <4 x i32> zeroinitializer
  %expanded = call <4 x i8> @llvm.masked.expandload.v4i8(ptr %in, <4 x i1> %predicate, <4 x i8> %pass)
  %result = bitcast <4 x i8> %expanded to i32
  ret i32 %result
}

define i32 @masked_tail(i16 %word, i8 %length) {
  %in = alloca i16, align 1
  store i16 %word, ptr %in, align 1
  %first = insertelement <4 x i8> poison, i8 %length, i32 0
  %count = shufflevector <4 x i8> %first, <4 x i8> poison, <4 x i32> zeroinitializer
  %mask = icmp ult <4 x i8> <i8 0, i8 1, i8 2, i8 3>, %count
  %read = call <4 x i8> @llvm.masked.load.v4i8.p0(ptr %in, i32 1, <4 x i1> %mask, <4 x i8> zeroinitializer)
  %result = bitcast <4 x i8> %read to i32
  ret i32 %result
}

define <4 x i8> @vector_compress(<4 x i8> %data, <4 x i1> %mask, <4 x i8> %pass) {
  %result = call <4 x i8> @llvm.experimental.vector.compress.v4i8(<4 x i8> %data, <4 x i1> %mask, <4 x i8> %pass)
  ret <4 x i8> %result
}
