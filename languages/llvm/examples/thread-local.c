// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Constant TLS initializers; one fresh native thread corresponds to one shape.
typedef unsigned U;
_Thread_local U tls_counter = 7;
_Thread_local U tls_values[2] = {11,19};
_Thread_local U *tls_cursor;
static U add(U x) { tls_counter += x; return tls_counter; }
static U multiply(U x) { tls_counter *= x; return tls_counter; }
_Thread_local U (*tls_callback_slot)(U) = add;

U tls_accumulate(U x) {
    U a=add(x), b=add(3);
    return 100*a+b;
}

U tls_pointer(U index,U delta) {
    U was_null=tls_cursor==0;
    tls_cursor=&tls_values[index&1];
    *tls_cursor+=delta;
    return *tls_cursor+100*tls_values[(index^1)&1]+10000*was_null;
}

U tls_callback(U x,U choose) {
    if (choose&1) tls_callback_slot=multiply;
    U a=tls_callback_slot(x);
    tls_callback_slot=add;
    return a+100*tls_callback_slot(3);
}
