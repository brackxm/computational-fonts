// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

// Round a binary64 payload to binary32 and widen the result back to binary64.
unsigned long long floating_roundtrip(unsigned long long bits) {
    double value = __builtin_bit_cast(double, bits);
    float rounded = (float)value;
    return __builtin_bit_cast(unsigned long long, (double)rounded);
}
