; ModuleID = 'languages/llvm/examples/templates.cpp'
source_filename = "languages/llvm/examples/templates.cpp"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

$initialized = comdat any

$_Z6chooseIjET_S0_S0_ = comdat any

$_Z4stepIjET_S0_ = comdat any

$_Z4bumpILj3EEjj = comdat any

$_Z4bumpILj9EEjj = comdat any

$table = comdat any

$callbacks = comdat any

$counter = comdat any

@table = linkonce_odr dso_local global [4 x i32] [i32 7, i32 11, i32 13, i32 17], comdat, align 16
@initialized = linkonce_odr dso_local global i32 0, comdat, align 4
@_ZGV11initialized = linkonce_odr dso_local global i64 0, comdat($initialized), align 8
@callbacks = linkonce_odr dso_local global [2 x ptr] [ptr @_Z4bumpILj3EEjj, ptr @_Z4bumpILj9EEjj], comdat, align 16
@counter = linkonce_odr dso_local global i32 3, comdat, align 4
@llvm.global_ctors = appending global [1 x { i32, ptr, ptr }] [{ i32, ptr, ptr } { i32 65535, ptr @__cxx_global_var_init, ptr @initialized }]
@llvm.used = appending global [1 x ptr] [ptr @initialized], section "llvm.metadata"

; Function Attrs: mustprogress noinline nounwind optnone uwtable
define dso_local noundef i32 @_Z4seedv() #0 {
  %1 = load i32, ptr getelementptr inbounds ([4 x i32], ptr @table, i64 0, i64 2), align 8
  %2 = add i32 %1, 4
  ret i32 %2
}

; Function Attrs: noinline nounwind uwtable
define internal void @__cxx_global_var_init() #1 section ".text.startup" comdat($initialized) {
  %1 = load atomic i8, ptr @_ZGV11initialized acquire, align 8
  %2 = icmp eq i8 %1, 0
  br i1 %2, label %3, label %8

3:                                                ; preds = %0
  %4 = call i32 @__cxa_guard_acquire(ptr @_ZGV11initialized) #2
  %5 = icmp ne i32 %4, 0
  br i1 %5, label %6, label %8

6:                                                ; preds = %3
  %7 = call noundef i32 @_Z4seedv()
  store i32 %7, ptr @initialized, align 4
  call void @__cxa_guard_release(ptr @_ZGV11initialized) #2
  br label %8

8:                                                ; preds = %6, %3, %0
  ret void
}

; Function Attrs: nounwind
declare i32 @__cxa_guard_acquire(ptr) #2

; Function Attrs: nounwind
declare void @__cxa_guard_release(ptr) #2

; Function Attrs: mustprogress noinline nounwind optnone uwtable
define dso_local i32 @template_max(i32 noundef %0, i32 noundef %1) #0 {
  %3 = alloca i32, align 4
  %4 = alloca i32, align 4
  store i32 %0, ptr %3, align 4
  store i32 %1, ptr %4, align 4
  %5 = load i32, ptr %3, align 4
  %6 = load i32, ptr %4, align 4
  %7 = call noundef i32 @_Z6chooseIjET_S0_S0_(i32 noundef %5, i32 noundef %6)
  %8 = load i32, ptr %3, align 4
  %9 = load i32, ptr %4, align 4
  %10 = xor i32 %8, %9
  %11 = and i32 %10, 3
  %12 = zext i32 %11 to i64
  %13 = getelementptr inbounds [4 x i32], ptr @table, i64 0, i64 %12
  %14 = load i32, ptr %13, align 4
  %15 = add i32 %7, %14
  ret i32 %15
}

; Function Attrs: mustprogress noinline nounwind optnone uwtable
define linkonce_odr dso_local noundef i32 @_Z6chooseIjET_S0_S0_(i32 noundef %0, i32 noundef %1) #0 comdat {
  %3 = alloca i32, align 4
  %4 = alloca i32, align 4
  store i32 %0, ptr %3, align 4
  store i32 %1, ptr %4, align 4
  %5 = load i32, ptr %3, align 4
  %6 = load i32, ptr %4, align 4
  %7 = icmp ugt i32 %5, %6
  br i1 %7, label %8, label %10

