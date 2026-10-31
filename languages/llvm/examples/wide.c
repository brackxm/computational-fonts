// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Odd-width Clang integers and 128-bit operations with native reference shims.
typedef unsigned long long u64;
typedef unsigned int u32;
typedef unsigned __int128 u128;
typedef unsigned _BitInt(33) u33;
typedef struct { u64 lo, hi; } Parts;

u128 wide_add(u128 a, u128 b) { return a + b; }
u128 wide_rotate(u128 value, u32 count) {
    count &= 127;
    return (value << count) | (value >> ((-count) & 127));
}
u128 wide_saturate(u128 a, u128 b) {
    u128 result;
    return __builtin_add_overflow(a, b, &result) ? (u128)-1 : result;
}
u64 bit33_mix(u64 a, u64 b, u32 count) {
    u33 x = a, y = b;
    return (u64)((x + y) ^ (x >> (count % 33)));
}
u32 optimized_sum(u32 count) {
    u32 sum = 0;
    for (u32 i = 0; i < count; ++i) sum += i;
    return sum;
}

static u128 join(u64 lo, u64 hi) { return ((u128)hi << 64) | lo; }
static Parts parts(u128 value) { return (Parts){(u64)value, (u64)(value >> 64)}; }
Parts reference_add(u64 alo, u64 ahi, u64 blo, u64 bhi) {
    return parts(wide_add(join(alo, ahi), join(blo, bhi)));
}
Parts reference_rotate(u64 lo, u64 hi, u32 count) {
    return parts(wide_rotate(join(lo, hi), count));
}
Parts reference_saturate(u64 alo, u64 ahi, u64 blo, u64 bhi) {
    return parts(wide_saturate(join(alo, ahi), join(blo, bhi)));
}
