// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

// Compile with -fno-strict-float-cast-overflow to request saturating casts.
unsigned floating_saturate(unsigned long long bits, unsigned signed_result) {
    double value = __builtin_bit_cast(double, bits);
    return signed_result ? (unsigned)(int)value : (unsigned)value;
}
