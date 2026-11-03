// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Stable Rust arrays with an optimized eight-lane integer reduction.
#![cfg_attr(not(native_reference), no_std)]
#[inline(never)]
fn update(values:&mut [u32;8]) {
    for value in values { *value=value.wrapping_mul(3).rotate_left(7); }
}
#[inline(never)]
fn fold(values:&[u32;8])->u32 {
    let mut sum=0u32;
    for value in values { sum=sum.wrapping_add(value.wrapping_mul(3)); }
    sum
}
#[no_mangle]
pub extern "C" fn rust_vector_map(a:u32,b:u32,c:u32,d:u32,index:u32)->u32 {
    let mut values=[a,b,c,d,a,b,c,d];
    update(&mut values);
    values[(index&7) as usize]
}
#[no_mangle]
pub extern "C" fn rust_vector_sum(a:u32,b:u32,c:u32,d:u32)->u32 {
    fold(&[a,b,c,d,a,b,c,d])
}
