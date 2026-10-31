// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Clang bit permutations, assumptions and branch probability hints.
typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long long u64;

u32 swap32(u32 x) { return __builtin_bswap32(x); }
u64 swap64(u64 x) { return __builtin_bswap64(x); }
u8 reverse8(u8 x) { return __builtin_bitreverse8(x); }
u32 reverse32(u32 x) { return __builtin_bitreverse32(x); }

u32 assumed_mix32(u32 x) {
    __builtin_assume(x != 0);
    return __builtin_bswap32(x) ^ __builtin_bitreverse32(x);
}

u32 hinted_mix32(u32 x) {
    if (__builtin_expect_with_probability((x & 1) != 0, 1, 0.75))
        return __builtin_bswap32(x);
    return __builtin_bitreverse32(x);
}
