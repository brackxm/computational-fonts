; Binary128 addition, predicated subtraction, reductions, and atomic addition.
source_filename = "fp128-add-sub.ll"

declare <2 x fp128> @llvm.vp.fsub.v2f128(<2 x fp128>, <2 x fp128>, <2 x i1>, i32)
declare fp128 @llvm.vector.reduce.fadd.v2f128(fp128, <2 x fp128>)
declare fp128 @llvm.vp.reduce.fadd.v2f128(fp128, <2 x fp128>, <2 x i1>, i32)

define i128 @add(i128 %left, i128 %right) {
  %a = bitcast i128 %left to fp128
  %b = bitcast i128 %right to fp128
  %sum = fadd fp128 %a, %b
  %bits = bitcast fp128 %sum to i128
  ret i128 %bits
}

define i128 @subtract(<2 x i128> %left, <2 x i128> %right, <2 x i1> %mask, i32 %evl, i1 %lane) {
  %a = bitcast <2 x i128> %left to <2 x fp128>
  %b = bitcast <2 x i128> %right to <2 x fp128>
  %diff = call <2 x fp128> @llvm.vp.fsub.v2f128(<2 x fp128> %a, <2 x fp128> %b, <2 x i1> %mask, i32 %evl)
  %ints = bitcast <2 x fp128> %diff to <2 x i128>
  %bits = extractelement <2 x i128> %ints, i1 %lane
  ret i128 %bits
}

define i128 @ordered(i128 %seed, <2 x i128> %input) {
  %start = bitcast i128 %seed to fp128
  %v = bitcast <2 x i128> %input to <2 x fp128>
  %sum = call fp128 @llvm.vector.reduce.fadd.v2f128(fp128 %start, <2 x fp128> %v)
  %bits = bitcast fp128 %sum to i128
  ret i128 %bits
}

define i128 @masked_sum(i128 %seed, <2 x i128> %input, <2 x i1> %mask, i32 %evl) {
  %start = bitcast i128 %seed to fp128
  %v = bitcast <2 x i128> %input to <2 x fp128>
  %sum = call fp128 @llvm.vp.reduce.fadd.v2f128(fp128 %start, <2 x fp128> %v, <2 x i1> %mask, i32 %evl)
  %bits = bitcast fp128 %sum to i128
  ret i128 %bits
}

define {i128, i128} @atomic_add(i128 %initial, i128 %operand) {
  %cell = alloca fp128, align 16
  %a = bitcast i128 %initial to fp128
  %b = bitcast i128 %operand to fp128
  store fp128 %a, ptr %cell, align 16
  %old = atomicrmw fadd ptr %cell, fp128 %b monotonic, align 16
  %new = load atomic fp128, ptr %cell monotonic, align 16
  %old_bits = bitcast fp128 %old to i128
  %new_bits = bitcast fp128 %new to i128
  %first = insertvalue {i128, i128} poison, i128 %old_bits, 0
  %result = insertvalue {i128, i128} %first, i128 %new_bits, 1
  ret {i128, i128} %result
}
