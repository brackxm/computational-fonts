; Binary128 rounding, canonicalization, extrema, and predicated operations.
source_filename = "fp128-round-extrema.ll"
target triple = "x86_64-unknown-linux-gnu"

declare fp128 @llvm.roundeven.f128(fp128)
declare fp128 @llvm.maximumnum.f128(fp128, fp128)
declare fp128 @llvm.canonicalize.f128(fp128)
declare fp128 @llvm.vector.reduce.fmaximum.v2f128(<2 x fp128>)
declare fp128 @llvm.vp.reduce.fmin.v2f128(fp128, <2 x fp128>, <2 x i1>, i32)
declare <2 x fp128> @llvm.vp.minimum.v2f128(<2 x fp128>, <2 x fp128>, <2 x i1>, i32)
declare <2 x i32> @llvm.vp.lrint.v2i32.v2f128(<2 x fp128>, <2 x i1>, i32)

define {i128, i128, i128} @round_and_select(i128 %first, i128 %second) {
  %x = bitcast i128 %first to fp128
  %y = bitcast i128 %second to fp128
  %rounded = call fp128 @llvm.roundeven.f128(fp128 %x)
  %max = call fp128 @llvm.maximumnum.f128(fp128 %x, fp128 %y)
  %canonical = call fp128 @llvm.canonicalize.f128(fp128 %x)
  %round_bits = bitcast fp128 %rounded to i128
  %max_bits = bitcast fp128 %max to i128
  %canonical_bits = bitcast fp128 %canonical to i128
  %a = insertvalue {i128, i128, i128} poison, i128 %round_bits, 0
  %b = insertvalue {i128, i128, i128} %a, i128 %max_bits, 1
  %result = insertvalue {i128, i128, i128} %b, i128 %canonical_bits, 2
  ret {i128, i128, i128} %result
}

define {i128, i128} @reduce(<2 x i128> %inputs, <2 x i1> %mask, i32 %evl) {
  %v = bitcast <2 x i128> %inputs to <2 x fp128>
  %high = call fp128 @llvm.vector.reduce.fmaximum.v2f128(<2 x fp128> %v)
  %low = call fp128 @llvm.vp.reduce.fmin.v2f128(fp128 +inf, <2 x fp128> %v, <2 x i1> %mask, i32 %evl)
  %high_bits = bitcast fp128 %high to i128
  %low_bits = bitcast fp128 %low to i128
  %a = insertvalue {i128, i128} poison, i128 %high_bits, 0
  %result = insertvalue {i128, i128} %a, i128 %low_bits, 1
  ret {i128, i128} %result
}

define i32 @predicated(<2 x i128> %raw, <2 x i1> %mask, i32 %evl, i1 %lane) {
  %v = bitcast <2 x i128> %raw to <2 x fp128>
  %selected = call <2 x fp128> @llvm.vp.minimum.v2f128(
      <2 x fp128> %v, <2 x fp128> splat (fp128 2.5), <2 x i1> %mask, i32 %evl)
  %r = call <2 x i32> @llvm.vp.lrint.v2i32.v2f128(<2 x fp128> %selected, <2 x i1> %mask, i32 %evl)
  %result = extractelement <2 x i32> %r, i1 %lane
  ret i32 %result
}

define {i128, i128} @atomic_max(i128 %initial, i128 %operand) {
  %cell = alloca fp128, align 16
  %a = bitcast i128 %initial to fp128
  %b = bitcast i128 %operand to fp128
  store fp128 %a, ptr %cell, align 16
  %old = atomicrmw fmaximumnum ptr %cell, fp128 %b monotonic, align 16
  %new = load atomic fp128, ptr %cell monotonic, align 16
  %old_bits = bitcast fp128 %old to i128
  %new_bits = bitcast fp128 %new to i128
  %first = insertvalue {i128, i128} poison, i128 %old_bits, 0
  %result = insertvalue {i128, i128} %first, i128 %new_bits, 1
  ret {i128, i128} %result
}
