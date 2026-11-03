; ModuleID = 'languages/llvm/examples/guards.cpp'
source_filename = "languages/llvm/examples/guards.cpp"
target datalayout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"
target triple = "x86_64-unknown-linux-gnu"

@_ZZ4celljE5value = internal global i32 0, align 4
@_ZGVZ4celljE5value = internal global i64 0, align 8
@_ZL5calls = internal global i32 0, align 4
@_ZZ5innerjE5value = internal global i32 0, align 4
@_ZGVZ5innerjE5value = internal global i64 0, align 8
@_ZZ5outerjE5value = internal global i32 0, align 4
@_ZGVZ5outerjE5value = internal global i64 0, align 8

; Function Attrs: mustprogress noinline nounwind optnone uwtable
define dso_local noundef i32 @_Z4cellj(i32 noundef %0) #0 {
  %2 = alloca i32, align 4
  %3 = alloca i32, align 4
  store i32 %0, ptr %3, align 4
  %4 = load atomic i8, ptr @_ZGVZ4celljE5value acquire, align 8
  %5 = icmp eq i8 %4, 0
  br i1 %5, label %6, label %16, !prof !6

6:                                                ; preds = %1
  %7 = call i32 @__cxa_guard_acquire(ptr @_ZGVZ4celljE5value) #1
  %8 = icmp ne i32 %7, 0
  br i1 %8, label %9, label %16

9:                                                ; preds = %6
  %10 = load i32, ptr %3, align 4
  store i32 %10, ptr %2, align 4
  %11 = load i32, ptr @_ZL5calls, align 4
  %12 = add i32 %11, 1
  store i32 %12, ptr @_ZL5calls, align 4
  %13 = load i32, ptr %2, align 4
  %14 = mul i32 %13, 3
  %15 = add i32 %14, 7
  store i32 %15, ptr @_ZZ4celljE5value, align 4
  call void @__cxa_guard_release(ptr @_ZGVZ4celljE5value) #1
  br label %16

16:                                               ; preds = %9, %6, %1
  %17 = load i32, ptr @_ZZ4celljE5value, align 4
  ret i32 %17
}

; Function Attrs: nounwind
declare i32 @__cxa_guard_acquire(ptr) #1

; Function Attrs: nounwind
declare void @__cxa_guard_release(ptr) #1

; Function Attrs: mustprogress noinline nounwind optnone uwtable
define dso_local i64 @local_once(i32 noundef %0, i32 noundef %1) #0 {
  %3 = alloca i32, align 4
  %4 = alloca i32, align 4
  %5 = alloca i32, align 4
  store i32 %0, ptr %3, align 4
  store i32 %1, ptr %4, align 4
  %6 = load i32, ptr %3, align 4
  %7 = call noundef i32 @_Z4cellj(i32 noundef %6)
  store i32 %7, ptr %5, align 4
  %8 = load i32, ptr %5, align 4
  %9 = zext i32 %8 to i64
  %10 = shl i64 %9, 32
  %11 = load i32, ptr %4, align 4
  %12 = call noundef i32 @_Z4cellj(i32 noundef %11)
  %13 = zext i32 %12 to i64
  %14 = or i64 %10, %13
  ret i64 %14
}

; Function Attrs: mustprogress noinline nounwind optnone uwtable
define dso_local i32 @local_conditional(i32 noundef %0, i32 noundef %1, i32 noundef %2) #0 {
  %4 = alloca i32, align 4
  %5 = alloca i32, align 4
  %6 = alloca i32, align 4
  store i32 %0, ptr %4, align 4
  store i32 %1, ptr %5, align 4
  store i32 %2, ptr %6, align 4
  %7 = load i32, ptr %4, align 4
  %8 = and i32 %7, 1
  %9 = icmp ne i32 %8, 0
  br i1 %9, label %10, label %13

10:                                               ; preds = %3
  %11 = load i32, ptr %5, align 4
  %12 = call noundef i32 @_Z4cellj(i32 noundef %11)
  br label %13

13:                                               ; preds = %10, %3
  %14 = load i32, ptr %6, align 4
  %15 = call noundef i32 @_Z4cellj(i32 noundef %14)
  ret i32 %15
}

; Function Attrs: mustprogress noinline nounwind optnone uwtable
define dso_local i32 @local_counts(i32 noundef %0, i32 noundef %1) #0 {
  %3 = alloca i32, align 4
  %4 = alloca i32, align 4
  store i32 %0, ptr %3, align 4
  store i32 %1, ptr %4, align 4
  %5 = load i32, ptr %3, align 4
  %6 = call noundef i32 @_Z4cellj(i32 noundef %5)
  %7 = load i32, ptr %4, align 4
  %8 = call noundef i32 @_Z4cellj(i32 noundef %7)
  %9 = load i32, ptr @_ZL5calls, align 4
  ret i32 %9
}

