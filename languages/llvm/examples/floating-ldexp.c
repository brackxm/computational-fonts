// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

// Compile with -fno-math-errno to emit llvm.ldexp.
unsigned floating_ldexp(unsigned bits, int exponent) {
    float value = __builtin_bit_cast(float, bits);
    return __builtin_bit_cast(unsigned, __builtin_ldexpf(value, exponent));
}
