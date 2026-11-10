// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Independent scalar references for the fixed maximum-chunk policy.
#include <stdint.h>
uint32_t length_reference32(uint32_t count) {
    return count < 4 ? count : 4;
}
uint32_t length_reference128(uint64_t lo, uint64_t hi) {
    return hi || lo >= 16 ? 16 : (uint32_t)lo;
}
uint32_t length_reference_sum(uint32_t a, uint32_t b, uint32_t c, uint32_t d,
                              uint32_t e, uint32_t f, uint32_t g, uint32_t h,
                              uint32_t count) {
    uint32_t values[8] = {a, b, c, d, e, f, g, h};
    uint32_t total = 0;
    for (uint32_t i = 0; i < count && i < 8; ++i) total += values[i];
    return total;
}
