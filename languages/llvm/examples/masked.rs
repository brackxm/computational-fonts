// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Portable byte packing and expansion, also used as native references.
#![cfg_attr(not(native_reference), no_std)]
#[no_mangle]
pub extern "C" fn rust_packed_word(word:u32,mask:u32)->u32 {
    let source=word.to_le_bytes();
    let mut output=[0u8;4];
    let mut j=0;
    for i in 0..4 {
        if (mask>>i)&1 != 0 {
            // At most i earlier lanes were selected, so j <= i < 4.
            unsafe { *output.get_unchecked_mut(j)=source[i]; }
            j+=1;
        }
    }
    u32::from_le_bytes(output)
}
#[no_mangle]
pub extern "C" fn rust_expanded_word(word:u32,mask:u32,fallback:u32)->u32 {
    let source=word.to_le_bytes();
    let mut output=[fallback as u8;4];
    let mut j=0;
    for i in 0..4 {
        if (mask>>i)&1 != 0 {
            // At most i earlier lanes were selected, so j <= i < 4.
            output[i]=unsafe { *source.get_unchecked(j) };
            j+=1;
        }
    }
    u32::from_le_bytes(output)
}
