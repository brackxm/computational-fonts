// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Both default ABI guards and -fno-threadsafe-statics are demonstrated.
using U = unsigned int;
template<class T> __attribute__((noinline)) T choose(T a,T b){return a>b?a:b;}
inline U table[4]={7,11,13,17};
__attribute__((noinline)) U seed(){return table[2]+4;}
inline U initialized=seed();
extern "C" U template_max(U a,U b){return choose(a,b)+table[(a^b)&3];}
extern "C" U initialized_value(U x){return initialized+x;}
template<U Bias> __attribute__((noinline)) U bump(U x){return x+Bias;}
using Callback = U (*)(U);
inline Callback callbacks[2]={bump<3>,bump<9>};
extern "C" U template_dispatch(U which,U x){return callbacks[which&1](x);}
inline U counter=3;
template<class T> __attribute__((noinline)) T step(T x){counter+=x;return counter;}
extern "C" U template_state(U x){counter=3;U a=step(x);return step(a);}
