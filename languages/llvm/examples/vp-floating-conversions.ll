; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <2 x float> @llvm.vp.fptrunc.v2f32.v2f64(<2 x double>, <2 x i1>, i32)
declare <2 x double> @llvm.vp.fpext.v2f64.v2f32(<2 x float>, <2 x i1>, i32)
declare <2 x i32> @llvm.vp.fptosi.v2i32.v2f64(<2 x double>, <2 x i1>, i32)
declare <2 x i32> @llvm.vp.fptoui.v2i32.v2f64(<2 x double>, <2 x i1>, i32)
declare <2 x float> @llvm.vp.sitofp.v2f32.v2i32(<2 x i32>, <2 x i1>, i32)
declare <2 x float> @llvm.vp.uitofp.v2f32.v2i32(<2 x i32>, <2 x i1>, i32)

%result = type { <2 x i64>, <2 x i32>, <2 x i32>, <2 x i32>, <2 x i32> }

define %result @vp_floating_conversions(<2 x i64> %bits, <2 x i32> %integers, <2 x i1> %mask, i32 %evl) {
  %floats = bitcast <2 x i64> %bits to <2 x double>
  %narrow = call <2 x float> @llvm.vp.fptrunc.v2f32.v2f64(<2 x double> %floats, <2 x i1> %mask, i32 %evl)
  %wide = call <2 x double> @llvm.vp.fpext.v2f64.v2f32(<2 x float> %narrow, <2 x i1> %mask, i32 %evl)
  %signed = call <2 x i32> @llvm.vp.fptosi.v2i32.v2f64(<2 x double> %floats, <2 x i1> %mask, i32 %evl)
  %unsigned = call <2 x i32> @llvm.vp.fptoui.v2i32.v2f64(<2 x double> %floats, <2 x i1> %mask, i32 %evl)
  %signed_float = call <2 x float> @llvm.vp.sitofp.v2f32.v2i32(<2 x i32> %integers, <2 x i1> %mask, i32 %evl)
  %unsigned_float = call <2 x float> @llvm.vp.uitofp.v2f32.v2i32(<2 x i32> %integers, <2 x i1> %mask, i32 %evl)
  %wide_bits = bitcast <2 x double> %wide to <2 x i64>
  %signed_bits = bitcast <2 x float> %signed_float to <2 x i32>
  %unsigned_bits = bitcast <2 x float> %unsigned_float to <2 x i32>
  %length_lane = insertelement <2 x i32> poison, i32 %evl, i32 0
  %length = shufflevector <2 x i32> %length_lane, <2 x i32> poison, <2 x i32> zeroinitializer
  %within = icmp ult <2 x i32> <i32 0, i32 1>, %length
  %enabled = and <2 x i1> %within, %mask
  %safe_wide = select <2 x i1> %enabled, <2 x i64> %wide_bits, <2 x i64> zeroinitializer
  %safe_s = select <2 x i1> %enabled, <2 x i32> %signed, <2 x i32> zeroinitializer
  %safe_u = select <2 x i1> %enabled, <2 x i32> %unsigned, <2 x i32> zeroinitializer
  %safe_sf = select <2 x i1> %enabled, <2 x i32> %signed_bits, <2 x i32> zeroinitializer
  %safe_uf = select <2 x i1> %enabled, <2 x i32> %unsigned_bits, <2 x i32> zeroinitializer
  %r0 = insertvalue %result poison, <2 x i64> %safe_wide, 0
  %r1 = insertvalue %result %r0, <2 x i32> %safe_s, 1
  %r2 = insertvalue %result %r1, <2 x i32> %safe_u, 2
  %r3 = insertvalue %result %r2, <2 x i32> %safe_sf, 3
  %r4 = insertvalue %result %r3, <2 x i32> %safe_uf, 4
  ret %result %r4
}
