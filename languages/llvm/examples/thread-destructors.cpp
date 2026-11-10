// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Actual Clang TLS guards, destructor registration, and exit-order validation.
extern "C" int atexit(void (*)());
static unsigned state, expected;
static void verify() { if (state != expected) __builtin_trap(); }
struct Item {
    unsigned value;
    ~Item() { state = state * 10 + value; }
};
extern "C" unsigned tls_cpp_order(unsigned x, unsigned choose) {
    thread_local Item first{1};
    first.value = x;
    expected = x;
    if (choose) {
        thread_local Item second{2};
        second.value = x + 1;
        expected = (x + 1) * 10 + x;
    }
    atexit(verify);
    return x + 7;
}
static unsigned touch(unsigned x) {
    thread_local Item shared{7};
    shared.value += x;
    return shared.value;
}
extern "C" unsigned tls_cpp_shared(unsigned x) {
    unsigned a = touch(x), b = touch(3);
    expected = b;
    atexit(verify);
    return a * 100 + b;
}
struct Stop {
    unsigned value;
    ~Stop() { if (value == 13) __builtin_trap(); }
};
extern "C" unsigned tls_cpp_trap(unsigned x) {
    thread_local Stop object{0};
    object.value = x;
    return x + 1;
}
