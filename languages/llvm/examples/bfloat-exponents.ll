; LLVM bfloat exponent decomposition, scaling and directed underflow.
source_filename = "bfloat-exponents.ll"

declare {bfloat, i16} @llvm.frexp.bf16.i16(bfloat)
declare <2 x bfloat> @llvm.ldexp.v2bf16.v2i16(<2 x bfloat>, <2 x i16>)
declare bfloat @llvm.experimental.constrained.ldexp.bf16.i32(bfloat, i32, metadata, metadata)

define {i16, i16} @decompose(i16 %input) {
  %value = bitcast i16 %input to bfloat
  %parts = call {bfloat, i16} @llvm.frexp.bf16.i16(bfloat %value)
  %fraction = extractvalue {bfloat, i16} %parts, 0
  %exponent = extractvalue {bfloat, i16} %parts, 1
  %bits = bitcast bfloat %fraction to i16
  %first = insertvalue {i16, i16} poison, i16 %bits, 0
  %result = insertvalue {i16, i16} %first, i16 %exponent, 1
  ret {i16, i16} %result
}

define <2 x i16> @rescale(<2 x i16> %inputs, <2 x i16> %powers) {
  %values = bitcast <2 x i16> %inputs to <2 x bfloat>
  %scaled = call <2 x bfloat> @llvm.ldexp.v2bf16.v2i16(<2 x bfloat> %values, <2 x i16> %powers)
  %bits = bitcast <2 x bfloat> %scaled to <2 x i16>
  ret <2 x i16> %bits
}

define i16 @rescale_down(i16 %input, i32 %power) strictfp {
  %value = bitcast i16 %input to bfloat
  %scaled = call bfloat @llvm.experimental.constrained.ldexp.bf16.i32(
      bfloat %value, i32 %power, metadata !"round.downward", metadata !"fpexcept.ignore") strictfp
  %bits = bitcast bfloat %scaled to i16
  ret i16 %bits
}
