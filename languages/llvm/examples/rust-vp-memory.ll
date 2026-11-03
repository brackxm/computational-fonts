; ModuleID = 'vp_memory.8e6f23cfdda05255-cgu.0'
source_filename = "vp_memory.8e6f23cfdda05255-cgu.0"
target datalayout = "e-m:o-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx11.0.0"

@_ZN9vp_memory9CALLBACKS17hd0af5bde95f6a55cE = internal unnamed_addr constant <{ ptr, ptr, ptr, ptr }> <{ ptr @_ZN9vp_memory4add317ha6f7dc9fbc22ed91E, ptr @_ZN9vp_memory4mul517h20a0afdd99175951E, ptr @_ZN9vp_memory4xor717hb410162fb4e0b432E, ptr @_ZN9vp_memory4sub217hddac916fe0922dfdE }>, align 8

; Function Attrs: nofree norecurse nosync nounwind memory(none)
define noundef i32 @rust_tail_sum(i32 noundef %word, i32 noundef %mask, i32 noundef %n) unnamed_addr #0 personality ptr @rust_eh_personality {
bb4.lr.ph:
  %_15 = urem i32 %n, 5
  %_13.not = icmp eq i32 %_15, 0
  %0 = and i32 %mask, 1
  %1 = icmp eq i32 %0, 0
  %or.cond = or i1 %_13.not, %1
  %_18 = and i32 %word, 255
  %sum.sroa.0.1 = select i1 %or.cond, i32 0, i32 %_18
  %iter.sroa.2.17.extract.shift = lshr i32 %word, 8
  %_13.1 = icmp samesign ule i32 %_15, 1
  %2 = and i32 %mask, 2
  %3 = icmp eq i32 %2, 0
  %or.cond18 = or i1 %_13.1, %3
  %_18.1 = and i32 %iter.sroa.2.17.extract.shift, 255
  %4 = add nuw nsw i32 %sum.sroa.0.1, %_18.1
  %sum.sroa.0.1.1 = select i1 %or.cond18, i32 %sum.sroa.0.1, i32 %4
  %iter.sroa.2.18.extract.shift = lshr i32 %word, 16
  %_13.2 = icmp samesign ule i32 %_15, 2
  %5 = and i32 %mask, 4
  %6 = icmp eq i32 %5, 0
  %or.cond20 = or i1 %_13.2, %6
  %_18.2 = and i32 %iter.sroa.2.18.extract.shift, 255
  %7 = add nsw i32 %sum.sroa.0.1.1, %_18.2
  %sum.sroa.0.1.2 = select i1 %or.cond20, i32 %sum.sroa.0.1.1, i32 %7
  %iter.sroa.2.19.extract.shift = lshr i32 %word, 24
  %_13.3 = icmp samesign ule i32 %_15, 3
  %8 = and i32 %mask, 8
  %9 = icmp eq i32 %8, 0
  %or.cond22 = or i1 %_13.3, %9
  %10 = add nsw i32 %sum.sroa.0.1.2, %iter.sroa.2.19.extract.shift
  %sum.sroa.0.1.3 = select i1 %or.cond22, i32 %sum.sroa.0.1.2, i32 %10
  ret i32 %sum.sroa.0.1.3
}

; Function Attrs: nofree norecurse nosync nounwind memory(none)
define noundef i32 @rust_scatter_word(i32 noundef %word, i32 noundef %indices, i32 noundef %mask, i32 noundef %n) unnamed_addr #0 personality ptr @rust_eh_personality {
bb4.lr.ph:
  %data = alloca [4 x i8], align 4
  call void @llvm.lifetime.start.p0(i64 4, ptr nonnull %data)
  store i32 0, ptr %data, align 4
  %_16 = urem i32 %n, 5
  %_15 = zext nneg i32 %_16 to i64
  %broadcast.splatinsert = insertelement <4 x i64> poison, i64 %_15, i64 0
  %broadcast.splat = shufflevector <4 x i64> %broadcast.splatinsert, <4 x i64> poison, <4 x i32> zeroinitializer
  %broadcast.splatinsert15 = insertelement <4 x i32> poison, i32 %mask, i64 0
  %broadcast.splat16 = shufflevector <4 x i32> %broadcast.splatinsert15, <4 x i32> poison, <4 x i32> zeroinitializer
  %0 = bitcast i32 %word to <4 x i8>
  %1 = icmp samesign ugt <4 x i64> %broadcast.splat, <i64 0, i64 1, i64 2, i64 3>
  %2 = and <4 x i32> %broadcast.splat16, <i32 1, i32 2, i32 4, i32 8>
  %3 = icmp ne <4 x i32> %2, zeroinitializer
  %4 = select <4 x i1> %1, <4 x i1> %3, <4 x i1> zeroinitializer
  %5 = extractelement <4 x i1> %4, i64 0
  br i1 %5, label %pred.store.if, label %pred.store.continue

pred.store.if:                                    ; preds = %bb4.lr.ph
  %6 = and i32 %indices, 3
  %7 = zext nneg i32 %6 to i64
  %8 = getelementptr inbounds nuw i8, ptr %data, i64 %7
  %9 = extractelement <4 x i8> %0, i64 0
  store i8 %9, ptr %8, align 1
  br label %pred.store.continue

