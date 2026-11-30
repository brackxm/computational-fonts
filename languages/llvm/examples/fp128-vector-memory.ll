; Bit-preserving binary128 matrix memory, fault-only-first loads, and exchange.
source_filename = "fp128-vector-memory.ll"

@payload = constant [2 x fp128] [fp128 -0.0, fp128 f0x7FFF0000000000000000000000000001], align 16

declare <4 x fp128> @llvm.matrix.column.major.load.v4f128.i32(ptr, i32, i1, i32, i32)
declare void @llvm.matrix.column.major.store.v4f128.i32(<4 x fp128>, ptr, i32, i1, i32, i32)
declare <4 x fp128> @llvm.matrix.transpose.v4f128(<4 x fp128>, i32, i32)
declare {<vscale x 2 x fp128>, i32} @llvm.vp.load.ff.nxv2f128.p0(ptr, <vscale x 2 x i1>, i32)

define {<4 x i128>, i8} @transpose(<4 x i128> %input, i32 %stride) {
  %bank = alloca [6 x fp128], align 16
  %gap = getelementptr fp128, ptr %bank, i64 2
  store i8 51, ptr %gap, align 1
  %v = bitcast <4 x i128> %input to <4 x fp128>
  call void @llvm.matrix.column.major.store.v4f128.i32(
      <4 x fp128> %v, ptr align 16 %bank, i32 %stride, i1 true, i32 2, i32 2)
  %read = call <4 x fp128> @llvm.matrix.column.major.load.v4f128.i32(
      ptr align 16 %bank, i32 %stride, i1 true, i32 2, i32 2)
  %t = call <4 x fp128> @llvm.matrix.transpose.v4f128(<4 x fp128> %read, i32 2, i32 2)
  %bits = bitcast <4 x fp128> %t to <4 x i128>
  %kept = load i8, ptr %gap, align 1
  %first = insertvalue {<4 x i128>, i8} poison, <4 x i128> %bits, 0
  %result = insertvalue {<4 x i128>, i8} %first, i8 %kept, 1
  ret {<4 x i128>, i8} %result
}

define {<vscale x 2 x i128>, i32} @fault_first(i1 %skip) vscale_range(2,2) {
  %offset = zext i1 %skip to i64
  %p = getelementptr fp128, ptr @payload, i64 %offset
  %read = call {<vscale x 2 x fp128>, i32} @llvm.vp.load.ff.nxv2f128.p0(
      ptr align 16 %p, <vscale x 2 x i1> splat (i1 true), i32 4)
  %v = extractvalue {<vscale x 2 x fp128>, i32} %read, 0
  %len = extractvalue {<vscale x 2 x fp128>, i32} %read, 1
  %bits = bitcast <vscale x 2 x fp128> %v to <vscale x 2 x i128>
  %defined = freeze <vscale x 2 x i128> %bits
  %first = insertvalue {<vscale x 2 x i128>, i32} poison, <vscale x 2 x i128> %defined, 0
  %result = insertvalue {<vscale x 2 x i128>, i32} %first, i32 %len, 1
  ret {<vscale x 2 x i128>, i32} %result
}

define {<2 x i128>, <2 x i128>} @exchange(<2 x i128> %input) strictfp {
  %slots = alloca [3 x fp128], align 32
  %p = getelementptr fp128, ptr %slots, i64 1
  store <2 x fp128> <fp128 -0.0, fp128 f0xFFFF0000000000000000000000000042>, ptr %p, align 16
  %replacement = bitcast <2 x i128> %input to <2 x fp128>
  %old = atomicrmw elementwise xchg ptr %p, <2 x fp128> %replacement acq_rel, align 16
  %new = load <2 x fp128>, ptr %p, align 16
  %old_bits = bitcast <2 x fp128> %old to <2 x i128>
  %new_bits = bitcast <2 x fp128> %new to <2 x i128>
  %first = insertvalue {<2 x i128>, <2 x i128>} poison, <2 x i128> %old_bits, 0
  %result = insertvalue {<2 x i128>, <2 x i128>} %first, <2 x i128> %new_bits, 1
  ret {<2 x i128>, <2 x i128>} %result
}
