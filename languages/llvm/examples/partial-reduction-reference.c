// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Scalar early accumulation provides an independent partial-sum reference.
#include <stdint.h>
uint32_t partial_reference(uint32_t a, uint32_t b, uint32_t x0,
                           uint32_t x1, uint32_t x2, uint32_t x3) {
    a += x0;
    b += x1;
    a += x2;
    b += x3;
    return a ^ b;
}
