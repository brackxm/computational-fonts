; Assemble with LLVM 23 or later for the paired bitcode example.
source_filename = "atomic-number-extrema.ll"
target triple = "x86_64-unknown-linux-gnu"

@scalar = global half zeroinitializer, align 2
@pair = global [3 x half] zeroinitializer, align 4

declare i32 @fetestexcept(i32)

define {i16, i16} @maximum(i16 %left, i16 %right) {
  %a = bitcast i16 %left to half
  %b = bitcast i16 %right to half
  store half %a, ptr @scalar, align 2
  %old = atomicrmw fmaximumnum ptr @scalar, half %b monotonic, align 2
  %now = load half, ptr @scalar, align 2
  %old_bits = bitcast half %old to i16
  %new_bits = bitcast half %now to i16
  %r0 = insertvalue {i16, i16} poison, i16 %old_bits, 0
  %r = insertvalue {i16, i16} %r0, i16 %new_bits, 1
  ret {i16, i16} %r
}

define {<2 x i16>, <2 x i16>, i32} @elementwise_minimum(<2 x i16> %left, <2 x i16> %right) strictfp denormal_fpenv(ieee) {
  %a = bitcast <2 x i16> %left to <2 x half>
  %b = bitcast <2 x i16> %right to <2 x half>
  %lane_aligned = getelementptr [3 x half], ptr @pair, i32 0, i32 1
  store <2 x half> %a, ptr %lane_aligned, align 2
  %old = atomicrmw volatile elementwise fminimumnum ptr %lane_aligned, <2 x half> %b syncscope("singlethread") acq_rel, align 2
  %now = load <2 x half>, ptr %lane_aligned, align 2
  %old_bits = bitcast <2 x half> %old to <2 x i16>
  %new_bits = bitcast <2 x half> %now to <2 x i16>
  %flags = call i32 @fetestexcept(i32 -1)
  %r0 = insertvalue {<2 x i16>, <2 x i16>, i32} poison, <2 x i16> %old_bits, 0
  %r1 = insertvalue {<2 x i16>, <2 x i16>, i32} %r0, <2 x i16> %new_bits, 1
  %r = insertvalue {<2 x i16>, <2 x i16>, i32} %r1, i32 %flags, 2
  ret {<2 x i16>, <2 x i16>, i32} %r
}
