// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

typedef float float3 __attribute__((ext_vector_type(3)));

unsigned floating_reduce_extrema(unsigned a, unsigned b, unsigned c, unsigned mode) {
    float3 values = {
        __builtin_bit_cast(float, a),
        __builtin_bit_cast(float, b),
        __builtin_bit_cast(float, c),
    };
    float result;
    switch (mode & 3) {
    case 0: result = __builtin_reduce_min(values); break;
    case 1: result = __builtin_reduce_max(values); break;
    case 2: result = __builtin_reduce_minimum(values); break;
    default: result = __builtin_reduce_maximum(values); break;
    }
    return __builtin_bit_cast(unsigned, result);
}
