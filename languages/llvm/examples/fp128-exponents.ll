; Binary128 decomposition and reconstruction across the exponent range.
source_filename = "fp128-exponents.ll"

declare {<2 x fp128>, <2 x i16>} @llvm.frexp.v2f128.v2i16(<2 x fp128>)
declare <2 x fp128> @llvm.ldexp.v2f128.v2i16(<2 x fp128>, <2 x i16>)

define {<2 x i128>, <2 x i16>, <2 x i128>} @compute(<2 x i128> %input) {
  %x = bitcast <2 x i128> %input to <2 x fp128>
  %parts = call {<2 x fp128>, <2 x i16>} @llvm.frexp.v2f128.v2i16(<2 x fp128> %x)
  %fraction = extractvalue {<2 x fp128>, <2 x i16>} %parts, 0
  %exponent = extractvalue {<2 x fp128>, <2 x i16>} %parts, 1
  %restored = call <2 x fp128> @llvm.ldexp.v2f128.v2i16(<2 x fp128> %fraction, <2 x i16> %exponent)
  %fraction_bits = bitcast <2 x fp128> %fraction to <2 x i128>
  %restored_bits = bitcast <2 x fp128> %restored to <2 x i128>
  %first = insertvalue {<2 x i128>, <2 x i16>, <2 x i128>} poison, <2 x i128> %fraction_bits, 0
  %second = insertvalue {<2 x i128>, <2 x i16>, <2 x i128>} %first, <2 x i16> %exponent, 1
  %result = insertvalue {<2 x i128>, <2 x i16>, <2 x i128>} %second, <2 x i128> %restored_bits, 2
  ret {<2 x i128>, <2 x i16>, <2 x i128>} %result
}
