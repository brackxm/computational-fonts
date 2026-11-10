; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; First enabled nonzero lane, preserving original indices and EVL fallback.
declare i32 @llvm.vp.cttz.elts.i32.v4i32(<4 x i32>,i1 immarg,<4 x i1>,i32)
declare i65 @llvm.vp.cttz.elts.i65.v3i65(<3 x i65>,i1 immarg,<3 x i1>,i32)

define i32 @vp_search_first(<4 x i32> %values,i32 %mask,i32 %length){
 %low=trunc i32 %mask to i4
 %enabled=bitcast i4 %low to <4 x i1>
 %r=call i32 @llvm.vp.cttz.elts.i32.v4i32(<4 x i32> %values,i1 false,<4 x i1> %enabled,i32 %length)
 ret i32 %r
}
define i65 @vp_search_wide(<3 x i65> %values,i32 %mask,i32 %length){
 %low=trunc i32 %mask to i3
 %enabled=bitcast i3 %low to <3 x i1>
 %r=call i65 @llvm.vp.cttz.elts.i65.v3i65(<3 x i65> %values,i1 false,<3 x i1> %enabled,i32 %length)
 ret i65 %r
}
define i32 @vp_search_poison_tail(i32 %first,i32 %mask,i32 %length){
 %values=insertelement <4 x i32> <i32 0,i32 poison,i32 0,i32 poison>,i32 %first,i32 0
 %low=trunc i32 %mask to i4
 %enabled=bitcast i4 %low to <4 x i1>
 %r=call i32 @llvm.vp.cttz.elts.i32.v4i32(<4 x i32> %values,i1 false,<4 x i1> %enabled,i32 %length)
 ret i32 %r
}
