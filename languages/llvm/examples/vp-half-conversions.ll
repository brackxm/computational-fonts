; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <2 x half> @llvm.vp.fptrunc.v2f16.v2f32(<2 x float>, <2 x i1>, i32)
declare <2 x half> @llvm.vp.fptrunc.v2f16.v2f64(<2 x double>, <2 x i1>, i32)
declare <2 x float> @llvm.vp.fpext.v2f32.v2f16(<2 x half>, <2 x i1>, i32)
declare <2 x double> @llvm.vp.fpext.v2f64.v2f16(<2 x half>, <2 x i1>, i32)
declare <2 x half> @llvm.vp.sitofp.v2f16.v2i16(<2 x i16>, <2 x i1>, i32)
declare <2 x half> @llvm.vp.uitofp.v2f16.v2i16(<2 x i16>, <2 x i1>, i32)
declare <2 x i8> @llvm.vp.fptosi.v2i8.v2f16(<2 x half>, <2 x i1>, i32)
declare <2 x i8> @llvm.vp.fptoui.v2i8.v2f16(<2 x half>, <2 x i1>, i32)

%result = type { <2 x half>, <2 x half>, <2 x float>, <2 x double>, <2 x half>, <2 x half>, <2 x i8>, <2 x i8> }

define %result @vp_half_conversions(<2 x double> %doubles, <2 x float> %singles, <2 x half> %halves,
                                    <2 x i16> %integers, <2 x i1> %mask, i32 %evl) {
  %narrow_double = call <2 x half> @llvm.vp.fptrunc.v2f16.v2f64(<2 x double> %doubles, <2 x i1> %mask, i32 %evl)
  %narrow_single = call <2 x half> @llvm.vp.fptrunc.v2f16.v2f32(<2 x float> %singles, <2 x i1> %mask, i32 %evl)
  %wide_single = call <2 x float> @llvm.vp.fpext.v2f32.v2f16(<2 x half> %narrow_double, <2 x i1> %mask, i32 %evl)
  %wide_double = call <2 x double> @llvm.vp.fpext.v2f64.v2f16(<2 x half> %narrow_single, <2 x i1> %mask, i32 %evl)
  %signed_half = call <2 x half> @llvm.vp.sitofp.v2f16.v2i16(<2 x i16> %integers, <2 x i1> %mask, i32 %evl)
  %unsigned_half = call <2 x half> @llvm.vp.uitofp.v2f16.v2i16(<2 x i16> %integers, <2 x i1> %mask, i32 %evl)
  %signed_int = call <2 x i8> @llvm.vp.fptosi.v2i8.v2f16(<2 x half> %halves, <2 x i1> %mask, i32 %evl)
  %unsigned_int = call <2 x i8> @llvm.vp.fptoui.v2i8.v2f16(<2 x half> %halves, <2 x i1> %mask, i32 %evl)

  %defined_nd = freeze <2 x half> %narrow_double
  %defined_ns = freeze <2 x half> %narrow_single
  %defined_ws = freeze <2 x float> %wide_single
  %defined_wd = freeze <2 x double> %wide_double
  %defined_sh = freeze <2 x half> %signed_half
  %defined_uh = freeze <2 x half> %unsigned_half
  %length_lane = insertelement <2 x i32> poison, i32 %evl, i32 0
  %length = shufflevector <2 x i32> %length_lane, <2 x i32> poison, <2 x i32> zeroinitializer
  %within = icmp ult <2 x i32> <i32 0, i32 1>, %length
  %enabled = and <2 x i1> %within, %mask
  %defined_si = select <2 x i1> %enabled, <2 x i8> %signed_int, <2 x i8> zeroinitializer
  %defined_ui = select <2 x i1> %enabled, <2 x i8> %unsigned_int, <2 x i8> zeroinitializer

  %r0 = insertvalue %result poison, <2 x half> %defined_nd, 0
  %r1 = insertvalue %result %r0, <2 x half> %defined_ns, 1
  %r2 = insertvalue %result %r1, <2 x float> %defined_ws, 2
  %r3 = insertvalue %result %r2, <2 x double> %defined_wd, 3
  %r4 = insertvalue %result %r3, <2 x half> %defined_sh, 4
  %r5 = insertvalue %result %r4, <2 x half> %defined_uh, 5
  %r6 = insertvalue %result %r5, <2 x i8> %defined_si, 6
  %r7 = insertvalue %result %r6, <2 x i8> %defined_ui, 7
  ret %result %r7
}
