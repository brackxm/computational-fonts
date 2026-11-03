// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Compile with the documented integer UBSan checks in trap mode.
typedef unsigned U;
extern void abort(void);
int checked_sum(int a,int b){return a+b;}
int checked_shift(int a,int b){return a<<b;}
int checked_divide(int a,int b){return a/b;}
__attribute__((noinline)) U guarded_mix(U a,U limit){
    if(a>limit) __builtin_trap();
    return a*3+7;
}
__attribute__((noinline)) U plain_mix(U a,U b){return a+b;}
U checked_call(U which,U a,U b){
    U (*callback)(U,U)=(which&1)?guarded_mix:plain_mix;
    return callback(a,b)+9;
}
U prefetched(U index,U value){
    U data[4]={value,value+3,value+7,value+11};
    __builtin_prefetch(&data[index&3],0,3);
    return data[index&3];
}
U abort_guard(U a,U b){if(a>b)abort();return a*3+b;}
