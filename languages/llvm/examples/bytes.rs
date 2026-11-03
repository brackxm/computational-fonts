// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
#![cfg_attr(not(native_reference), no_std)]
// Ordinary Rust slice operations can become libc byte-comparison calls.
#[inline(never)]
fn equal(a:&[u8],b:&[u8])->bool {a==b}
#[inline(never)]
fn order(a:&[u8],b:&[u8])->u32 {
    use core::cmp::Ordering;
    match a.cmp(b) {Ordering::Less=>u32::MAX,Ordering::Equal=>0,Ordering::Greater=>1}
}
#[no_mangle]
pub extern "C" fn rust_byte_equal(a:u64,b:u64,n:u32)->u32 {
    let n=(n%9) as usize;
    equal(&a.to_le_bytes()[..n],&b.to_le_bytes()[..n]) as u32
}
#[no_mangle]
pub extern "C" fn rust_byte_order(a:u64,b:u64,n:u32)->u32 {
    let n=(n%9) as usize;
    order(&a.to_le_bytes()[..n],&b.to_le_bytes()[..n])
}
#[no_mangle]
pub extern "C" fn rust_byte_find(word:u64,needle:u32,n:u32)->u32 {
    let bytes=word.to_le_bytes();
    let mut index=0;
    while index<n%9 {if bytes[index as usize]==needle as u8{return bytes[index as usize] as u32;}index+=1;}
    256
}
#[no_mangle]
pub extern "C" fn rust_byte_length(word:u64)->u32 {
    let bytes=word.to_le_bytes();
    for i in 0..8 {if bytes[i]==0 {return i as u32;}}
    8
}
#[no_mangle]
pub extern "C" fn rust_byte_bounded_length(word:u64,n:u32)->u32 {
    let bytes=word.to_le_bytes();
    let mut i=0;
    while i<8 && i<n%10 {if bytes[i as usize]==0{return i;}i+=1;}
    i
}
