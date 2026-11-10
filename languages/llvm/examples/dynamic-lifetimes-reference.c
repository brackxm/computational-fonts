// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Independent C99 VLA and loop reference. LLVM 22 lifetime markers are disabled
// for the LLVM 20 parser; the hand-written IR exercises LLVM 20 marker semantics.
__attribute__((noinline)) static unsigned touch(unsigned *p, unsigned i, unsigned value) {
    p[i] = value;
    return p[i];
}
unsigned lifetime_last_reference(unsigned input, unsigned value) {
    unsigned count = (input & 3) + 1;
    unsigned a[count];
    return touch(a, count - 1, value) + count;
}
unsigned lifetime_loop_reference(unsigned value, unsigned input) {
    unsigned count = (input & 3) + 1, sum = 0;
    for (unsigned i = 0; i < count; ++i) {
        unsigned a[1];
        sum += touch(a, 0, value + i);
    }
    return sum;
}
