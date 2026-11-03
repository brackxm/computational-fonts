// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Default Clang guard runtime; every font invocation starts with fresh statics.
using U = unsigned;
using W = unsigned long long;
static U calls;
__attribute__((always_inline)) inline U initialize(U x) { ++calls; return x*3+7; }
__attribute__((noinline)) U cell(U x) { static U value=initialize(x); return value; }
extern "C" W local_once(U a,U b) { U first=cell(a); return (W(first)<<32)|cell(b); }
extern "C" U local_conditional(U which,U a,U b) { if(which&1) cell(a); return cell(b); }
extern "C" U local_counts(U a,U b) { cell(a); cell(b); return calls; }
__attribute__((noinline)) U inner(U x) { static U value=initialize(x); return value; }
__attribute__((noinline)) U outer(U x) { static U value=inner(x)+11; return value; }
extern "C" W local_nested(U a,U b) { U first=outer(a); return (W(first)<<32)|outer(b); }
