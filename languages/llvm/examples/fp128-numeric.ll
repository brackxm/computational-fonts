; LLVM binary128 comparisons, class checks, and direct precision casts.
source_filename = "fp128-numeric.ll"

declare i1 @llvm.is.fpclass.f128(fp128, i32 immarg)
declare double @llvm.experimental.constrained.fptrunc.f64.f128(fp128, metadata, metadata)
declare <2 x double> @llvm.vp.fptrunc.v2f64.v2f128(<2 x fp128>, <2 x i1>, i32)
declare <2 x fp128> @llvm.vp.fpext.v2f128.v2f64(<2 x double>, <2 x i1>, i32)
declare <2 x i1> @llvm.vp.fcmp.v2f128(<2 x fp128>, <2 x fp128>, metadata, <2 x i1>, i32)
declare <2 x i1> @llvm.vp.is.fpclass.v2f128(<2 x fp128>, i32 immarg, <2 x i1>, i32)
declare i16 @llvm.fptosi.sat.i16.f128(fp128)
declare i16 @llvm.fptoui.sat.i16.f128(fp128)
declare <2 x fp128> @llvm.vp.sitofp.v2f128.v2i128(<2 x i128>, <2 x i1>, i32)
declare <2 x i128> @llvm.vp.fptosi.v2i128.v2f128(<2 x fp128>, <2 x i1>, i32)

define {i1, i1, i1} @compare(i128 %left, i128 %right) {
  %a = bitcast i128 %left to fp128
  %b = bitcast i128 %right to fp128
  %less = fcmp olt fp128 %a, %b
  %unordered = fcmp uno fp128 %a, %b
  %subnormal = call i1 @llvm.is.fpclass.f128(fp128 %a, i32 144)
  %first = insertvalue {i1, i1, i1} poison, i1 %less, 0
  %second = insertvalue {i1, i1, i1} %first, i1 %unordered, 1
  %result = insertvalue {i1, i1, i1} %second, i1 %subnormal, 2
  ret {i1, i1, i1} %result
}

define {i128, i64} @convert(i64 %narrow, i128 %wide) {
  %a = bitcast i64 %narrow to double
  %b = bitcast i128 %wide to fp128
  %extended = fpext double %a to fp128
  %rounded = call double @llvm.experimental.constrained.fptrunc.f64.f128(
      fp128 %b, metadata !"round.upward", metadata !"fpexcept.ignore")
  %full = bitcast fp128 %extended to i128
  %short = bitcast double %rounded to i64
  %first = insertvalue {i128, i64} poison, i128 %full, 0
  %result = insertvalue {i128, i64} %first, i64 %short, 1
  ret {i128, i64} %result
}

define {i128, i1, i1} @predicated(<2 x i128> %raw, <2 x i1> %mask, i32 %evl, i1 %lane) {
  %values = bitcast <2 x i128> %raw to <2 x fp128>
  %narrow = call <2 x double> @llvm.vp.fptrunc.v2f64.v2f128(<2 x fp128> %values, <2 x i1> %mask, i32 %evl)
  %wide = call <2 x fp128> @llvm.vp.fpext.v2f128.v2f64(<2 x double> %narrow, <2 x i1> %mask, i32 %evl)
  %cmp = call <2 x i1> @llvm.vp.fcmp.v2f128(
      <2 x fp128> %values, <2 x fp128> zeroinitializer, metadata !"olt", <2 x i1> %mask, i32 %evl)
  %classes = call <2 x i1> @llvm.vp.is.fpclass.v2f128(
      <2 x fp128> %values, i32 144, <2 x i1> %mask, i32 %evl)
  %ints = bitcast <2 x fp128> %wide to <2 x i128>
  %bits = extractelement <2 x i128> %ints, i1 %lane
  %negative = extractelement <2 x i1> %cmp, i1 %lane
  %subnormal = extractelement <2 x i1> %classes, i1 %lane
  %first = insertvalue {i128, i1, i1} poison, i128 %bits, 0
  %second = insertvalue {i128, i1, i1} %first, i1 %negative, 1
  %result = insertvalue {i128, i1, i1} %second, i1 %subnormal, 2
  ret {i128, i1, i1} %result
}

define {i128, i16, i16} @integers(i128 %integer, i128 %raw) {
  %wide = uitofp i128 %integer to fp128
  %real = bitcast i128 %raw to fp128
  %signed = call i16 @llvm.fptosi.sat.i16.f128(fp128 %real)
  %unsigned = call i16 @llvm.fptoui.sat.i16.f128(fp128 %real)
  %bits = bitcast fp128 %wide to i128
  %first = insertvalue {i128, i16, i16} poison, i128 %bits, 0
  %second = insertvalue {i128, i16, i16} %first, i16 %signed, 1
  %result = insertvalue {i128, i16, i16} %second, i16 %unsigned, 2
  ret {i128, i16, i16} %result
}

define i128 @vp_integer_roundtrip(<2 x i128> %values, <2 x i1> %mask, i32 %evl, i1 %lane) {
  %wide = call <2 x fp128> @llvm.vp.sitofp.v2f128.v2i128(<2 x i128> %values, <2 x i1> %mask, i32 %evl)
  %integers = call <2 x i128> @llvm.vp.fptosi.v2i128.v2f128(<2 x fp128> %wide, <2 x i1> %mask, i32 %evl)
  %result = extractelement <2 x i128> %integers, i1 %lane
  ret i128 %result
}
