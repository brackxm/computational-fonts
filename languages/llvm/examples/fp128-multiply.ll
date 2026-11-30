; Full-width binary128 multiplication and single-rounding fused multiply-add.
source_filename = "fp128-multiply.ll"

declare fp128 @llvm.fma.f128(fp128, fp128, fp128)

define i128 @multiply(i128 %left, i128 %right) {
  %a = bitcast i128 %left to fp128
  %b = bitcast i128 %right to fp128
  %value = fmul fp128 %a, %b
  %bits = bitcast fp128 %value to i128
  ret i128 %bits
}

define i128 @fused(i128 %left, i128 %right, i128 %addend) {
  %a = bitcast i128 %left to fp128
  %b = bitcast i128 %right to fp128
  %z = bitcast i128 %addend to fp128
  %value = call fp128 @llvm.fma.f128(fp128 %a, fp128 %b, fp128 %z)
  %bits = bitcast fp128 %value to i128
  ret i128 %bits
}
