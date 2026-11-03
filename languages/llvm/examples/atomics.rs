// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
#![cfg_attr(not(native_reference),no_std)]
use core::sync::atomic::{AtomicU32,Ordering,fence};
static STATE:AtomicU32=AtomicU32::new(0);
#[no_mangle]
pub extern "C" fn rust_atomic_sequence(a:u32,b:u32,mask:u32)->u64 {
 STATE.store(a,Ordering::Relaxed);
 let old=STATE.fetch_add(b,Ordering::AcqRel);
 STATE.fetch_xor(mask,Ordering::Release);
 fence(Ordering::SeqCst);
 ((STATE.load(Ordering::Acquire) as u64)<<32)|(old as u64)
}
#[no_mangle]
pub extern "C" fn rust_atomic_compare(a:u32,probe:u32,desired:u32)->u64 {
 STATE.store(a,Ordering::Relaxed);
 let (observed,won)=match STATE.compare_exchange(probe,desired,Ordering::AcqRel,Ordering::Acquire){
  Ok(old)=>(old,true),Err(old)=>(old,false)
 };
 // C compare_exchange leaves expected unchanged on success. It equals old then.
 ((STATE.load(Ordering::SeqCst) as u64)<<32)|((observed^((won as u32)<<31)) as u64)
}
#[no_mangle]
pub extern "C" fn rust_atomic_retry(a:u32,increment:u32)->u32 {
 STATE.store(a,Ordering::Relaxed);
 let mut current=STATE.load(Ordering::Relaxed);
 loop {match STATE.compare_exchange_weak(current,current.wrapping_add(increment),Ordering::AcqRel,Ordering::Acquire){
  Ok(_)=>break,Err(value)=>current=value
 }}
 STATE.load(Ordering::SeqCst)
}
