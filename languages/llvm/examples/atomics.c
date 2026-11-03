// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
#include <stdatomic.h>
typedef unsigned int U;
typedef unsigned long long W;
static _Atomic(U) state;
W atomic_sequence(U a,U b,U mask){
 atomic_store_explicit(&state,a,memory_order_relaxed);
 U old=atomic_fetch_add_explicit(&state,b,memory_order_acq_rel);
 atomic_fetch_xor_explicit(&state,mask,memory_order_release);
 atomic_thread_fence(memory_order_seq_cst);
 return ((W)atomic_load_explicit(&state,memory_order_acquire)<<32)|old;
}
W atomic_compare(U a,U probe,U desired){
 atomic_store_explicit(&state,a,memory_order_relaxed);
 U expected=probe;
 _Bool won=atomic_compare_exchange_strong_explicit(&state,&expected,desired,memory_order_acq_rel,memory_order_acquire);
 return ((W)atomic_load_explicit(&state,memory_order_seq_cst)<<32)|(expected^((U)won<<31));
}
U atomic_retry(U a,U increment){
 atomic_store_explicit(&state,a,memory_order_relaxed);
 U current=atomic_load_explicit(&state,memory_order_relaxed);
 while(!atomic_compare_exchange_weak_explicit(&state,&current,current+increment,memory_order_acq_rel,memory_order_acquire)){}
 return atomic_load_explicit(&state,memory_order_seq_cst);
}
