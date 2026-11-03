; ModuleID = 'vectors.70a33a5e022486ac-cgu.0'
source_filename = "vectors.70a33a5e022486ac-cgu.0"
target datalayout = "e-m:o-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx11.0.0"

; vectors::update
; Function Attrs: mustprogress nofree noinline norecurse nosync nounwind willreturn memory(argmem: readwrite)
define internal fastcc void @_ZN7vectors6update17haec13ffe4616a40eE(ptr noalias nocapture noundef nonnull align 4 dereferenceable(32) %values) unnamed_addr #0 {
start:
  %_6 = load i32, ptr %values, align 4, !noundef !2
  %_5 = mul i32 %_6, 3
  %0 = tail call i32 @llvm.fshl.i32(i32 %_5, i32 %_5, i32 7)
  store i32 %0, ptr %values, align 4
  %iter.sroa.0.0.ptr.1 = getelementptr inbounds nuw i8, ptr %values, i64 4
  %_6.1 = load i32, ptr %iter.sroa.0.0.ptr.1, align 4, !noundef !2
  %_5.1 = mul i32 %_6.1, 3
  %1 = tail call i32 @llvm.fshl.i32(i32 %_5.1, i32 %_5.1, i32 7)
  store i32 %1, ptr %iter.sroa.0.0.ptr.1, align 4
  %iter.sroa.0.0.ptr.2 = getelementptr inbounds nuw i8, ptr %values, i64 8
  %_6.2 = load i32, ptr %iter.sroa.0.0.ptr.2, align 4, !noundef !2
  %_5.2 = mul i32 %_6.2, 3
  %2 = tail call i32 @llvm.fshl.i32(i32 %_5.2, i32 %_5.2, i32 7)
  store i32 %2, ptr %iter.sroa.0.0.ptr.2, align 4
  %iter.sroa.0.0.ptr.3 = getelementptr inbounds nuw i8, ptr %values, i64 12
  %_6.3 = load i32, ptr %iter.sroa.0.0.ptr.3, align 4, !noundef !2
  %_5.3 = mul i32 %_6.3, 3
  %3 = tail call i32 @llvm.fshl.i32(i32 %_5.3, i32 %_5.3, i32 7)
  store i32 %3, ptr %iter.sroa.0.0.ptr.3, align 4
  %iter.sroa.0.0.ptr.4 = getelementptr inbounds nuw i8, ptr %values, i64 16
  %_6.4 = load i32, ptr %iter.sroa.0.0.ptr.4, align 4, !noundef !2
  %_5.4 = mul i32 %_6.4, 3
  %4 = tail call i32 @llvm.fshl.i32(i32 %_5.4, i32 %_5.4, i32 7)
  store i32 %4, ptr %iter.sroa.0.0.ptr.4, align 4
  %iter.sroa.0.0.ptr.5 = getelementptr inbounds nuw i8, ptr %values, i64 20
  %_6.5 = load i32, ptr %iter.sroa.0.0.ptr.5, align 4, !noundef !2
  %_5.5 = mul i32 %_6.5, 3
  %5 = tail call i32 @llvm.fshl.i32(i32 %_5.5, i32 %_5.5, i32 7)
  store i32 %5, ptr %iter.sroa.0.0.ptr.5, align 4
  %iter.sroa.0.0.ptr.6 = getelementptr inbounds nuw i8, ptr %values, i64 24
  %_6.6 = load i32, ptr %iter.sroa.0.0.ptr.6, align 4, !noundef !2
  %_5.6 = mul i32 %_6.6, 3
  %6 = tail call i32 @llvm.fshl.i32(i32 %_5.6, i32 %_5.6, i32 7)
  store i32 %6, ptr %iter.sroa.0.0.ptr.6, align 4
  %iter.sroa.0.0.ptr.7 = getelementptr inbounds nuw i8, ptr %values, i64 28
  %_6.7 = load i32, ptr %iter.sroa.0.0.ptr.7, align 4, !noundef !2
  %_5.7 = mul i32 %_6.7, 3
  %7 = tail call i32 @llvm.fshl.i32(i32 %_5.7, i32 %_5.7, i32 7)
  store i32 %7, ptr %iter.sroa.0.0.ptr.7, align 4
  ret void
}

