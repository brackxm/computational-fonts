; ModuleID = 'library_pointers.ab03a1ae5ee42ecc-cgu.0'
source_filename = "library_pointers.ab03a1ae5ee42ecc-cgu.0"
target datalayout = "e-m:o-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx11.0.0"

@_ZN16library_pointers6COPIES17h78db90692456b0d0E = internal unnamed_addr constant <{ ptr, ptr }> <{ ptr @memcpy, ptr @memmove }>, align 8
@_ZN16library_pointers11COMPARISONS17hb4367371c67cf6a6E = internal unnamed_addr constant <{ ptr, ptr }> <{ ptr @memcmp, ptr @bcmp }>, align 8
@_ZN16library_pointers7LENGTHS17h23cf171b71105867E = internal unnamed_addr constant <{ ptr, ptr }> <{ ptr @strlen, ptr @_ZN16library_pointers13custom_length17hf8552290bc796af1E }>, align 8
@_ZN16library_pointers5FILLS17h957b411b4671a334E = internal unnamed_addr constant <{ ptr, ptr }> <{ ptr @memset, ptr @_ZN16library_pointers11custom_fill17h50960eaa82065c03E }>, align 8

; library_pointers::custom_length
; Function Attrs: mustprogress nofree noinline norecurse nosync nounwind willreturn memory(argmem: read)
define internal noundef range(i64 0, 100) i64 @_ZN16library_pointers13custom_length17hf8552290bc796af1E(ptr nocapture noundef readonly %p) unnamed_addr #0 {
start:
  %_2 = load i8, ptr %p, align 1, !noundef !2
  %0 = icmp eq i8 %_2, 0
  %. = select i1 %0, i64 0, i64 99
  ret i64 %.
}

; library_pointers::custom_fill
; Function Attrs: mustprogress nofree noinline norecurse nosync nounwind willreturn memory(argmem: write)
define internal noundef ptr @_ZN16library_pointers11custom_fill17h50960eaa82065c03E(ptr noundef returned writeonly %p, i32 noundef %byte, i64 noundef %n) unnamed_addr #1 {
start:
  %0 = trunc i32 %byte to i8
  %1 = xor i8 %0, 85
  tail call void @llvm.memset.p0.i64(ptr noundef align 1 %p, i8 noundef %1, i64 noundef %n, i1 false) #10
  ret ptr %p
}

; library_pointers::choose_copy
; Function Attrs: mustprogress nofree noinline norecurse nosync nounwind willreturn memory(none)
define internal fastcc noundef nonnull ptr @_ZN16library_pointers11choose_copy17hb88e19861a9f5866E(i32 noundef %which) unnamed_addr #2 {
start:
  %_4 = and i32 %which, 1
  %_3 = zext nneg i32 %_4 to i64
  %0 = getelementptr inbounds nuw ptr, ptr @_ZN16library_pointers6COPIES17h78db90692456b0d0E, i64 %_3
  %_0 = load ptr, ptr %0, align 8, !nonnull !2, !noundef !2
  ret ptr %_0
}

; Function Attrs: nounwind
define noundef i64 @rust_library_copy(i32 noundef %which, i64 noundef %0, i32 noundef %n) unnamed_addr #3 personality ptr @rust_eh_personality {
start:
  %out = alloca [8 x i8], align 8
  %value = alloca [8 x i8], align 8
  store i64 %0, ptr %value, align 8
  call void @llvm.lifetime.start.p0(i64 8, ptr nonnull %out)
  store i64 0, ptr %out, align 8
  %_8 = and i32 %which, 2
  %1 = icmp eq i32 %_8, 0
  br i1 %1, label %bb3, label %bb2

bb3:                                              ; preds = %start
; call library_pointers::choose_copy
  %2 = tail call fastcc noundef nonnull ptr @_ZN16library_pointers11choose_copy17hb88e19861a9f5866E(i32 noundef %which) #10
  br label %bb4

bb4:                                              ; preds = %bb2, %bb3
  %callback.sroa.0.0 = phi ptr [ %2, %bb3 ], [ %4, %bb2 ]
  %_0.sroa.0.0.sroa.speculated.i = tail call noundef range(i32 0, 9) i32 @llvm.umin.i32(i32 %n, i32 8)
  %_18 = zext nneg i32 %_0.sroa.0.0.sroa.speculated.i to i64
  %_12 = call noundef ptr %callback.sroa.0.0(ptr noundef nonnull %out, ptr noundef nonnull %value, i64 noundef %_18) #10
  %_0 = load i64, ptr %out, align 8, !noundef !2
  call void @llvm.lifetime.end.p0(i64 8, ptr nonnull %out)
  ret i64 %_0

bb2:                                              ; preds = %start
  %_10 = and i32 %which, 1
  %_9 = zext nneg i32 %_10 to i64
  %3 = getelementptr inbounds nuw ptr, ptr @_ZN16library_pointers6COPIES17h78db90692456b0d0E, i64 %_9
  %4 = load ptr, ptr %3, align 8, !nonnull !2, !noundef !2
  br label %bb4
}