8:                                                ; preds = %2
  %9 = load i32, ptr %3, align 4
  br label %12

10:                                               ; preds = %2
  %11 = load i32, ptr %4, align 4
  br label %12

12:                                               ; preds = %10, %8
  %13 = phi i32 [ %9, %8 ], [ %11, %10 ]
  ret i32 %13
}

; Function Attrs: mustprogress noinline nounwind optnone uwtable
define dso_local i32 @initialized_value(i32 noundef %0) #0 {
  %2 = alloca i32, align 4
  store i32 %0, ptr %2, align 4
  %3 = load i32, ptr @initialized, align 4
  %4 = load i32, ptr %2, align 4
  %5 = add i32 %3, %4
  ret i32 %5
}

; Function Attrs: mustprogress noinline nounwind optnone uwtable
define dso_local i32 @template_dispatch(i32 noundef %0, i32 noundef %1) #0 {
  %3 = alloca i32, align 4
  %4 = alloca i32, align 4
  store i32 %0, ptr %3, align 4
  store i32 %1, ptr %4, align 4
  %5 = load i32, ptr %3, align 4
  %6 = and i32 %5, 1
  %7 = zext i32 %6 to i64
  %8 = getelementptr inbounds [2 x ptr], ptr @callbacks, i64 0, i64 %7
  %9 = load ptr, ptr %8, align 8
  %10 = load i32, ptr %4, align 4
  %11 = call noundef i32 %9(i32 noundef %10)
  ret i32 %11
}

; Function Attrs: mustprogress noinline nounwind optnone uwtable
define dso_local i32 @template_state(i32 noundef %0) #0 {
  %2 = alloca i32, align 4
  %3 = alloca i32, align 4
  store i32 %0, ptr %2, align 4
  store i32 3, ptr @counter, align 4
  %4 = load i32, ptr %2, align 4
  %5 = call noundef i32 @_Z4stepIjET_S0_(i32 noundef %4)
  store i32 %5, ptr %3, align 4
  %6 = load i32, ptr %3, align 4
  %7 = call noundef i32 @_Z4stepIjET_S0_(i32 noundef %6)
  ret i32 %7
}

; Function Attrs: mustprogress noinline nounwind optnone uwtable
define linkonce_odr dso_local noundef i32 @_Z4stepIjET_S0_(i32 noundef %0) #0 comdat {
  %2 = alloca i32, align 4
  store i32 %0, ptr %2, align 4
  %3 = load i32, ptr %2, align 4
  %4 = load i32, ptr @counter, align 4
  %5 = add i32 %4, %3
  store i32 %5, ptr @counter, align 4
  %6 = load i32, ptr @counter, align 4
  ret i32 %6
}

; Function Attrs: mustprogress noinline nounwind optnone uwtable
define linkonce_odr dso_local noundef i32 @_Z4bumpILj3EEjj(i32 noundef %0) #0 comdat {
  %2 = alloca i32, align 4
  store i32 %0, ptr %2, align 4
  %3 = load i32, ptr %2, align 4
  %4 = add i32 %3, 3
  ret i32 %4
}

; Function Attrs: mustprogress noinline nounwind optnone uwtable
define linkonce_odr dso_local noundef i32 @_Z4bumpILj9EEjj(i32 noundef %0) #0 comdat {
  %2 = alloca i32, align 4
  store i32 %0, ptr %2, align 4
  %3 = load i32, ptr %2, align 4
  %4 = add i32 %3, 9
  ret i32 %4
}

attributes #0 = { mustprogress noinline nounwind optnone uwtable "frame-pointer"="all" "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { noinline nounwind uwtable "frame-pointer"="all" "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #2 = { nounwind }

!llvm.module.flags = !{!0, !1, !2, !3, !4}
!llvm.ident = !{!5}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{i32 7, !"frame-pointer", i32 2}
!5 = !{!"Apple clang version 17.0.0 (clang-1700.6.4.2)"}
