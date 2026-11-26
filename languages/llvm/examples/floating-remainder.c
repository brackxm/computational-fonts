// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

// Compile with -fno-math-errno to emit frem.
unsigned floating_remainder(unsigned a, unsigned b) {
    float left = __builtin_bit_cast(float, a);
    float right = __builtin_bit_cast(float, b);
    return __builtin_bit_cast(unsigned, __builtin_fmodf(left, right));
}
