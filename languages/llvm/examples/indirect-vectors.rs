// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Portable indexed loads and callback selection for native comparison.
#![cfg_attr(not(native_reference), no_std)]
#[inline(never)]
fn helper(values:&[u32;4],indices:&[u32;4],count:u32)->u32 {
    let mut sum=0u32;
    for i in 0..4 {if i<count as usize {sum=sum.wrapping_add(values[(indices[i]&3) as usize]);}}
    sum
}
#[no_mangle]
pub extern "C" fn rust_gather_sum(a:u32,b:u32,c:u32,d:u32,word:u32,count:u32)->u32 {
    let indices=[word&3,(word>>8)&3,(word>>16)&3,(word>>24)&3];
    helper(&[a,b,c,d],&indices,count%5)
}
fn add3(value:u32)->u32 {value.wrapping_add(3)}
fn mul5(value:u32)->u32 {value.wrapping_mul(5)}
fn xor7(value:u32)->u32 {value^7}
fn sub2(value:u32)->u32 {value.wrapping_sub(2)}
static CALLBACKS:[fn(u32)->u32;4]=[add3,mul5,xor7,sub2];
#[no_mangle]
pub extern "C" fn rust_gathered_call(value:u32,indices:u32,mask:u32,slot:u32)->u32 {
    let slot=(slot&3) as usize;
    if (mask>>slot)&1 != 0 { CALLBACKS[((indices>>(slot*8))&3) as usize](value) } else {0}
}
#[no_mangle]
pub extern "C" fn rust_compressed_call(value:u32,mask:u32,slot:u32)->u32 {
    let mut selected:[Option<fn(u32)->u32>;4]=[None;4];
    let mut count=0;
    for i in 0..4 {if (mask>>i)&1 != 0 {
        // At most i earlier entries were selected, hence count <= i < 4.
        unsafe { *selected.get_unchecked_mut(count)=Some(CALLBACKS[i]); }
        count+=1;
    }}
    let slot=(slot&3) as usize;
    match selected[slot] {Some(callback)=>callback(value),None=>0}
}
