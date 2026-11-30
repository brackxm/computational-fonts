; Assemble with LLVM 23 or later for the paired bitcode example.
source_filename = "vector-atomic-rmw.ll"
target triple = "x86_64-unknown-linux-gnu"

@counts = global <2 x i32> <i32 -1, i32 7>, align 8
@old_data = constant i32 3, align 4
@new_data = constant i32 9, align 4
@slots = global [3 x ptr] [ptr null, ptr @old_data, ptr @increment], align 16

define {<2 x i32>, <2 x i32>} @integer_update(<2 x i32> %input) {
  %old = atomicrmw add ptr @counts, <2 x i32> %input acq_rel
  %now = load <2 x i32>, ptr @counts, align 8
  %pair = insertvalue {<2 x i32>, <2 x i32>} poison, <2 x i32> %old, 0
  %result = insertvalue {<2 x i32>, <2 x i32>} %pair, <2 x i32> %now, 1
  ret {<2 x i32>, <2 x i32>} %result
}

define internal i32 @increment(i32 %x) {
  %r = add i32 %x, 1
  ret i32 %r
}

define internal i32 @decrement(i32 %x) {
  %r = sub i32 %x, 1
  ret i32 %r
}

define {i32, i32, i32, i32} @pointer_exchange(i1 %choice) {
  %callee = select i1 %choice, ptr @decrement, ptr @increment
  %new = insertelement <2 x ptr> <ptr @new_data, ptr poison>, ptr %callee, i32 1
  %base = getelementptr [3 x ptr], ptr @slots, i32 0, i32 1
  %old = atomicrmw volatile elementwise xchg ptr %base, <2 x ptr> %new syncscope("singlethread") release, align 8
  %now = load <2 x ptr>, ptr %base, align 8
  %old_data_ptr = extractelement <2 x ptr> %old, i32 0
  %new_data_ptr = extractelement <2 x ptr> %now, i32 0
  %old_callee = extractelement <2 x ptr> %old, i32 1
  %new_callee = extractelement <2 x ptr> %now, i32 1
  %a = load i32, ptr %old_data_ptr, align 4
  %b = load i32, ptr %new_data_ptr, align 4
  %c = call i32 %old_callee(i32 %a)
  %d = call i32 %new_callee(i32 %b)
  %r0 = insertvalue {i32, i32, i32, i32} poison, i32 %a, 0
  %r1 = insertvalue {i32, i32, i32, i32} %r0, i32 %b, 1
  %r2 = insertvalue {i32, i32, i32, i32} %r1, i32 %c, 2
  %result = insertvalue {i32, i32, i32, i32} %r2, i32 %d, 3
  ret {i32, i32, i32, i32} %result
}

define {<2 x i16>, <2 x i16>} @bfloat_exchange(<2 x i16> %input) strictfp {
  %slots = alloca [3 x bfloat], align 4
  %base = getelementptr bfloat, ptr %slots, i64 1
  store <2 x bfloat> <bfloat 0xRFF81, bfloat -0.0>, ptr %base, align 2
  %new = bitcast <2 x i16> %input to <2 x bfloat>
  %old = atomicrmw elementwise xchg ptr %base, <2 x bfloat> %new acq_rel, align 2
  %now = load <2 x bfloat>, ptr %base, align 2
  %prior_bits = bitcast <2 x bfloat> %old to <2 x i16>
  %new_bits = bitcast <2 x bfloat> %now to <2 x i16>
  %pair = insertvalue {<2 x i16>, <2 x i16>} poison, <2 x i16> %prior_bits, 0
  %result = insertvalue {<2 x i16>, <2 x i16>} %pair, <2 x i16> %new_bits, 1
  ret {<2 x i16>, <2 x i16>} %result
}
