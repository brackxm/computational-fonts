// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

// Build with -fno-math-errno so Clang emits llvm.sqrt.f32.
unsigned floating_sqrt(unsigned bits) {
    float input = __builtin_bit_cast(float, bits);
    return __builtin_bit_cast(unsigned, __builtin_sqrtf(input));
}
