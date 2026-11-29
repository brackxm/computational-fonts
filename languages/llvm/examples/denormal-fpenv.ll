; Assemble with LLVM 23 or newer to produce first-class denormal attributes in bitcode.
source_filename = "denormal-fpenv.ll"
target triple = "x86_64-unknown-linux-gnu"

define i16 @half_denormal(i16 %bits) #0 {
  %input = bitcast i16 %bits to half
  %sum = fadd half %input, -0.0
  %result = bitcast half %sum to i16
  ret i16 %result
}

define i32 @float_denormal(i32 %bits) #0 {
  %input = bitcast i32 %bits to float
  %sum = fadd float %input, -0.0
  %result = bitcast float %sum to i32
  ret i32 %result
}

define i16 @ieee_denormal(i16 %bits) denormal_fpenv(ieee) {
  %input = bitcast i16 %bits to half
  %sum = fadd half %input, -0.0
  %result = bitcast half %sum to i16
  ret i16 %result
}

define {i16, i32, i16} @compute(i16 %half, i32 %float) {
  %h = call i16 @half_denormal(i16 %half)
  %f = call i32 @float_denormal(i32 %float)
  %ieee = call i16 @ieee_denormal(i16 %half)
  %r0 = insertvalue {i16, i32, i16} poison, i16 %h, 0
  %r1 = insertvalue {i16, i32, i16} %r0, i32 %f, 1
  %r = insertvalue {i16, i32, i16} %r1, i16 %ieee, 2
  ret {i16, i32, i16} %r
}

attributes #0 = { noinline denormal_fpenv(preservesign, float: positivezero) }
