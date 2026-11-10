// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Independent scalar reference; only length <= lane count is compared.
#include <stdint.h>
uint32_t reference_vp_search(uint32_t a, uint32_t b, uint32_t c,
                             uint32_t d, uint32_t mask, uint32_t length) {
    if (length > 0 && (mask & 1) && a) return 0;
    if (length > 1 && (mask & 2) && b) return 1;
    if (length > 2 && (mask & 4) && c) return 2;
    if (length > 3 && (mask & 8) && d) return 3;
    return length;
}
uint32_t reference_vp_search_wide(uint64_t a0, uint64_t a1,
                                  uint64_t b0, uint64_t b1,
                                  uint64_t c0, uint64_t c1,
                                  uint32_t mask, uint32_t length) {
    if (length > 0 && (mask & 1) && (a0 || (a1 & 1))) return 0;
    if (length > 1 && (mask & 2) && (b0 || (b1 & 1))) return 1;
    if (length > 2 && (mask & 4) && (c0 || (c1 & 1))) return 2;
    return length;
}
