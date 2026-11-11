// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

// The wider result can hold 2^32 when binary32 rounds the largest input up.
unsigned long long integer_float_roundtrip(unsigned value) {
    float rounded = (float)value;
    return (unsigned long long)rounded;
}
