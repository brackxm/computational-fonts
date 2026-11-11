// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0

// Pass binary64 payloads through the integer register interface.
unsigned long long floating_minmax(unsigned long long left, unsigned long long right,
                                   unsigned maximum_number) {
    double a = __builtin_bit_cast(double, left);
    double b = __builtin_bit_cast(double, right);
    double result = maximum_number ? __builtin_elementwise_maximumnum(a, b)
                                   : __builtin_elementwise_minimum(a, b);
    return __builtin_bit_cast(unsigned long long, result);
}
