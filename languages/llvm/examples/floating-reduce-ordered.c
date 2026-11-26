// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

unsigned floating_reduce_sum(unsigned start, unsigned a, unsigned b) {
    const float values[2] = {__builtin_bit_cast(float, a), __builtin_bit_cast(float, b)};
    float result = __builtin_bit_cast(float, start);
#pragma clang loop vectorize_width(2) interleave(disable) unroll(disable)
    for (int i = 0; i < 2; ++i)
        result += values[i];
    return __builtin_bit_cast(unsigned, result);
}

unsigned floating_reduce_product(unsigned start, unsigned a, unsigned b) {
    const float values[2] = {__builtin_bit_cast(float, a), __builtin_bit_cast(float, b)};
    float result = __builtin_bit_cast(float, start);
#pragma clang loop vectorize_width(2) interleave(disable) unroll(disable)
    for (int i = 0; i < 2; ++i)
        result *= values[i];
    return __builtin_bit_cast(unsigned, result);
}
