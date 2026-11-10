; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Integer partial reductions fold complete subvectors into accumulator lanes.
declare <2 x i32> @llvm.experimental.vector.partial.reduce.add.v2i32.v4i32(<2 x i32>,<4 x i32>)
declare <3 x i3> @llvm.experimental.vector.partial.reduce.add.v3i3.v9i3(<3 x i3>,<9 x i3>)
declare <2 x i65> @llvm.experimental.vector.partial.reduce.add.v2i65.v4i65(<2 x i65>,<4 x i65>)

define <2 x i32> @partial_sum(<2 x i32> %start,<4 x i32> %values){
 %r=call <2 x i32> @llvm.experimental.vector.partial.reduce.add.v2i32.v4i32(<2 x i32> %start,<4 x i32> %values)
 ret <2 x i32> %r
}
define <3 x i3> @partial_wrap(<3 x i3> %start,<9 x i3> %values){
 %r=call <3 x i3> @llvm.experimental.vector.partial.reduce.add.v3i3.v9i3(<3 x i3> %start,<9 x i3> %values)
 ret <3 x i3> %r
}
define <2 x i65> @partial_wide(<2 x i65> %start,<4 x i65> %values){
 %r=call <2 x i65> @llvm.experimental.vector.partial.reduce.add.v2i65.v4i65(<2 x i65> %start,<4 x i65> %values)
 ret <2 x i65> %r
}
define i32 @partial_poison_lane(i32 %x){
 %start=insertelement <2 x i32> poison,i32 %x,i32 0
 %r=call <2 x i32> @llvm.experimental.vector.partial.reduce.add.v2i32.v4i32(<2 x i32> %start,<4 x i32> <i32 3,i32 poison,i32 7,i32 poison>)
 %result=extractelement <2 x i32> %r,i32 0
 ret i32 %result
}
