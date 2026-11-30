; LLVM bfloat matrix multiplication, padded column storage, and partial sums.
source_filename = "bfloat-matrices.ll"

declare <4 x bfloat> @llvm.matrix.multiply.v4bf16.v4bf16.v4bf16(<4 x bfloat>, <4 x bfloat>, i32, i32, i32)
declare <4 x bfloat> @llvm.matrix.transpose.v4bf16(<4 x bfloat>, i32, i32)
declare void @llvm.matrix.column.major.store.v4bf16.i16(<4 x bfloat>, ptr, i16, i1, i32, i32)
declare <4 x bfloat> @llvm.matrix.column.major.load.v4bf16.i16(ptr, i16, i1, i32, i32)
declare <2 x bfloat> @llvm.vector.partial.reduce.fadd.v2bf16.v4bf16(<2 x bfloat>, <4 x bfloat>)

define <4 x i16> @multiply(<4 x i16> %left, <4 x i16> %right) {
  %a = bitcast <4 x i16> %left to <4 x bfloat>
  %b = bitcast <4 x i16> %right to <4 x bfloat>
  %product = call <4 x bfloat> @llvm.matrix.multiply.v4bf16.v4bf16.v4bf16(
      <4 x bfloat> %a, <4 x bfloat> %b, i32 2, i32 2, i32 2)
  %bits = bitcast <4 x bfloat> %product to <4 x i16>
  ret <4 x i16> %bits
}

define {<4 x i16>, i16} @store_and_transpose(<4 x i16> %input, i16 %stride) {
  %matrix = bitcast <4 x i16> %input to <4 x bfloat>
  %storage = alloca [6 x i16], align 4
  %gap = getelementptr i16, ptr %storage, i64 2
  store i16 12345, ptr %gap, align 2
  call void @llvm.matrix.column.major.store.v4bf16.i16(
      <4 x bfloat> %matrix, ptr align 4 %storage, i16 %stride, i1 true, i32 2, i32 2)
  %loaded = call <4 x bfloat> @llvm.matrix.column.major.load.v4bf16.i16(
      ptr align 4 %storage, i16 %stride, i1 true, i32 2, i32 2)
  %transposed = call <4 x bfloat> @llvm.matrix.transpose.v4bf16(<4 x bfloat> %loaded, i32 2, i32 2)
  %bits = bitcast <4 x bfloat> %transposed to <4 x i16>
  %sentinel = load i16, ptr %gap, align 2
  %first = insertvalue {<4 x i16>, i16} poison, <4 x i16> %bits, 0
  %result = insertvalue {<4 x i16>, i16} %first, i16 %sentinel, 1
  ret {<4 x i16>, i16} %result
}

define <2 x i16> @sum_groups(<2 x i16> %start, <4 x i16> %values) {
  %seed = bitcast <2 x i16> %start to <2 x bfloat>
  %inputs = bitcast <4 x i16> %values to <4 x bfloat>
  %sum = call <2 x bfloat> @llvm.vector.partial.reduce.fadd.v2bf16.v4bf16(
      <2 x bfloat> %seed, <4 x bfloat> %inputs)
  %bits = bitcast <2 x bfloat> %sum to <2 x i16>
  ret <2 x i16> %bits
}
