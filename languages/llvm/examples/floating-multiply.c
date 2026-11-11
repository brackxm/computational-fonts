// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

// Pass binary32 values as raw bits through the integer register interface.
unsigned floating_multiply(unsigned left, unsigned right) {
    float a = __builtin_bit_cast(float, left);
    float b = __builtin_bit_cast(float, right);
    return __builtin_bit_cast(unsigned, a * b);
}
