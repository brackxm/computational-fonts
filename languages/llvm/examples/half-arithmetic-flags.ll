; Copyright 2026 Michael Brackx
; SPDX-License-Identifier: Apache-2.0

define half @half_arithmetic_flags(half %left, half %right, i3 %operation) {
entry:
  switch i3 %operation, label %remainder [
    i3 0, label %negate
    i3 1, label %add
    i3 2, label %subtract
    i3 3, label %multiply
    i3 4, label %divide
  ]

negate:
  %negated = fneg nnan ninf nsz half %left
  ret half %negated

add:
  %sum = fadd nnan ninf nsz half %left, %right
  ret half %sum

subtract:
  %difference = fsub nnan ninf nsz half %left, %right
  ret half %difference

multiply:
  %product = fmul nnan ninf nsz half %left, %right
  ret half %product

divide:
  %quotient = fdiv nnan ninf nsz half %left, %right
  ret half %quotient

remainder:
  %rest = frem nnan ninf nsz half %left, %right
  ret half %rest
}
