; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; ODR aliases share the underlying storage and code identities.
@value = weak_odr global i32 7
@cell = linkonce_odr alias i32, ptr @value
@callback = weak_odr alias i32(i32), ptr @increment
@table = linkonce_odr constant [2 x ptr] [ptr @callback, ptr @increment]
define linkonce_odr i32 @increment(i32 %x) {
  %old = load i32, ptr @cell
  %r = add i32 %old, %x
  store i32 %r, ptr @value
  ret i32 %r
}
define i32 @odr_twice(i32 %x, i1 %which) {
  store i32 7, ptr @value
  %index = zext i1 %which to i64
  %p = getelementptr [2 x ptr], ptr @table, i64 0, i64 %index
  %fn = load ptr, ptr %p
  %a = call i32 %fn(i32 %x)
  %b = call i32 @callback(i32 %a)
  ret i32 %b
}
