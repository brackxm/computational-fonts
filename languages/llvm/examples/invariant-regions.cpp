// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Optimized Clang emits invariant.start after guarded dynamic const initialization.
static unsigned get(unsigned input) {
    static const unsigned value = input + 7;
    return value;
}
extern "C" unsigned invariant_static(unsigned first, unsigned second) {
    unsigned a = get(first), b = get(second);
    return a * 100 + b;
}
struct Pair { unsigned first, second; };
static const Pair& get_pair(unsigned first, unsigned second) {
    static const Pair value = {first, second};
    return value;
}
extern "C" unsigned invariant_record(unsigned first, unsigned second) {
    unsigned a = get_pair(first, second).first;
    unsigned b = get_pair(second, first).second;
    return a * 100 + b;
}
