; LLVM 23 signed, unsigned, saturating and predicated bfloat conversions.
source_filename = "bfloat-integer.ll"

declare i8 @llvm.fptosi.sat.i8.bf16(bfloat)
declare i8 @llvm.fptoui.sat.i8.bf16(bfloat)
declare bfloat @llvm.experimental.constrained.sitofp.bf16.i32(i32, metadata, metadata)
declare i32 @llvm.experimental.constrained.fptosi.i32.bf16(bfloat, metadata)
declare <2 x bfloat> @llvm.vp.uitofp.v2bf16.v2i32(<2 x i32>, <2 x i1>, i32)
declare <2 x i32> @llvm.vp.fptoui.v2i32.v2bf16(<2 x bfloat>, <2 x i1>, i32)
declare bfloat @llvm.roundeven.bf16(bfloat)
declare i32 @llvm.experimental.constrained.lrint.i32.bf16(bfloat, metadata, metadata)
declare <2 x bfloat> @llvm.vp.floor.v2bf16(<2 x bfloat>, <2 x i1>, i32)

define {i8, i8, i16, i16} @compute(i16 %bits, i32 %integer) {
  %input = bitcast i16 %bits to bfloat
  %signed = call i8 @llvm.fptosi.sat.i8.bf16(bfloat %input)
  %unsigned = call i8 @llvm.fptoui.sat.i8.bf16(bfloat %input)
  %as_signed = sitofp i32 %integer to bfloat
  %as_unsigned = uitofp i32 %integer to bfloat
  %signed_bits = bitcast bfloat %as_signed to i16
  %unsigned_bits = bitcast bfloat %as_unsigned to i16
  %a = insertvalue {i8, i8, i16, i16} poison, i8 %signed, 0
  %b = insertvalue {i8, i8, i16, i16} %a, i8 %unsigned, 1
  %c = insertvalue {i8, i8, i16, i16} %b, i16 %signed_bits, 2
  %out = insertvalue {i8, i8, i16, i16} %c, i16 %unsigned_bits, 3
  ret {i8, i8, i16, i16} %out
}

define i32 @directed(i32 %integer) strictfp {
  %value = call bfloat @llvm.experimental.constrained.sitofp.bf16.i32(i32 %integer, metadata !"round.upward", metadata !"fpexcept.ignore") strictfp
  %int = call i32 @llvm.experimental.constrained.fptosi.i32.bf16(bfloat %value, metadata !"fpexcept.ignore") strictfp
  ret i32 %int
}

define i32 @predicated(<2 x i32> %input, <2 x i1> %mask, i32 %evl, i1 %lane) {
  %float = call <2 x bfloat> @llvm.vp.uitofp.v2bf16.v2i32(<2 x i32> %input, <2 x i1> %mask, i32 %evl)
  %integer = call <2 x i32> @llvm.vp.fptoui.v2i32.v2bf16(<2 x bfloat> %float, <2 x i1> %mask, i32 %evl)
  %selected = extractelement <2 x i32> %integer, i1 %lane
  ret i32 %selected
}

define {i16, i32} @rounding(i16 %bits) {
  %value = bitcast i16 %bits to bfloat
  %even = call bfloat @llvm.roundeven.bf16(bfloat %value)
  %upward = call i32 @llvm.experimental.constrained.lrint.i32.bf16(bfloat %value, metadata !"round.upward", metadata !"fpexcept.ignore")
  %rounded = bitcast bfloat %even to i16
  %a = insertvalue {i16, i32} poison, i16 %rounded, 0
  %out = insertvalue {i16, i32} %a, i32 %upward, 1
  ret {i16, i32} %out
}

define i16 @predicated_round(<2 x i16> %input, <2 x i1> %mask, i32 %evl, i1 %lane) {
  %value = bitcast <2 x i16> %input to <2 x bfloat>
  %rounded = call <2 x bfloat> @llvm.vp.floor.v2bf16(<2 x bfloat> %value, <2 x i1> %mask, i32 %evl)
  %integer = bitcast <2 x bfloat> %rounded to <2 x i16>
  %selected = extractelement <2 x i16> %integer, i1 %lane
  ret i16 %selected
}
