; NaN handling and ordered or predicated reductions in LLVM bfloat.
source_filename = "bfloat-extrema.ll"

declare bfloat @llvm.minimum.bf16(bfloat, bfloat)
declare bfloat @llvm.maximumnum.bf16(bfloat, bfloat)
declare bfloat @llvm.canonicalize.bf16(bfloat)
declare bfloat @llvm.vector.reduce.fadd.v2bf16(bfloat, <2 x bfloat>)
declare bfloat @llvm.vector.reduce.fmaximum.v2bf16(<2 x bfloat>)
declare bfloat @llvm.vp.reduce.fmax.v2bf16(bfloat, <2 x bfloat>, <2 x i1>, i32)

define {i16, i16, i16} @compute(i16 %x, i16 %y) {
  %a = bitcast i16 %x to bfloat
  %b = bitcast i16 %y to bfloat
  %min = call bfloat @llvm.minimum.bf16(bfloat %a, bfloat %b)
  %max = call bfloat @llvm.maximumnum.bf16(bfloat %a, bfloat %b)
  %canonical = call bfloat @llvm.canonicalize.bf16(bfloat %a)
  %min_bits = bitcast bfloat %min to i16
  %max_bits = bitcast bfloat %max to i16
  %canonical_bits = bitcast bfloat %canonical to i16
  %r0 = insertvalue {i16, i16, i16} poison, i16 %min_bits, 0
  %r1 = insertvalue {i16, i16, i16} %r0, i16 %max_bits, 1
  %out = insertvalue {i16, i16, i16} %r1, i16 %canonical_bits, 2
  ret {i16, i16, i16} %out
}

define {i16, i16, i16} @reductions(<2 x i16> %bits, <2 x i1> %mask, i32 %evl) {
  %value = bitcast <2 x i16> %bits to <2 x bfloat>
  %sum = call bfloat @llvm.vector.reduce.fadd.v2bf16(bfloat 1.0, <2 x bfloat> %value)
  %maximum = call bfloat @llvm.vector.reduce.fmaximum.v2bf16(<2 x bfloat> %value)
  %active_max = call bfloat @llvm.vp.reduce.fmax.v2bf16(bfloat -0.0, <2 x bfloat> %value, <2 x i1> %mask, i32 %evl)
  %sum_bits = bitcast bfloat %sum to i16
  %max_bits = bitcast bfloat %maximum to i16
  %active_bits = bitcast bfloat %active_max to i16
  %r0 = insertvalue {i16, i16, i16} poison, i16 %sum_bits, 0
  %r1 = insertvalue {i16, i16, i16} %r0, i16 %max_bits, 1
  %out = insertvalue {i16, i16, i16} %r1, i16 %active_bits, 2
  ret {i16, i16, i16} %out
}

define {i16, i16} @atomic_minimum(i16 %initial, i16 %operand) {
  %slot = alloca bfloat, align 2
  %a = bitcast i16 %initial to bfloat
  %b = bitcast i16 %operand to bfloat
  store bfloat %a, ptr %slot, align 2
  %old = atomicrmw fminimumnum ptr %slot, bfloat %b monotonic, align 2
  %new = load atomic bfloat, ptr %slot monotonic, align 2
  %old_bits = bitcast bfloat %old to i16
  %new_bits = bitcast bfloat %new to i16
  %r0 = insertvalue {i16, i16} poison, i16 %old_bits, 0
  %out = insertvalue {i16, i16} %r0, i16 %new_bits, 1
  ret {i16, i16} %out
}