; vectors::fold
; Function Attrs: mustprogress nofree noinline norecurse nosync nounwind willreturn memory(argmem: read)
define internal fastcc noundef i32 @_ZN7vectors4fold17hac6b80ce223b41aaE(ptr noalias nocapture noundef nonnull readonly align 4 dereferenceable(32) %values) unnamed_addr #1 {
start:
  %0 = load <8 x i32>, ptr %values, align 4
  %1 = tail call i32 @llvm.vector.reduce.add.v8i32(<8 x i32> %0)
  %_5.7 = mul i32 %1, 3
  ret i32 %_5.7
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef i32 @rust_vector_map(i32 noundef %a, i32 noundef %b, i32 noundef %c, i32 noundef %d, i32 noundef %index) unnamed_addr #2 {
start:
  %values = alloca [32 x i8], align 4
  call void @llvm.lifetime.start.p0(i64 32, ptr nonnull %values)
  store i32 %a, ptr %values, align 4
  %0 = getelementptr inbounds nuw i8, ptr %values, i64 4
  store i32 %b, ptr %0, align 4
  %1 = getelementptr inbounds nuw i8, ptr %values, i64 8
  store i32 %c, ptr %1, align 4
  %2 = getelementptr inbounds nuw i8, ptr %values, i64 12
  store i32 %d, ptr %2, align 4
  %3 = getelementptr inbounds nuw i8, ptr %values, i64 16
  store i32 %a, ptr %3, align 4
  %4 = getelementptr inbounds nuw i8, ptr %values, i64 20
  store i32 %b, ptr %4, align 4
  %5 = getelementptr inbounds nuw i8, ptr %values, i64 24
  store i32 %c, ptr %5, align 4
  %6 = getelementptr inbounds nuw i8, ptr %values, i64 28
  store i32 %d, ptr %6, align 4
; call vectors::update
  call fastcc void @_ZN7vectors6update17haec13ffe4616a40eE(ptr noalias noundef align 4 dereferenceable(32) %values) #6
  %_10 = and i32 %index, 7
  %_9 = zext nneg i32 %_10 to i64
  %7 = getelementptr inbounds nuw i32, ptr %values, i64 %_9
  %_0 = load i32, ptr %7, align 4, !noundef !2
  call void @llvm.lifetime.end.p0(i64 32, ptr nonnull %values)
  ret i32 %_0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(none)
define noundef i32 @rust_vector_sum(i32 noundef %a, i32 noundef %b, i32 noundef %c, i32 noundef %d) unnamed_addr #2 {
start:
  %_6 = alloca [32 x i8], align 4
  call void @llvm.lifetime.start.p0(i64 32, ptr nonnull %_6)
  store i32 %a, ptr %_6, align 4
  %0 = getelementptr inbounds nuw i8, ptr %_6, i64 4
  store i32 %b, ptr %0, align 4
  %1 = getelementptr inbounds nuw i8, ptr %_6, i64 8
  store i32 %c, ptr %1, align 4
  %2 = getelementptr inbounds nuw i8, ptr %_6, i64 12
  store i32 %d, ptr %2, align 4
  %3 = getelementptr inbounds nuw i8, ptr %_6, i64 16
  store i32 %a, ptr %3, align 4
  %4 = getelementptr inbounds nuw i8, ptr %_6, i64 20
  store i32 %b, ptr %4, align 4
  %5 = getelementptr inbounds nuw i8, ptr %_6, i64 24
  store i32 %c, ptr %5, align 4
  %6 = getelementptr inbounds nuw i8, ptr %_6, i64 28
  store i32 %d, ptr %6, align 4
; call vectors::fold
  %_0 = call fastcc noundef i32 @_ZN7vectors4fold17hac6b80ce223b41aaE(ptr noalias noundef readonly align 4 dereferenceable(32) %_6) #6
  call void @llvm.lifetime.end.p0(i64 32, ptr nonnull %_6)
  ret i32 %_0
}

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.start.p0(i64 immarg, ptr nocapture) #3

; Function Attrs: mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i32 @llvm.fshl.i32(i32, i32, i32) #4

; Function Attrs: mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite)
declare void @llvm.lifetime.end.p0(i64 immarg, ptr nocapture) #3

; Function Attrs: nocallback nofree nosync nounwind speculatable willreturn memory(none)
declare i32 @llvm.vector.reduce.add.v8i32(<8 x i32>) #5

attributes #0 = { mustprogress nofree noinline norecurse nosync nounwind willreturn memory(argmem: readwrite) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #1 = { mustprogress nofree noinline norecurse nosync nounwind willreturn memory(argmem: read) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #2 = { mustprogress nofree norecurse nosync nounwind willreturn memory(none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #3 = { mustprogress nocallback nofree nosync nounwind willreturn memory(argmem: readwrite) }
attributes #4 = { mustprogress nocallback nofree nosync nounwind speculatable willreturn memory(none) }
attributes #5 = { nocallback nofree nosync nounwind speculatable willreturn memory(none) }
attributes #6 = { nounwind }

!llvm.module.flags = !{!0}
!llvm.ident = !{!1}

!0 = !{i32 8, !"PIC Level", i32 2}
!1 = !{!"rustc version 1.90.0 (1159e78c4 2025-09-14)"}
!2 = !{}
