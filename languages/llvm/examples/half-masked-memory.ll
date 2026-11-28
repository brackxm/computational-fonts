; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

declare <2 x half> @llvm.masked.load.v2f16.p0(ptr, i32 immarg, <2 x i1>, <2 x half>)
declare void @llvm.masked.store.v2f16.p0(<2 x half>, ptr, i32 immarg, <2 x i1>)
declare <2 x half> @llvm.masked.gather.v2f16.v2p0(<2 x ptr>, i32 immarg, <2 x i1>, <2 x half>)
declare void @llvm.masked.scatter.v2f16.v2p0(<2 x half>, <2 x ptr>, i32 immarg, <2 x i1>)
declare <2 x half> @llvm.masked.expandload.v2f16(ptr, <2 x i1>, <2 x half>)
declare void @llvm.masked.compressstore.v2f16(<2 x half>, ptr, <2 x i1>)

define { <2 x half>, <2 x half>, <2 x half> } @half_masked_memory(
    <2 x half> %data, i2 %enabled, i32 %index) {
  %buffer = alloca <2 x half>, align 4
  %packed = alloca [2 x half], align 2
  store <2 x half> <half 0xH3C00, half 0xH4000>, ptr %buffer, align 4
  %mask = bitcast i2 %enabled to <2 x i1>
  %loaded = call <2 x half> @llvm.masked.load.v2f16.p0(ptr %buffer, i32 2, <2 x i1> %mask,
    <2 x half> <half 0xH8000, half 0xH7C01>)
  call void @llvm.masked.store.v2f16.p0(<2 x half> %data, ptr %buffer, i32 2, <2 x i1> %mask)
  %position = getelementptr half, ptr %buffer, i32 %index
  %base_lane = insertelement <2 x ptr> poison, ptr %buffer, i32 0
  %addresses = insertelement <2 x ptr> %base_lane, ptr %position, i32 1
  call void @llvm.masked.scatter.v2f16.v2p0(<2 x half> %data, <2 x ptr> %addresses, i32 2, <2 x i1> %mask)
  %gathered = call <2 x half> @llvm.masked.gather.v2f16.v2p0(<2 x ptr> %addresses, i32 2,
    <2 x i1> %mask, <2 x half> <half 0xH8000, half 0xH7C01>)
  call void @llvm.masked.compressstore.v2f16(<2 x half> %data, ptr %packed, <2 x i1> %mask)
  %expanded = call <2 x half> @llvm.masked.expandload.v2f16(ptr %packed, <2 x i1> %mask,
    <2 x half> <half 0xH8000, half 0xH7C01>)
  %r0 = insertvalue { <2 x half>, <2 x half>, <2 x half> } poison, <2 x half> %loaded, 0
  %r1 = insertvalue { <2 x half>, <2 x half>, <2 x half> } %r0, <2 x half> %gathered, 1
  %r2 = insertvalue { <2 x half>, <2 x half>, <2 x half> } %r1, <2 x half> %expanded, 2
  ret { <2 x half>, <2 x half>, <2 x half> } %r2
}
