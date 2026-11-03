; ModuleID = 'atomics.afd9dcf2ff614aa5-cgu.0'
source_filename = "atomics.afd9dcf2ff614aa5-cgu.0"
target datalayout = "e-m:o-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-n32:64-S128-Fn32"
target triple = "arm64-apple-macosx11.0.0"

@_ZN7atomics5STATE17heb8e94d9075cbcedE = internal global [4 x i8] zeroinitializer, align 4

; Function Attrs: mustprogress nofree norecurse nounwind willreturn
define noundef i64 @rust_atomic_sequence(i32 noundef %a, i32 noundef %b, i32 noundef %mask) unnamed_addr #0 {
start:
  store atomic i32 %a, ptr @_ZN7atomics5STATE17heb8e94d9075cbcedE monotonic, align 4
  %0 = atomicrmw add ptr @_ZN7atomics5STATE17heb8e94d9075cbcedE, i32 %b acq_rel, align 4
  %1 = atomicrmw xor ptr @_ZN7atomics5STATE17heb8e94d9075cbcedE, i32 %mask release, align 4
  fence seq_cst
  %2 = load atomic i32, ptr @_ZN7atomics5STATE17heb8e94d9075cbcedE acquire, align 4
  %_9 = zext i32 %2 to i64
  %_8 = shl nuw i64 %_9, 32
  %_11 = zext i32 %0 to i64
  %_0 = or disjoint i64 %_8, %_11
  ret i64 %_0
}

; Function Attrs: mustprogress nofree norecurse nounwind willreturn memory(readwrite, argmem: none, inaccessiblemem: none)
define noundef i64 @rust_atomic_compare(i32 noundef %a, i32 noundef %probe, i32 noundef %desired) unnamed_addr #1 {
start:
  store atomic i32 %a, ptr @_ZN7atomics5STATE17heb8e94d9075cbcedE monotonic, align 4
  %0 = cmpxchg ptr @_ZN7atomics5STATE17heb8e94d9075cbcedE, i32 %probe, i32 %desired acq_rel acquire, align 4
  %1 = extractvalue { i32, i1 } %0, 1
  %2 = extractvalue { i32, i1 } %0, 0
  %. = select i1 %1, i32 -2147483648, i32 0
  %3 = load atomic i32, ptr @_ZN7atomics5STATE17heb8e94d9075cbcedE seq_cst, align 4
  %_12 = zext i32 %3 to i64
  %_11 = shl nuw i64 %_12, 32
  %_15 = xor i32 %., %2
  %_14 = zext i32 %_15 to i64
  %_0 = or disjoint i64 %_11, %_14
  ret i64 %_0
}

; Function Attrs: nofree norecurse nounwind memory(readwrite, argmem: none, inaccessiblemem: none)
define noundef i32 @rust_atomic_retry(i32 noundef %a, i32 noundef %increment) unnamed_addr #2 {
start:
  store atomic i32 %a, ptr @_ZN7atomics5STATE17heb8e94d9075cbcedE monotonic, align 4
  %0 = load atomic i32, ptr @_ZN7atomics5STATE17heb8e94d9075cbcedE monotonic, align 4
  br label %bb1

bb1:                                              ; preds = %bb1, %start
  %current.sroa.0.0 = phi i32 [ %0, %start ], [ %3, %bb1 ]
  %_7 = add i32 %current.sroa.0.0, %increment
  %1 = cmpxchg weak ptr @_ZN7atomics5STATE17heb8e94d9075cbcedE, i32 %current.sroa.0.0, i32 %_7 acq_rel acquire, align 4
  %2 = extractvalue { i32, i1 } %1, 1
  %3 = extractvalue { i32, i1 } %1, 0
  br i1 %2, label %bb4, label %bb1

bb4:                                              ; preds = %bb1
  %4 = load atomic i32, ptr @_ZN7atomics5STATE17heb8e94d9075cbcedE seq_cst, align 4
  ret i32 %4
}

attributes #0 = { mustprogress nofree norecurse nounwind willreturn "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #1 = { mustprogress nofree norecurse nounwind willreturn memory(readwrite, argmem: none, inaccessiblemem: none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }
attributes #2 = { nofree norecurse nounwind memory(readwrite, argmem: none, inaccessiblemem: none) "frame-pointer"="non-leaf" "probe-stack"="inline-asm" "target-cpu"="apple-m1" }

!llvm.module.flags = !{!0}
!llvm.ident = !{!1}

!0 = !{i32 8, !"PIC Level", i32 2}
!1 = !{!"rustc version 1.90.0 (1159e78c4 2025-09-14)"}
