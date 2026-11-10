// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Retain frontend queries with -O1 -Xclang -disable-llvm-passes for the IR fixture.
unsigned constant_dispatch(unsigned x) {
    return __builtin_constant_p(x) ? x + 100 : x + 3;
}
unsigned constant_literal(unsigned x) {
    return x + (__builtin_constant_p(21 * 2) ? 42 : 7);
}
unsigned constant_pointer(unsigned x) {
    unsigned local = x;
    return __builtin_constant_p(&local) ? 1 : local + 5;
}
