// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Object-size queries and Clang's fortified memory builtins.
typedef unsigned long long u64;
typedef unsigned int u32;

u64 dynamic_suffix(u32 input, u32 offset) {
    unsigned char array[(input & 3) + 4];
    return __builtin_dynamic_object_size(array + (offset & 3), 0);
}

u64 selected_max(u32 choose) {
    char small[8], large[12];
    return __builtin_object_size(choose ? small : large, 0);
}

u64 selected_min(u32 choose) {
    char small[8], large[12];
    return __builtin_object_size(choose ? small : large, 2);
}

// Counts above the destination bound fail the checked-call contract.
u32 checked_copy(u64 count, u32 value) {
    unsigned char destination[8] = {0};
    static const unsigned char source[8] = {3, 5, 7, 11, 13, 17, 19, 23};
    unsigned char *result = __builtin___memcpy_chk(destination, source, count, 8);
    return result[0] + value;
}

u32 checked_move(u64 count, u32 value) {
    unsigned char array[8] = {1, 2, 3, 4, 5, 6, 7, 8};
    unsigned char *result = __builtin___memmove_chk(array + 1, array, count, 7);
    return result[0] + ((u32)array[7] << 8) + value;
}

u32 checked_set(u64 count, u32 value) {
    unsigned char array[8] = {0};
    unsigned char *result = __builtin___memset_chk(array, value, count, 8);
    return result[0] + ((u32)result[7] << 8);
}
