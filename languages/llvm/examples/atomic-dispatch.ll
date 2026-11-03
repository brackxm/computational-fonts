; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0
; Pointer atomics retain opaque code identities for finite indirect dispatch.
@slot = global ptr @add3
define internal i32 @add3(i32 %x) { %r = add i32 %x, 3
  ret i32 %r }
define internal i32 @mul5(i32 %x) { %r = mul i32 %x, 5
  ret i32 %r }
define i32 @atomic_dispatch(i1 %which, i32 %x) {
  store atomic ptr @add3, ptr @slot release, align 8
  %new = select i1 %which, ptr @mul5, ptr @add3
  %old = atomicrmw xchg ptr @slot, ptr %new seq_cst, align 8
  %now = load atomic ptr, ptr @slot acquire, align 8
  %a = call i32 %old(i32 %x)
  %b = call i32 %now(i32 %x)
  %r = xor i32 %a, %b
  ret i32 %r
}
