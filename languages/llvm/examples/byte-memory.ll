; LLVM 23 raw byte loads and stores preserve pointer payloads across copies.
source_filename = "byte-memory.ll"
target datalayout = "E-p:64:64"

@source = constant ptr @increment
@large = constant b128 79228162514264337593543950336

define i8 @increment(i8 %input) {
  %result = add i8 %input, 12
  ret i8 %result
}

define b32 @transport(b32 %raw) {
  %defined = freeze b32 %raw
  ret b32 %defined
}

define i8 @compute(i8 %input) {
  %destination = alloca [2 x b32]
  %source_tail = getelementptr b32, ptr @source, i64 1
  %destination_tail = getelementptr [2 x b32], ptr %destination, i64 0, i64 1
  %first = load b32, ptr @source
  %last = load b32, ptr %source_tail
  %passed = call b32 @transport(b32 %last)
  store b32 %first, ptr %destination
  store b32 %passed, ptr %destination_tail
  %function = load ptr, ptr %destination
  %result = call i8 %function(i8 %input)
  ret i8 %result
}

define {i64,i16} @literals() {
  %word = alloca b16
  store b16 -61, ptr %word
  %small = load i16, ptr %word
  %wide = load i64, ptr @large
  %pair = insertvalue {i64,i16} poison, i64 %wide, 0
  %result = insertvalue {i64,i16} %pair, i16 %small, 1
  ret {i64,i16} %result
}
