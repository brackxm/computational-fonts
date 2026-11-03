// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Portable array operations provide independent native references for the IR.
#![cfg_attr(not(native_reference),no_std)]

#[no_mangle]
pub extern "C" fn rust_shape_mix(a:u32,b:u32,c:u32,d:u32)->u32 {
    let mut x=[a,b,c,d];
    x.reverse();
    let y=[x[3],a,b,c];
    let hi=[y[2],y[3]];
    let mut z=[hi[0],hi[0],hi[1],hi[1]];
    z[2..4].copy_from_slice(&[c,d]);
    z[0].wrapping_add(z[1].wrapping_mul(3))
        .wrapping_add(z[2].wrapping_mul(5))
        .wrapping_add(z[3].wrapping_mul(7))
        .wrapping_add(y[0].wrapping_mul(13))
}

#[no_mangle]
pub extern "C" fn rust_active_tail_sum(a:u32,b:u32,c:u32,d:u32,n:u32)->u32 {
    let xs=[a,b,c,d];
    let mut sum=0u32;
    for (i,x) in xs.iter().enumerate().take((n%5) as usize) {
        sum=sum.wrapping_add(x.wrapping_add(i as u32));
    }
    sum
}

#[no_mangle]
pub extern "C" fn rust_window_checksum(a:u32,b:u32)->u8 {
    let mut av=a.to_le_bytes();
    let bv=b.to_le_bytes();
    av.reverse();
    let window=[av[3],bv[0],bv[1],bv[2]];
    let even=[window[0],window[2]];
    let odd=[window[1],window[3]];
    let joined=[odd[0],even[0],odd[1],even[1]];
    joined[0].wrapping_add(joined[1].wrapping_mul(3))
        .wrapping_add(joined[2].wrapping_mul(5))
        .wrapping_add(joined[3].wrapping_mul(7))
}
