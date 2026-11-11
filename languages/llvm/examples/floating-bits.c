// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Integer entry wrappers preserve the exact binary32/binary64 representations.
unsigned floating_sign(unsigned magnitude, unsigned sign) {
    float x = __builtin_bit_cast(float, magnitude);
    float y = __builtin_bit_cast(float, sign);
    return __builtin_bit_cast(unsigned, __builtin_copysignf(__builtin_fabsf(x), y));
}
unsigned floating_class(unsigned long long bits) {
    double x = __builtin_bit_cast(double, bits);
    return __builtin_isfpclass(x, 297) | (__builtin_isfpclass(x, 144) << 1)
        | (__builtin_isfpclass(x, 582) << 2);
}
