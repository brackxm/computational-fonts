// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
#![cfg_attr(not(native_reference),no_std)]
type Copy=unsafe extern "C" fn(*mut u8,*const u8,usize)->*mut u8;
type Compare=unsafe extern "C" fn(*const u8,*const u8,usize)->i32;
type Length=unsafe extern "C" fn(*const u8)->usize;
type Fill=unsafe extern "C" fn(*mut u8,i32,usize)->*mut u8;
extern "C" {
    fn memcpy(dst:*mut u8,src:*const u8,n:usize)->*mut u8;
    fn memmove(dst:*mut u8,src:*const u8,n:usize)->*mut u8;
    fn memcmp(a:*const u8,b:*const u8,n:usize)->i32;
    fn bcmp(a:*const u8,b:*const u8,n:usize)->i32;
    fn strlen(p:*const u8)->usize;
    fn memset(p:*mut u8,byte:i32,n:usize)->*mut u8;
}
#[inline(never)]
unsafe extern "C" fn custom_length(p:*const u8)->usize {if *p!=0 {99} else {0}}
#[inline(never)]
unsafe extern "C" fn custom_fill(p:*mut u8,byte:i32,n:usize)->*mut u8 {memset(p,byte^85,n)}
static COPIES:[Copy;2]=[memcpy,memmove];
static COMPARISONS:[Compare;2]=[memcmp,bcmp];
static LENGTHS:[Length;2]=[strlen,custom_length];
static FILLS:[Fill;2]=[memset,custom_fill];
#[inline(never)]
fn choose_copy(which:u32)->Copy {COPIES[(which&1) as usize]}
#[no_mangle]
pub extern "C" fn rust_library_copy(which:u32,value:u64,n:u32)->u64 {
    let local=COPIES;let mut out=0u64;
    let callback=if which&2!=0 {local[(which&1) as usize]} else {choose_copy(which)};
    unsafe{callback((&mut out as *mut u64).cast(),(&value as *const u64).cast(),n.min(8) as usize);}
    out
}
#[no_mangle]
pub extern "C" fn rust_library_equal(which:u32,a:u64,b:u64,n:u32)->u32 {
    unsafe{(COMPARISONS[(which&1) as usize]((&a as *const u64).cast(),(&b as *const u64).cast(),n.min(8) as usize)==0) as u32}
}
#[no_mangle]
pub extern "C" fn rust_library_length(which:u32,value:u64)->u64 {
    let value=value&0x00ffffffffffffff;
    unsafe{LENGTHS[(which&1) as usize]((&value as *const u64).cast()) as u64}
}
#[no_mangle]
pub extern "C" fn rust_library_fill(which:u32,mut value:u64,byte:u32,n:u32)->u64 {
    unsafe{FILLS[(which&1) as usize]((&mut value as *mut u64).cast(),byte as i32,n.min(8) as usize);}
    value
}
