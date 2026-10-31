// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Rust u128 values are exposed to the font as low/high 64-bit parts.
#![cfg_attr(not(native_reference), no_std)]

#[no_mangle]
pub extern "C" fn rust_wide_add(a: u128, b: u128) -> u128 { a.wrapping_add(b) }
#[no_mangle]
pub extern "C" fn rust_wide_rotate(value: u128, count: u32) -> u128 { value.rotate_left(count) }
#[no_mangle]
pub extern "C" fn rust_wide_saturate(a: u128, b: u128) -> u128 { a.saturating_add(b) }

#[repr(C)]
pub struct Parts { pub lo: u64, pub hi: u64 }
fn join(lo: u64, hi: u64) -> u128 { ((hi as u128) << 64) | lo as u128 }
fn parts(value: u128) -> Parts { Parts { lo: value as u64, hi: (value >> 64) as u64 } }
#[no_mangle]
pub extern "C" fn reference_add(alo: u64, ahi: u64, blo: u64, bhi: u64) -> Parts {
    parts(rust_wide_add(join(alo, ahi), join(blo, bhi)))
}
#[no_mangle]
pub extern "C" fn reference_rotate(lo: u64, hi: u64, count: u32) -> Parts {
    parts(rust_wide_rotate(join(lo, hi), count))
}
#[no_mangle]
pub extern "C" fn reference_saturate(alo: u64, ahi: u64, blo: u64, bhi: u64) -> Parts {
    parts(rust_wide_saturate(join(alo, ahi), join(blo, bhi)))
}
