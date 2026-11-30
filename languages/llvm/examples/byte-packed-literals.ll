; LLVM 23 stores these byte literals in compact bitcode records.
source_filename = "byte-packed-literals.ll"
target datalayout = "e-p:64:64"

@packet = constant [4 x b8] c"\01\10u\D0"
@words = constant [2 x b16] [b16 258, b16 511]

define {i8,i16,i16} @compute(i1 %choose) {
  %slot = alloca <2 x b16>
  %raw = select i1 %choose, <2 x b16> <b16 99, b16 43009>, <2 x b16> <b16 7, b16 32>
  store <2 x b16> %raw, ptr %slot
  %word = load i16, ptr %slot
  %tail = getelementptr [4 x b8], ptr @packet, i32 0, i32 3
  %octet = load i8, ptr %tail
  %other = getelementptr [2 x b16], ptr @words, i32 0, i32 1
  %wide = load i16, ptr %other
  %a = insertvalue {i8,i16,i16} poison, i8 %octet, 0
  %b = insertvalue {i8,i16,i16} %a, i16 %word, 1
  %result = insertvalue {i8,i16,i16} %b, i16 %wide, 2
  ret {i8,i16,i16} %result
}
