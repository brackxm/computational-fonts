// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

// The entry point takes and returns binary32 payloads in integer registers.
unsigned floating_addsub(unsigned left, unsigned right, unsigned subtract) {
    float a = __builtin_bit_cast(float, left);
    float b = __builtin_bit_cast(float, right);
    float result = subtract ? a - b : a + b;
    return __builtin_bit_cast(unsigned, result);
}
