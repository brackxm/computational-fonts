; LLVM 23 bfloat arithmetic with a single rounding step at bfloat precision.
source_filename = "bfloat-arithmetic.ll"

declare bfloat @llvm.sqrt.bf16(bfloat)
declare bfloat @llvm.fma.bf16(bfloat, bfloat, bfloat)
declare bfloat @llvm.experimental.constrained.fdiv.bf16(bfloat, bfloat, metadata, metadata)
declare <2 x bfloat> @llvm.vp.fmul.v2bf16(<2 x bfloat>, <2 x bfloat>, <2 x i1>, i32)
declare <2 x bfloat> @llvm.vp.sqrt.v2bf16(<2 x bfloat>, <2 x i1>, i32)

define {i16, i16, i16} @compute(i16 %a_bits, i16 %b_bits, i16 %c_bits) {
  %a = bitcast i16 %a_bits to bfloat
  %b = bitcast i16 %b_bits to bfloat
  %c = bitcast i16 %c_bits to bfloat
  %sum = fadd bfloat %a, %b
  %root = call bfloat @llvm.sqrt.bf16(bfloat %a)
  %fused = call bfloat @llvm.fma.bf16(bfloat %a, bfloat %b, bfloat %c)
  %x = bitcast bfloat %sum to i16
  %y = bitcast bfloat %root to i16
  %z = bitcast bfloat %fused to i16
  %p = insertvalue {i16, i16, i16} poison, i16 %x, 0
  %q = insertvalue {i16, i16, i16} %p, i16 %y, 1
  %out = insertvalue {i16, i16, i16} %q, i16 %z, 2
  ret {i16, i16, i16} %out
}

define i16 @divide_down(i16 %a_bits, i16 %b_bits) strictfp {
  %a = bitcast i16 %a_bits to bfloat
  %b = bitcast i16 %b_bits to bfloat
  %quotient = call bfloat @llvm.experimental.constrained.fdiv.bf16(bfloat %a, bfloat %b, metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %raw = bitcast bfloat %quotient to i16
  ret i16 %raw
}

define i16 @predicated(<2 x i16> %a_bits, <2 x i16> %b_bits, <2 x i1> %mask, i32 %evl, i1 %lane) {
  %a = bitcast <2 x i16> %a_bits to <2 x bfloat>
  %b = bitcast <2 x i16> %b_bits to <2 x bfloat>
  %product = call <2 x bfloat> @llvm.vp.fmul.v2bf16(<2 x bfloat> %a, <2 x bfloat> %b, <2 x i1> %mask, i32 %evl)
  %root = call <2 x bfloat> @llvm.vp.sqrt.v2bf16(<2 x bfloat> %product, <2 x i1> %mask, i32 %evl)
  %raw = bitcast <2 x bfloat> %root to <2 x i16>
  %out = extractelement <2 x i16> %raw, i1 %lane
  ret i16 %out
}

define {i16, i16, i16} @atomic_update(i16 %a_bits, i16 %b_bits) {
  %slot = alloca bfloat, align 2
  store bfloat 1.0, ptr %slot, align 2
  %a = bitcast i16 %a_bits to bfloat
  %b = bitcast i16 %b_bits to bfloat
  %before_add = atomicrmw fadd ptr %slot, bfloat %a monotonic, align 2
  %before_sub = atomicrmw fsub ptr %slot, bfloat %b monotonic, align 2
  %last = load atomic bfloat, ptr %slot monotonic, align 2
  %x = bitcast bfloat %before_add to i16
  %y = bitcast bfloat %before_sub to i16
  %z = bitcast bfloat %last to i16
  %p = insertvalue {i16, i16, i16} poison, i16 %x, 0
  %q = insertvalue {i16, i16, i16} %p, i16 %y, 1
  %out = insertvalue {i16, i16, i16} %q, i16 %z, 2
  ret {i16, i16, i16} %out
}
