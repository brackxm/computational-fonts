// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// clang -O1 -fextend-variable-liveness -fno-discard-value-names -S -emit-llvm
unsigned live_scalar(unsigned x) {
    unsigned y = x + 3;
    return y ^ 85;
}
unsigned live_pointer(unsigned x, unsigned choose) {
    unsigned a = x + 1, b = x + 7;
    unsigned *p = choose ? &b : &a;
    return *p;
}
