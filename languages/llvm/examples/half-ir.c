// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

// Select one of two binary16 values in memory and return its binary64 payload.
unsigned long long half_ir_roundtrip(unsigned long long bits, unsigned short fallback,
                                     _Bool use_fallback) {
    _Float16 values[2] = {(_Float16)__builtin_bit_cast(double, bits),
                         __builtin_bit_cast(_Float16, fallback)};
    return __builtin_bit_cast(unsigned long long, (double)values[use_fallback]);
}
