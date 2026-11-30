; Assemble with LLVM 23 or later for the paired bitcode example.
source_filename = "floating-literals.ll"
target triple = "x86_64-unknown-linux-gnu"

@payload = private constant half -snan(0x21)

define {i16, i16, i32, i64, <2 x i16>} @compute(i1 %choice) denormal_fpenv(ieee) {
  br i1 %choice, label %f0xFACE, label %other

f0xFACE:
  %sum = fadd float 0x1.000002p+0, 0.1
  br label %join

other:
  br label %join

join:
  %half_value = phi half [ f0x8000, %f0xFACE ], [ -inf, %other ]
  %float_value = phi float [ %sum, %f0xFACE ], [ +snan(0x201), %other ]
  %stored_value = load half, ptr @payload, align 2
  %half_bits = bitcast half %half_value to i16
  %stored_bits = bitcast half %stored_value to i16
  %float_bits = bitcast float %float_value to i32
  %double_bits = bitcast double -nan(0x12345) to i64
  %vector_bits = bitcast <2 x half> splat (half 0x1.0p-24) to <2 x i16>
  %r0 = insertvalue {i16, i16, i32, i64, <2 x i16>} poison, i16 %half_bits, 0
  %r1 = insertvalue {i16, i16, i32, i64, <2 x i16>} %r0, i16 %stored_bits, 1
  %r2 = insertvalue {i16, i16, i32, i64, <2 x i16>} %r1, i32 %float_bits, 2
  %r3 = insertvalue {i16, i16, i32, i64, <2 x i16>} %r2, i64 %double_bits, 3
  %result = insertvalue {i16, i16, i32, i64, <2 x i16>} %r3, <2 x i16> %vector_bits, 4
  ret {i16, i16, i32, i64, <2 x i16>} %result
}
