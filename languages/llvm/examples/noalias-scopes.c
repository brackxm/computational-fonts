// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Clang -O0 still inlines always_inline helpers and emits scoped declarations.
__attribute__((always_inline)) static inline unsigned step(unsigned *restrict a,
                                                         unsigned *restrict b) {
    unsigned value = *a;
    *b = value + 1;
    return value;
}
unsigned scoped_inline(unsigned x) {
    unsigned a[3] = {x, 0, 0};
    for (unsigned i = 0; i < 2; ++i) step(&a[i], &a[i + 1]);
    return a[2];
}
unsigned scoped_pair(unsigned x, unsigned y) {
    unsigned a = x, b = y, c = 0, d = 0;
    step(&a, &c);
    step(&b, &d);
    return c + d;
}
