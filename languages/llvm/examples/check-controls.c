// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Keep frontend intrinsics with -O1 -Xclang -disable-llvm-passes.
unsigned allowed_check(unsigned x) {
    if (__builtin_allow_runtime_check("bounds") && x > 7) __builtin_trap();
    return x + 3;
}
unsigned allowed_query(unsigned x) {
    return x + __builtin_allow_runtime_check("canary");
}
