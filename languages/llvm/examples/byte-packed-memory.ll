; LLVM 23 raw byte loads and stores with non-byte-aligned widths.
source_filename = "byte-packed-memory.ll"
target datalayout = "e-p:64:64"

define i8 @compute(i8 %input, i1 %keep) {
  %from = alloca i8
  %to = alloca i8
  store i8 %input, ptr %from
  %raw = load <4 x b2>, ptr %from, align 1
  %first = extractelement <4 x b2> %raw, i32 0
  %lane = select i1 %keep, b2 %first, b2 2
  %out = insertelement <4 x b2> %raw, b2 %lane, i32 0
  store <4 x b2> %out, ptr %to, align 1
  %decoded = load i8, ptr %to
  ret i8 %decoded
}

define i16 @freeze_padding(i16 %input) {
  %from = alloca i16
  %to = alloca i16
  store i16 %input, ptr %from
  %raw = load b9, ptr %from
  %frozen = freeze b9 %raw
  store b9 %frozen, ptr %to
  %decoded = load i16, ptr %to
  ret i16 %decoded
}

define {b1, b255} @odd_literals() {
  ret {b1, b255} {b1 -1, b255 -61}
}
