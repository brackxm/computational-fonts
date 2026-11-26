// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

// Compile with -ffp-contract=on to emit llvm.fmuladd.
unsigned floating_fmuladd(unsigned a, unsigned b, unsigned c) {
    float x = __builtin_bit_cast(float, a);
    float y = __builtin_bit_cast(float, b);
    float z = __builtin_bit_cast(float, c);
    return __builtin_bit_cast(unsigned, x * y + z);
}
