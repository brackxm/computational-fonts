; ModuleID = 'contracts.aece8d6ab692cd76-cgu.0'
source_filename = "contracts.aece8d6ab692cd76-cgu.0"
target datalayout = "e-m:o-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx11.0.0"

@_ZN9contracts5FLAGS17h4d99ebcb6685edf9E = internal unnamed_addr constant [4 x i8] c"\01\00\01\01", align 1
@_ZN9contracts5FIRST17h57f03059cfa2308cE = internal constant [4 x i8] c"\0D\00\00\00", align 4
@_ZN9contracts6SECOND17h7ef1f79235cd9594E = internal constant [4 x i8] c"\1D\00\00\00", align 4
@_ZN9contracts8POINTERS17h34ead5ee7eb4c031E = internal unnamed_addr constant <{ ptr, ptr }> <{ ptr @_ZN9contracts5FIRST17h57f03059cfa2308cE, ptr @_ZN9contracts6SECOND17h7ef1f79235cd9594E }>, align 8

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(read, argmem: none, inaccessiblemem: none)
define noundef i32 @rust_bool_lookup(i32 noundef %index, i32 noundef %value) unnamed_addr #0 {
start:
  %_9 = and i32 %index, 3
  %_8 = zext nneg i32 %_9 to i64
  %_0.i1 = getelementptr inbounds nuw i8, ptr @_ZN9contracts5FLAGS17h4d99ebcb6685edf9E, i64 %_8
  %0 = load i8, ptr %_0.i1, align 1, !range !2, !noundef !3
  %_0.i2 = trunc nuw i8 %0 to i1
  %_0.i = add i32 %value, 7
  %1 = xor i32 %value, 11
  %_0.sroa.0.0 = select i1 %_0.i2, i32 %_0.i, i32 %1
  ret i32 %_0.sroa.0.0
}

; Function Attrs: mustprogress nofree norecurse nosync nounwind willreturn memory(read, inaccessiblemem: none)
define noundef i32 @rust_reference_lookup(i32 noundef %index, i32 noundef %value) unnamed_addr #1 {
start:
  %_9 = and i32 %index, 1
  %_8 = zext nneg i32 %_9 to i64
  %_0.i1 = getelementptr inbounds nuw ptr, ptr @_ZN9contracts8POINTERS17h34ead5ee7eb4c031E, i64 %_8
  %_0.i2 = load ptr, ptr %_0.i1, align 8, !nonnull !3, !align !4, !noundef !3
  %_10 = load i32, ptr %_0.i2, align 4, !noundef !3
  %_0.i = add i32 %_10, %value
  ret i32 %_0.i
}

attributes #0 = { mustprogress nofree norecurse nosync nounwind willreturn memory(read, argmem: none, inaccessiblemem: none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #1 = { mustprogress nofree norecurse nosync nounwind willreturn memory(read, inaccessiblemem: none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }

!llvm.module.flags = !{!0}
!llvm.ident = !{!1}

!0 = !{i32 8, !"PIC Level", i32 2}
!1 = !{!"rustc version 1.90.0 (1159e78c4 2025-09-14)"}
!2 = !{i8 0, i8 2}
!3 = !{}
!4 = !{i64 4}
