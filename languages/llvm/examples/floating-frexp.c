// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

struct frexp_result {
    unsigned long long fraction;
    int exponent;
};

struct frexp_result floating_frexp(unsigned long long bits) {
    double value = __builtin_bit_cast(double, bits);
    int exponent;
    double fraction = __builtin_frexp(value, &exponent);
    return (struct frexp_result){__builtin_bit_cast(unsigned long long, fraction), exponent};
}
