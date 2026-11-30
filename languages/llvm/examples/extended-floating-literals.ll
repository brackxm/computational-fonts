; Exact LLVM 23 floating-point encodings through typed memory and SSA.
source_filename = "extended-floating-literals.ll"
target datalayout = "e-p:64:64-f80:128-f128:128"

@bf = constant <2 x bfloat> <bfloat -snan(0x15), bfloat -0.0>
@x87 = constant [2 x x86_fp80] [x86_fp80 0.0, x86_fp80 0x1.0000000000000006p0]
@quad = constant fp128 -snan(0x1234)
@dd = constant ppc_fp128 f0x3C900000000000003FF0000000000000
@dd_bits = constant i128 bitcast (ppc_fp128 f0x3C900000000000003FF0000000000000 to i128)

declare <2 x bfloat> @llvm.copysign.v2bf16(<2 x bfloat>, <2 x bfloat>)

define internal fp128 @transport(fp128 %value) nocreateundeforpoison {
  %slot = alloca fp128
  store fp128 %value, ptr %slot
  %result = load fp128, ptr %slot
  ret fp128 %result
}

define {<2 x i16>, i80, i128, i128, i128} @compute(i1 %keep, i128 %input) {
  %bfloat = load <2 x bfloat>, ptr @bf
  %x87_pointer = getelementptr [2 x x86_fp80], ptr @x87, i32 0, i32 1
  %extended = load x86_fp80, ptr %x87_pointer
  %literal = load fp128, ptr @quad
  %raw = bitcast i128 %input to fp128
  %chosen = select i1 %keep, fp128 %literal, fp128 %raw
  %quad = call fp128 @transport(fp128 %chosen)
  %doubles = load ppc_fp128, ptr @dd
  %constant_cast = load i128, ptr @dd_bits
  %bf_bits = bitcast <2 x bfloat> %bfloat to <2 x i16>
  %x_bits = bitcast x86_fp80 %extended to i80
  %q_bits = bitcast fp128 %quad to i128
  %dd_bits = bitcast ppc_fp128 %doubles to i128
  %a = insertvalue {<2 x i16>, i80, i128, i128, i128} poison, <2 x i16> %bf_bits, 0
  %b = insertvalue {<2 x i16>, i80, i128, i128, i128} %a, i80 %x_bits, 1
  %c = insertvalue {<2 x i16>, i80, i128, i128, i128} %b, i128 %q_bits, 2
  %d = insertvalue {<2 x i16>, i80, i128, i128, i128} %c, i128 %dd_bits, 3
  %result = insertvalue {<2 x i16>, i80, i128, i128, i128} %d, i128 %constant_cast, 4
  ret {<2 x i16>, i80, i128, i128, i128} %result
}

define <2 x i16> @vector_sign(<2 x i16> %donor) {
  %values = load <2 x bfloat>, ptr @bf
  %signs = bitcast <2 x i16> %donor to <2 x bfloat>
  %signed = call <2 x bfloat> @llvm.copysign.v2bf16(<2 x bfloat> %values, <2 x bfloat> %signs)
  %out = bitcast <2 x bfloat> %signed to <2 x i16>
  ret <2 x i16> %out
}
