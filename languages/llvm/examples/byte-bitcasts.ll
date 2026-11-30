; Byte bitcast instructions in native LLVM 23 bitcode.
source_filename = "byte-bitcasts.ll"
target datalayout = "E-p:64:64"

define {i8,i16} @compute(i8 %letter, i16 %word) {
  %storage = alloca i8
  store i8 %letter, ptr %storage
  %pieces = bitcast ptr %storage to <2 x b32>
  %raw_pointer = bitcast <2 x b32> %pieces to b64
  %pointer = bitcast b64 %raw_pointer to ptr
  %character = load i8, ptr %pointer
  %raw_word = bitcast i16 %word to <2 x b8>
  %combined = bitcast <2 x b8> %raw_word to b16
  %number = bitcast b16 %combined to i16
  %first = insertvalue {i8,i16} poison, i8 %character, 0
  %result = insertvalue {i8,i16} %first, i16 %number, 1
  ret {i8,i16} %result
}
