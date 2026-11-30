; LLVM 23 bfloat precision casts, classification, and comparison.
source_filename = "bfloat-numeric.ll"

declare <2 x i1> @llvm.is.fpclass.v2bf16(<2 x bfloat>, i32 immarg)
declare i1 @llvm.experimental.constrained.fcmp.bf16(bfloat, bfloat, metadata, metadata)
declare bfloat @llvm.experimental.constrained.fptrunc.bf16.f32(float, metadata, metadata)
declare <2 x bfloat> @llvm.vp.fptrunc.v2bf16.v2f32(<2 x float>, <2 x i1>, i32)
declare <2 x float> @llvm.vp.fpext.v2f32.v2bf16(<2 x bfloat>, <2 x i1>, i32)
declare <2 x i1> @llvm.vp.fcmp.v2bf16(<2 x bfloat>, <2 x bfloat>, metadata, <2 x i1>, i32)
declare <2 x i1> @llvm.vp.is.fpclass.v2bf16(<2 x bfloat>, i32 immarg, <2 x i1>, i32)

define {i16, i32, <2 x i1>, i1} @compute(i16 %bits, i32 %single) {
  %raw = bitcast i16 %bits to bfloat
  %input = bitcast i32 %single to float
  %rounded = call bfloat @llvm.experimental.constrained.fptrunc.bf16.f32(float %input, metadata !"round.upward", metadata !"fpexcept.ignore")
  %exact = fpext bfloat %raw to float
  %pair0 = insertelement <2 x bfloat> poison, bfloat %raw, i32 0
  %pair = insertelement <2 x bfloat> %pair0, bfloat %rounded, i32 1
  %test = call <2 x i1> @llvm.is.fpclass.v2bf16(<2 x bfloat> %pair, i32 144)
  %less = call i1 @llvm.experimental.constrained.fcmp.bf16(bfloat %raw, bfloat %rounded, metadata !"olt", metadata !"fpexcept.ignore")
  %short = bitcast bfloat %rounded to i16
  %wide = bitcast float %exact to i32
  %a = insertvalue {i16, i32, <2 x i1>, i1} poison, i16 %short, 0
  %b = insertvalue {i16, i32, <2 x i1>, i1} %a, i32 %wide, 1
  %c = insertvalue {i16, i32, <2 x i1>, i1} %b, <2 x i1> %test, 2
  %result = insertvalue {i16, i32, <2 x i1>, i1} %c, i1 %less, 3
  ret {i16, i32, <2 x i1>, i1} %result
}

define {i32, i1, i1} @vp_compute(<2 x i32> %input, <2 x i1> %mask, i32 %evl, i1 %lane) {
  %single = bitcast <2 x i32> %input to <2 x float>
  %narrow = call <2 x bfloat> @llvm.vp.fptrunc.v2bf16.v2f32(<2 x float> %single, <2 x i1> %mask, i32 %evl)
  %widened = call <2 x float> @llvm.vp.fpext.v2f32.v2bf16(<2 x bfloat> %narrow, <2 x i1> %mask, i32 %evl)
  %cmp = call <2 x i1> @llvm.vp.fcmp.v2bf16(<2 x bfloat> %narrow, <2 x bfloat> zeroinitializer, metadata !"olt", <2 x i1> %mask, i32 %evl)
  %class = call <2 x i1> @llvm.vp.is.fpclass.v2bf16(<2 x bfloat> %narrow, i32 144, <2 x i1> %mask, i32 %evl)
  %ints = bitcast <2 x float> %widened to <2 x i32>
  %bits = extractelement <2 x i32> %ints, i1 %lane
  %negative = extractelement <2 x i1> %cmp, i1 %lane
  %subnormal = extractelement <2 x i1> %class, i1 %lane
  %a = insertvalue {i32, i1, i1} poison, i32 %bits, 0
  %b = insertvalue {i32, i1, i1} %a, i1 %negative, 1
  %result = insertvalue {i32, i1, i1} %b, i1 %subnormal, 2
  ret {i32, i1, i1} %result
}
