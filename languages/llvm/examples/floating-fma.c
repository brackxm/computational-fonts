// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

unsigned floating_fma(unsigned a, unsigned b, unsigned c) {
    float x = __builtin_bit_cast(float, a);
    float y = __builtin_bit_cast(float, b);
    float z = __builtin_bit_cast(float, c);
    return __builtin_bit_cast(unsigned, __builtin_fmaf(x, y, z));
}
