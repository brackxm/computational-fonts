// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Portable scalar references; native tests exclude enabled zero divisors.
#![cfg_attr(not(native_reference),no_std)]
#[no_mangle]
pub extern "C" fn rust_dot(a:u32,b:u32,mask:u32,n:u32,mut start:u32)->u32 {
    for (i,(x,y)) in a.to_le_bytes().into_iter().zip(b.to_le_bytes()).enumerate() {
        if i<(n%5) as usize && ((mask>>i)&1)!=0 {
            start=start.wrapping_add((x as u32)*(y as u32));
        }
    }
    start
}
#[no_mangle]
pub extern "C" fn rust_divsum(a:u32,b:u32,mask:u32,n:u32,mut start:u32)->u32 {
    for (i,(x,y)) in a.to_le_bytes().into_iter().zip(b.to_le_bytes()).enumerate() {
        if i<(n%5) as usize && ((mask>>i)&1)!=0 {
            // The VP program has UB on an enabled zero divisor. This total
            // reference chooses zero for that case, which tests never invoke.
            let Some(q)=x.checked_div(y) else { return 0; };
            start=start.wrapping_add(q as u32);
        }
    }
    start
}
#[no_mangle]
pub extern "C" fn rust_choose(a:u32,b:u32,mask:u32,n:u32)->u32 {
    let mut result=0u32;
    for i in 0..4 {
        let from=if i<n%5 && ((mask>>i)&1)!=0 {a} else {b};
        result|=((from>>(i*8))&255)<<(i*8);
    }
    result
}
