// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Optimized Rust boolean/reference loads retain semantic LLVM metadata.
#![cfg_attr(not(native_reference), no_std)]
static mut FLAGS: [bool; 4] = [true, false, true, true];

#[no_mangle]
pub unsafe extern "C" fn rust_bool_lookup(index: u32, value: u32) -> u32 {
    let enabled = core::ptr::addr_of!(FLAGS).cast::<bool>().add((index & 3) as usize).read();
    if enabled { value.wrapping_add(7) } else { value ^ 11 }
}

static FIRST: u32 = 13;
static SECOND: u32 = 29;
static mut POINTERS: [&'static u32; 2] = [&FIRST, &SECOND];

#[no_mangle]
pub unsafe extern "C" fn rust_reference_lookup(index: u32, value: u32) -> u32 {
    let pointer = core::ptr::addr_of!(POINTERS).cast::<&u32>().add((index & 1) as usize).read();
    pointer.wrapping_add(value)
}
