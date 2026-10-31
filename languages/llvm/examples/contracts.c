// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Boolean load ranges and pointer-alignment assumption bundles.
typedef unsigned int u32;
_Bool FLAGS[4] = {1, 0, 1, 1};

u32 bool_lookup(u32 index, u32 value) {
    return FLAGS[index & 3] ? value + 7 : value ^ 11;
}

__attribute__((noinline)) static u32 read_aligned(u32 *pointer, u32 index) {
    pointer = __builtin_assume_aligned(pointer, 16);
    return pointer[index & 3];
}

u32 aligned_lookup(u32 index, u32 value) {
    _Alignas(16) u32 data[4] = {3, 7, 11, 17};
    return read_aligned(data, index) ^ value;
}

__attribute__((noinline)) static u32 read_offset(unsigned char *pointer, u32 index) {
    pointer = __builtin_assume_aligned(pointer, 16, 1);
    return pointer[index & 3];
}

u32 offset_lookup(u32 index, u32 value) {
    _Alignas(16) unsigned char data[8] = {1, 3, 5, 7, 11, 13, 17, 19};
    return read_offset(data + 1, index) + value;
}