; Function Attrs: nounwind
define noundef range(i32 0, 2) i32 @rust_library_equal(i32 noundef %which, i64 noundef %0, i64 noundef %1, i32 noundef %n) unnamed_addr #3 personality ptr @rust_eh_personality {
start:
  %b = alloca [8 x i8], align 8
  %a = alloca [8 x i8], align 8
  store i64 %0, ptr %a, align 8
  store i64 %1, ptr %b, align 8
  %_10 = and i32 %which, 1
  %_9 = zext nneg i32 %_10 to i64
  %2 = getelementptr inbounds nuw ptr, ptr @_ZN16library_pointers11COMPARISONS17hb4367371c67cf6a6E, i64 %_9
  %_7 = load ptr, ptr %2, align 8, !nonnull !2, !noundef !2
  %_0.sroa.0.0.sroa.speculated.i = tail call noundef range(i32 0, 9) i32 @llvm.umin.i32(i32 %n, i32 8)
  %_16 = zext nneg i32 %_0.sroa.0.0.sroa.speculated.i to i64
  %_6 = call noundef i32 %_7(ptr noundef nonnull %a, ptr noundef nonnull %b, i64 noundef %_16) #10
  %_5 = icmp eq i32 %_6, 0
  %_0 = zext i1 %_5 to i32
  ret i32 %_0
}

; Function Attrs: nounwind
define noundef i64 @rust_library_length(i32 noundef %which, i64 noundef %value) unnamed_addr #3 {
start:
  %value1 = alloca [8 x i8], align 8
  call void @llvm.lifetime.start.p0(i64 8, ptr nonnull %value1)
  %0 = and i64 %value, 72057594037927935
  store i64 %0, ptr %value1, align 8
  %_8 = and i32 %which, 1
  %_7 = zext nneg i32 %_8 to i64
  %1 = getelementptr inbounds nuw ptr, ptr @_ZN16library_pointers7LENGTHS17h23cf171b71105867E, i64 %_7
  %_5 = load ptr, ptr %1, align 8, !nonnull !2, !noundef !2
  %_4 = call noundef i64 %_5(ptr noundef nonnull %value1) #10
  call void @llvm.lifetime.end.p0(i64 8, ptr nonnull %value1)
  ret i64 %_4
}

; Function Attrs: nounwind
define noundef i64 @rust_library_fill(i32 noundef %which, i64 noundef %0, i32 noundef %byte, i32 noundef %n) unnamed_addr #3 personality ptr @rust_eh_personality {
start:
  %value = alloca [8 x i8], align 8
  store i64 %0, ptr %value, align 8
  %_9 = and i32 %which, 1
  %_8 = zext nneg i32 %_9 to i64
  %1 = getelementptr inbounds nuw ptr, ptr @_ZN16library_pointers5FILLS17h957b411b4671a334E, i64 %_8
  %_6 = load ptr, ptr %1, align 8, !nonnull !2, !noundef !2
  %_0.sroa.0.0.sroa.speculated.i = tail call noundef range(i32 0, 9) i32 @llvm.umin.i32(i32 %n, i32 8)
  %_14 = zext nneg i32 %_0.sroa.0.0.sroa.speculated.i to i64
  %_5 = call noundef ptr %_6(ptr noundef nonnull %value, i32 noundef %byte, i64 noundef %_14) #10
  %_0 = load i64, ptr %value, align 8, !noundef !2
  ret i64 %_0
}

declare i32 @rust_eh_personality(...) unnamed_addr #4

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.end.p0(i64 immarg, ptr nocapture) #5

; Function Attrs: mustprogress nofree nounwind willreturn memory(argmem: readwrite)
declare noundef ptr @memset(ptr noundef writeonly, i32 noundef, i64 noundef) unnamed_addr #6

; Function Attrs: mustprogress nofree nounwind willreturn memory(argmem: readwrite)
declare noundef ptr @memcpy(ptr noalias noundef returned writeonly, ptr noalias nocapture noundef readonly, i64 noundef) unnamed_addr #6

; Function Attrs: mustprogress nofree nounwind willreturn memory(argmem: readwrite)
declare noundef ptr @memmove(ptr noundef returned writeonly, ptr nocapture noundef readonly, i64 noundef) unnamed_addr #6

; Function Attrs: mustprogress nofree nounwind willreturn memory(argmem: read)
declare noundef i32 @memcmp(ptr nocapture noundef, ptr nocapture noundef, i64 noundef) unnamed_addr #7

; Function Attrs: nounwind
declare noundef i32 @bcmp(ptr noundef, ptr noundef, i64 noundef) unnamed_addr #3

; Function Attrs: mustprogress nofree nounwind willreturn memory(argmem: read)
declare noundef i64 @strlen(ptr nocapture noundef) unnamed_addr #7

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.start.p0(i64 immarg, ptr nocapture) #5

; Function Attrs: nocallback nofree nounwind willreturn memory(argmem: write)
declare void @llvm.memset.p0.i64(ptr nocapture writeonly, i8, i64, i1 immarg) #8

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i32 @llvm.umin.i32(i32, i32) #9

attributes #0 = { mustprogress nofree noinline norecurse nosync nounwind willreturn memory(argmem: read) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #1 = { mustprogress nofree noinline norecurse nosync nounwind willreturn memory(argmem: write) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #2 = { mustprogress nofree noinline norecurse nosync nounwind willreturn memory(none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #3 = { nounwind "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #4 = { "target-cpu"="apple-m1" }
attributes #5 = { mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #6 = { mustprogress nofree nounwind willreturn memory(argmem: readwrite) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #7 = { mustprogress nofree nounwind willreturn memory(argmem: read) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #8 = { nocallback nofree nounwind willreturn memory(argmem: write) }
attributes #9 = { nocallback nofree nosync nounwind speculatable willreturn memory(none) }
attributes #10 = { nounwind }

!llvm.module.flags = !{!0}
!llvm.ident = !{!1}

!0 = !{i32 8, !"PIC Level", i32 2}
!1 = !{!"rustc version 1.90.0 (1159e78c4 2025-09-14)"}
!2 = !{}
