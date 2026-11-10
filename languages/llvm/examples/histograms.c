// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Independent scalar histogram reference; every active occurrence adds once.
typedef unsigned U;
U histogram_word(U word, U indices, U increment, U mask) {
    unsigned char buckets[4] = {word, word>>8, word>>16, word>>24};
    #pragma clang loop unroll(full)
    for (U i=0; i<4; ++i)
        if ((mask>>i)&1) buckets[(indices>>(8*i))&3] += increment;
    return (U)buckets[0] | ((U)buckets[1]<<8) |
           ((U)buckets[2]<<16) | ((U)buckets[3]<<24);
}
