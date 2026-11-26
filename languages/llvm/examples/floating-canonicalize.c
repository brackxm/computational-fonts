// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

unsigned floating_canonicalize(unsigned bits) {
    float value = __builtin_bit_cast(float, bits);
    return __builtin_bit_cast(unsigned, __builtin_canonicalizef(value));
}
