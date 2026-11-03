// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
#![cfg_attr(not(native_reference),no_std)]
extern "C" {fn abort()->!;}
#[inline(never)]
fn bounded(a:u32,b:u32)->u32 {
    if a>b {unsafe{abort()}}
    a.wrapping_mul(3).wrapping_add(b)
}
#[no_mangle]
pub extern "C" fn rust_abort_guard(a:u32,b:u32)->u32 {bounded(a,b)}
#[no_mangle]
pub extern "C" fn rust_checked_call(which:u32,a:u32,b:u32)->u32 {
    if which&1!=0 {bounded(a,b).wrapping_add(9)} else {a^b}
}
