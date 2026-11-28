; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <2 x half> @llvm.vp.load.v2f16.p0(ptr, <2 x i1>, i32)
declare void @llvm.vp.store.v2f16.p0(<2 x half>, ptr, <2 x i1>, i32)
declare <2 x half> @llvm.vp.gather.v2f16.v2p0(<2 x ptr>, <2 x i1>, i32)
declare void @llvm.vp.scatter.v2f16.v2p0(<2 x half>, <2 x ptr>, <2 x i1>, i32)
declare <2 x half> @llvm.experimental.vp.strided.load.v2f16.p0.i64(ptr, i64, <2 x i1>, i32)
declare void @llvm.experimental.vp.strided.store.v2f16.p0.i64(<2 x half>, ptr, i64, <2 x i1>, i32)

define { <2 x half>, <2 x half>, <2 x half>, <2 x half> } @vp_half_memory(
    <2 x half> %data, i2 %enabled, i32 %length, i32 %index) {
  %buffer = alloca <2 x half>, align 4
  %destination = alloca <2 x half>, align 4
  store <2 x half> <half 0xH3C00, half 0xH4000>, ptr %buffer, align 4
  store <2 x half> zeroinitializer, ptr %destination, align 4
  %mask = bitcast i2 %enabled to <2 x i1>
  %loaded = call <2 x half> @llvm.vp.load.v2f16.p0(ptr align 4 %buffer, <2 x i1> %mask, i32 %length)
  call void @llvm.vp.store.v2f16.p0(<2 x half> %data, ptr align 4 %buffer, <2 x i1> %mask, i32 %length)
  %position = getelementptr half, ptr %buffer, i32 %index
  %base_lane = insertelement <2 x ptr> poison, ptr %buffer, i32 0
  %addresses = insertelement <2 x ptr> %base_lane, ptr %position, i32 1
  call void @llvm.vp.scatter.v2f16.v2p0(<2 x half> %data, <2 x ptr> %addresses, <2 x i1> %mask, i32 %length)
  %gathered = call <2 x half> @llvm.vp.gather.v2f16.v2p0(<2 x ptr> %addresses, <2 x i1> %mask, i32 %length)
  %last = getelementptr half, ptr %buffer, i32 1
  %backward = call <2 x half> @llvm.experimental.vp.strided.load.v2f16.p0.i64(
    ptr align 2 %last, i64 -2, <2 x i1> %mask, i32 %length)
  %last_destination = getelementptr half, ptr %destination, i32 1
  call void @llvm.experimental.vp.strided.store.v2f16.p0.i64(
    <2 x half> %data, ptr align 2 %last_destination, i64 -2, <2 x i1> %mask, i32 %length)
  %stored = load <2 x half>, ptr %destination, align 4
  %load_defined = freeze <2 x half> %loaded
  %gather_defined = freeze <2 x half> %gathered
  %strided_defined = freeze <2 x half> %backward
  %r0 = insertvalue { <2 x half>, <2 x half>, <2 x half>, <2 x half> } poison, <2 x half> %load_defined, 0
  %r1 = insertvalue { <2 x half>, <2 x half>, <2 x half>, <2 x half> } %r0, <2 x half> %gather_defined, 1
  %r2 = insertvalue { <2 x half>, <2 x half>, <2 x half>, <2 x half> } %r1, <2 x half> %strided_defined, 2
  %r3 = insertvalue { <2 x half>, <2 x half>, <2 x half>, <2 x half> } %r2, <2 x half> %stored, 3
  ret { <2 x half>, <2 x half>, <2 x half>, <2 x half> } %r3
}