pred.store.continue:                              ; preds = %pred.store.if, %bb4.lr.ph
  %10 = extractelement <4 x i1> %4, i64 1
  br i1 %10, label %pred.store.if17, label %pred.store.continue18

pred.store.if17:                                  ; preds = %pred.store.continue
  %11 = lshr i32 %indices, 8
  %12 = and i32 %11, 3
  %13 = zext nneg i32 %12 to i64
  %14 = getelementptr inbounds nuw i8, ptr %data, i64 %13
  %15 = extractelement <4 x i8> %0, i64 1
  store i8 %15, ptr %14, align 1
  br label %pred.store.continue18

pred.store.continue18:                            ; preds = %pred.store.if17, %pred.store.continue
  %16 = extractelement <4 x i1> %4, i64 2
  br i1 %16, label %pred.store.if19, label %pred.store.continue20

pred.store.if19:                                  ; preds = %pred.store.continue18
  %17 = lshr i32 %indices, 16
  %18 = and i32 %17, 3
  %19 = zext nneg i32 %18 to i64
  %20 = getelementptr inbounds nuw i8, ptr %data, i64 %19
  %21 = extractelement <4 x i8> %0, i64 2
  store i8 %21, ptr %20, align 1
  br label %pred.store.continue20

pred.store.continue20:                            ; preds = %pred.store.if19, %pred.store.continue18
  %22 = extractelement <4 x i1> %4, i64 3
  br i1 %22, label %pred.store.if21, label %bb5

pred.store.if21:                                  ; preds = %pred.store.continue20
  %23 = lshr i32 %indices, 24
  %24 = and i32 %23, 3
  %25 = zext nneg i32 %24 to i64
  %26 = getelementptr inbounds nuw i8, ptr %data, i64 %25
  %27 = extractelement <4 x i8> %0, i64 3
  store i8 %27, ptr %26, align 1
  br label %bb5

bb5:                                              ; preds = %pred.store.if21, %pred.store.continue20
  %_24.sroa.0.0.copyload.pre = load i32, ptr %data, align 4
  call void @llvm.lifetime.end.p0(i64 4, ptr nonnull %data)
  ret i32 %_24.sroa.0.0.copyload.pre
}

; vp_memory::add3
; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define internal noundef i32 @_ZN9vp_memory4add317ha6f7dc9fbc22ed91E(i32 noundef %x) unnamed_addr #1 {
start:
  %_0 = add i32 %x, 3
  ret i32 %_0
}

; vp_memory::mul5
; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define internal noundef i32 @_ZN9vp_memory4mul517h20a0afdd99175951E(i32 noundef %x) unnamed_addr #1 {
start:
  %_0 = mul i32 %x, 5
  ret i32 %_0
}

; vp_memory::xor7
; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define internal noundef i32 @_ZN9vp_memory4xor717hb410162fb4e0b432E(i32 noundef %x) unnamed_addr #1 {
start:
  %_0 = xor i32 %x, 7
  ret i32 %_0
}

; vp_memory::sub2
; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define internal noundef i32 @_ZN9vp_memory4sub217hddac916fe0922dfdE(i32 noundef %x) unnamed_addr #1 {
start:
  %_0 = add i32 %x, -2
  ret i32 %_0
}

; Function Attrs: nounwind
define noundef i32 @rust_gathered_call(i32 noundef %value, i32 noundef %indices, i32 noundef %mask, i32 noundef %n, i32 noundef %slot) unnamed_addr #2 {
start:
  %slot1 = and i32 %slot, 3
  %_10 = urem i32 %n, 5
  %_9 = icmp samesign ult i32 %slot1, %_10
  br i1 %_9, label %bb1, label %bb8

bb1:                                              ; preds = %start
  %0 = shl nuw nsw i32 1, %slot1
  %1 = and i32 %0, %mask
  %2 = icmp eq i32 %1, 0
  br i1 %2, label %bb8, label %bb3

bb8:                                              ; preds = %start, %bb1, %bb3
  %_0.sroa.0.0 = phi i32 [ %4, %bb3 ], [ 0, %bb1 ], [ 0, %start ]
  ret i32 %_0.sroa.0.0

bb3:                                              ; preds = %bb1
  %_17 = shl nuw nsw i32 %slot1, 3
  %_16 = lshr i32 %indices, %_17
  %_15 = and i32 %_16, 3
  %_14 = zext nneg i32 %_15 to i64
  %3 = getelementptr inbounds nuw ptr, ptr @_ZN9vp_memory9CALLBACKS17hd0af5bde95f6a55cE, i64 %_14
  %_13 = load ptr, ptr %3, align 8, !nonnull !2, !noundef !2
  %4 = tail call noundef i32 %_13(i32 noundef %value) #5
  br label %bb8
}

declare i32 @rust_eh_personality(...) unnamed_addr #3

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.start.p0(i64 immarg, ptr nocapture) #4

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.end.p0(i64 immarg, ptr nocapture) #4

attributes #0 = { nofree norecurse nosync nounwind memory(none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #1 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #2 = { nounwind "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #3 = { "target-cpu"="apple-m1" }
attributes #4 = { mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #5 = { nounwind }

!llvm.module.flags = !{!0}
!llvm.ident = !{!1}

!0 = !{i32 8, !"PIC Level", i32 2}
!1 = !{!"rustc version 1.90.0 (1159e78c4 2025-09-14)"}
!2 = !{}
