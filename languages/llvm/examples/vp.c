// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Portable scalar references. Compile at -O2 to retain no external runtime.
typedef unsigned u32;
u32 dot(u32 a,u32 b,u32 mask,u32 n,u32 start) {
    for (u32 i=0;i<4;i++) if (i<n%5 && ((mask>>i)&1))
        start+=((a>>(i*8))&255)*((b>>(i*8))&255);
    return start;
}
u32 divsum(u32 a,u32 b,u32 mask,u32 n,u32 start) {
    for (u32 i=0;i<4;i++) if (i<n%5 && ((mask>>i)&1))
        start+=((a>>(i*8))&255)/((b>>(i*8))&255);
    return start;
}
u32 choose(u32 a,u32 b,u32 mask,u32 n) {
    u32 result=0;
    for (u32 i=0;i<4;i++) {
        u32 from=(i<n%5 && ((mask>>i)&1))?a:b;
        result|=((from>>(i*8))&255)<<(i*8);
    }
    return result;
}
