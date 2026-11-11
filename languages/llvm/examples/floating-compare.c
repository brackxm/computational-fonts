// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

// The entry point accepts binary64 representations in integer registers.
unsigned floating_compare(unsigned long long left, unsigned long long right) {
    double a = __builtin_bit_cast(double, left);
    double b = __builtin_bit_cast(double, right);
    if (a == b) return 1;
    if (a < b) return 2;
    if (a > b) return 4;
    return 8;
}