; Function Attrs: mustprogress noinline nounwind optnone uwtable
define dso_local noundef i32 @_Z5innerj(i32 noundef %0) #0 {
  %2 = alloca i32, align 4
  %3 = alloca i32, align 4
  store i32 %0, ptr %3, align 4
  %4 = load atomic i8, ptr @_ZGVZ5innerjE5value acquire, align 8
  %5 = icmp eq i8 %4, 0
  br i1 %5, label %6, label %16, !prof !6

6:                                                ; preds = %1
  %7 = call i32 @__cxa_guard_acquire(ptr @_ZGVZ5innerjE5value) #1
  %8 = icmp ne i32 %7, 0
  br i1 %8, label %9, label %16

9:                                                ; preds = %6
  %10 = load i32, ptr %3, align 4
  store i32 %10, ptr %2, align 4
  %11 = load i32, ptr @_ZL5calls, align 4
  %12 = add i32 %11, 1
  store i32 %12, ptr @_ZL5calls, align 4
  %13 = load i32, ptr %2, align 4
  %14 = mul i32 %13, 3
  %15 = add i32 %14, 7
  store i32 %15, ptr @_ZZ5innerjE5value, align 4
  call void @__cxa_guard_release(ptr @_ZGVZ5innerjE5value) #1
  br label %16

16:                                               ; preds = %9, %6, %1
  %17 = load i32, ptr @_ZZ5innerjE5value, align 4
  ret i32 %17
}

; Function Attrs: mustprogress noinline nounwind optnone uwtable
define dso_local noundef i32 @_Z5outerj(i32 noundef %0) #0 {
  %2 = alloca i32, align 4
  store i32 %0, ptr %2, align 4
  %3 = load atomic i8, ptr @_ZGVZ5outerjE5value acquire, align 8
  %4 = icmp eq i8 %3, 0
  br i1 %4, label %5, label %12, !prof !6

5:                                                ; preds = %1
  %6 = call i32 @__cxa_guard_acquire(ptr @_ZGVZ5outerjE5value) #1
  %7 = icmp ne i32 %6, 0
  br i1 %7, label %8, label %12

8:                                                ; preds = %5
  %9 = load i32, ptr %2, align 4
  %10 = call noundef i32 @_Z5innerj(i32 noundef %9)
  %11 = add i32 %10, 11
  store i32 %11, ptr @_ZZ5outerjE5value, align 4
  call void @__cxa_guard_release(ptr @_ZGVZ5outerjE5value) #1
  br label %12

12:                                               ; preds = %8, %5, %1
  %13 = load i32, ptr @_ZZ5outerjE5value, align 4
  ret i32 %13
}

; Function Attrs: mustprogress noinline nounwind optnone uwtable
define dso_local i64 @local_nested(i32 noundef %0, i32 noundef %1) #0 {
  %3 = alloca i32, align 4
  %4 = alloca i32, align 4
  %5 = alloca i32, align 4
  store i32 %0, ptr %3, align 4
  store i32 %1, ptr %4, align 4
  %6 = load i32, ptr %3, align 4
  %7 = call noundef i32 @_Z5outerj(i32 noundef %6)
  store i32 %7, ptr %5, align 4
  %8 = load i32, ptr %5, align 4
  %9 = zext i32 %8 to i64
  %10 = shl i64 %9, 32
  %11 = load i32, ptr %4, align 4
  %12 = call noundef i32 @_Z5outerj(i32 noundef %11)
  %13 = zext i32 %12 to i64
  %14 = or i64 %10, %13
  ret i64 %14
}

attributes #0 = { mustprogress noinline nounwind optnone uwtable "frame-pointer"="all" "min-legal-vector-width"="0" "no-trapping-math"="true" "stack-protector-buffer-size"="8" "target-cpu"="x86-64" "target-features"="+cmov,+cx8,+fxsr,+mmx,+sse,+sse2,+x87" "tune-cpu"="generic" }
attributes #1 = { nounwind }

!llvm.module.flags = !{!0, !1, !2, !3, !4}
!llvm.ident = !{!5}

!0 = !{i32 1, !"wchar_size", i32 4}
!1 = !{i32 8, !"PIC Level", i32 2}
!2 = !{i32 7, !"PIE Level", i32 2}
!3 = !{i32 7, !"uwtable", i32 2}
!4 = !{i32 7, !"frame-pointer", i32 2}
!5 = !{!"Apple clang version 17.0.0 (clang-1700.6.4.2)"}
!6 = !{!"branch_weights", i32 1, i32 1048575}
