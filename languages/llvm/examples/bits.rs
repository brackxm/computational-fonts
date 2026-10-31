// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Rust integer permutations and a nonzero assumption, compiled at opt-level=1.
#![cfg_attr(not(native_reference), no_std)]

#[no_mangle]
pub extern "C" fn rust_swap32(x: u32) -> u32 { x.swap_bytes() }
#[no_mangle]
pub extern "C" fn rust_swap64(x: u64) -> u64 { x.swap_bytes() }
#[no_mangle]
pub extern "C" fn rust_reverse8(x: u8) -> u8 { x.reverse_bits() }
#[no_mangle]
pub extern "C" fn rust_reverse32(x: u32) -> u32 { x.reverse_bits() }

/// The caller must provide a nonzero value.
#[no_mangle]
pub unsafe extern "C" fn rust_assumed_mix32(x: u32) -> u32 {
    core::hint::assert_unchecked(x != 0);
    x.swap_bytes() ^ x.reverse_bits()
}

#[no_mangle]
pub extern "C" fn rust_hinted_mix32(x: u32) -> u32 {
    if x & 1 != 0 { x.swap_bytes() } else { x.reverse_bits() }
}
