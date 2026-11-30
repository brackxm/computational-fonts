; LLVM 23 raw byte loads and stores preserve pointer payloads across copies.
source_filename = "byte-memory.ll"
target datalayout = "E-p:64:64"

@source = constant b64 bitcast (ptr @increment to b64)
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
  %first = load atomic b32, ptr @source acquire, align 4
  %last = load b32, ptr %source_tail
  %passed = call b32 @transport(b32 %last)
  store b32 %first, ptr %destination
  store atomic b32 %passed, ptr %destination_tail release, align 4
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

define b136 @wide_bytes(b136 %input) {
  ret b136 %input
}

define i32 @copy_atomic_vector(i32 %input) {
  %from = alloca i32, align 4
  %to = alloca i32, align 4
  store i32 %input, ptr %from
  %raw = load atomic <4 x b8>, ptr %from acquire, align 4
  store atomic <4 x b8> %raw, ptr %to release, align 4
  %result = load i32, ptr %to
  ret i32 %result
}
