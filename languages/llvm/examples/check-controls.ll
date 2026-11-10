; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Enable optional checks; choose LLVM's default true widenable condition.
declare i1 @llvm.allow.runtime.check(metadata)
declare i1 @llvm.allow.ubsan.check(i8 immarg)
declare i1 @llvm.experimental.widenable.condition()
declare void @llvm.ubsantrap(i8 immarg)

define i32 @check_control_flags(i32 %x) {
  %a = call i1 @llvm.allow.runtime.check(metadata !"bounds")
  %b = call i1 @llvm.allow.ubsan.check(i8 5)
  %c = call i1 @llvm.experimental.widenable.condition()
  %az = zext i1 %a to i32
  %bz = zext i1 %b to i32
  %cz = zext i1 %c to i32
  %bs = shl i32 %bz, 1
  %cs = shl i32 %cz, 2
  %ab = or i32 %az, %bs
  %flags = or i32 %ab, %cs
  %r = xor i32 %x, %flags
  ret i32 %r
}

define i32 @allowed_ubsan_shift(i32 %x, i32 %shift) {
  %allow = call i1 @llvm.allow.ubsan.check(i8 20)
  %bad = icmp uge i32 %shift, 32
  %stop = and i1 %allow, %bad
  br i1 %stop, label %fail, label %done
fail:
  call void @llvm.ubsantrap(i8 20)
  unreachable
done:
  %r = shl i32 %x, %shift
  ret i32 %r
}

define i32 @widenable_sum(i32 %x, i32 %y) {
  %fast = call i1 @llvm.experimental.widenable.condition()
  br i1 %fast, label %direct, label %split
direct:
  %r = add i32 %x, %y
  ret i32 %r
split:
  %bits = xor i32 %x, %y
  %carry = and i32 %x, %y
  %shifted = shl i32 %carry, 1
  %s = add i32 %bits, %shifted
  ret i32 %s
}
