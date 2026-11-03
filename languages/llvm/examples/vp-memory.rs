// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
#![cfg_attr(not(native_reference),no_std)]
#[no_mangle]
pub extern "C" fn rust_tail_sum(word:u32,mask:u32,n:u32)->u32 {
    let mut sum=0;
    for (i,x) in word.to_le_bytes().into_iter().enumerate() {
        if i<(n%5) as usize && ((mask>>i)&1)!=0 { sum+=x as u32; }
    }
    sum
}
#[no_mangle]
pub extern "C" fn rust_scatter_word(word:u32,indices:u32,mask:u32,n:u32)->u32 {
    let mut data=[0u8;4];
    for (i,x) in word.to_le_bytes().into_iter().enumerate() {
        if i<(n%5) as usize && ((mask>>i)&1)!=0 { data[((indices>>(i*8))&3) as usize]=x; }
    }
    u32::from_le_bytes(data)
}
type Callback=extern "C" fn(u32)->u32;
extern "C" fn add3(x:u32)->u32{x.wrapping_add(3)}
extern "C" fn mul5(x:u32)->u32{x.wrapping_mul(5)}
extern "C" fn xor7(x:u32)->u32{x^7}
extern "C" fn sub2(x:u32)->u32{x.wrapping_sub(2)}
static CALLBACKS:[Callback;4]=[add3,mul5,xor7,sub2];
#[no_mangle]
pub extern "C" fn rust_gathered_call(value:u32,indices:u32,mask:u32,n:u32,slot:u32)->u32 {
    let copy=CALLBACKS;let slot=slot&3;
    if slot<n%5 && ((mask>>slot)&1)!=0 { copy[((indices>>(slot*8))&3) as usize](value) } else {0}
}
