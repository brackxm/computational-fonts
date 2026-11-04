// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
#![cfg_attr(not(native_reference),no_std)]
#[no_mangle]
pub extern "C" fn rust_strided_sum(word:u64,reverse:u32,mask:u32,n:u32)->u32 {
    let data=word.to_le_bytes();let mut sum=0;
    for i in 0..4 {
        if i<(n%5) as usize && ((mask>>i)&1)!=0 {
            sum+=data[if reverse&1!=0 {7-2*i} else {2*i}] as u32;
        }
    }
    sum
}
#[no_mangle]
pub extern "C" fn rust_strided_store(word:u32,mode:u32,mask:u32,n:u32)->u32 {
    let values=word.to_le_bytes();let mut data=[0u8;4];
    for i in 0..4 {
        if i<(n%5) as usize && ((mask>>i)&1)!=0 {
            let index=if mode%3==1 {3-i} else if mode%3==2 {1} else {i};
            data[index]=values[i];
        }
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
pub extern "C" fn rust_strided_call(value:u32,reverse:u32,slot:u32)->u32 {
    let slot=(slot&3) as usize;
    CALLBACKS[if reverse&1!=0 {3-slot} else {slot}](value)
}
