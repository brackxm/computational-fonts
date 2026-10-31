// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// C99 variable-length arrays and scoped stack restoration.
typedef unsigned int u32;

__attribute__((noinline)) static u32 touch(u32 *array, u32 index, u32 value) {
    array[index] = value;
    return array[index] ^ index;
}

u32 vla_last(u32 input, u32 value) {
    u32 count = (input & 3) + 1;
    u32 array[count];
    return touch(array, count - 1, value) + count;
}

u32 vla_scoped(u32 input, u32 value) {
    u32 result;
    {
        u32 count = (input & 3) + 1;
        u32 array[count];
        result = touch(array, count - 1, value);
    }
    return result + 7;
}
