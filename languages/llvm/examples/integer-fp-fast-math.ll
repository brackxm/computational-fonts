; Assemble with LLVM 23 or later for the paired bitcode example.
source_filename = "integer-fp-fast-math.ll"

define i16 @signed_half(i32 %input) denormal_fpenv(ieee) {
  %value = sitofp ninf nsz i32 %input to half
  %bits = bitcast half %value to i16
  ret i16 %bits
}

define i16 @unsigned_half(i16 %input) {
  %value = uitofp nnan ninf nneg i16 %input to half
  %bits = bitcast half %value to i16
  ret i16 %bits
}

define <2 x i16> @vector_half(<2 x i32> %input) {
  %value = uitofp fast <2 x i32> %input to <2 x half>
  %bits = bitcast <2 x half> %value to <2 x i16>
  %defined = freeze <2 x i16> %bits
  ret <2 x i16> %defined
}
