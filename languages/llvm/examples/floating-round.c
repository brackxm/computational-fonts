// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

// Pass the floating representation through the integer register interface.
unsigned long long floating_round(unsigned long long bits, unsigned ties_away) {
    double value = __builtin_bit_cast(double, bits);
    double rounded = ties_away ? __builtin_round(value) : __builtin_roundeven(value);
    return __builtin_bit_cast(unsigned long long, rounded);
}
