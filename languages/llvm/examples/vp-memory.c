// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Independent scalar references for mask/length guarded byte and pointer memory.
typedef unsigned u32;
u32 tail_sum(u32 word,u32 mask,u32 n) {
    u32 sum=0;
    for(u32 i=0;i<4;i++) if(i<n%5 && ((mask>>i)&1)) sum+=(word>>(i*8))&255;
    return sum;
}
u32 scatter_word(u32 word,u32 indices,u32 mask,u32 n) {
    unsigned char data[4]={0};
    for(u32 i=0;i<4;i++) if(i<n%5 && ((mask>>i)&1)) data[(indices>>(i*8))&3]=(word>>(i*8))&255;
    return (u32)data[0]|((u32)data[1]<<8)|((u32)data[2]<<16)|((u32)data[3]<<24);
}
typedef u32 (*Callback)(u32);
static u32 add3(u32 x){return x+3;}
static u32 mul5(u32 x){return x*5;}
static u32 xor7(u32 x){return x^7;}
static u32 sub2(u32 x){return x-2;}
static Callback const callbacks[4]={add3,mul5,xor7,sub2};
u32 gathered_call(u32 value,u32 indices,u32 mask,u32 n,u32 slot) {
    Callback copy[4];__builtin_memcpy(copy,callbacks,sizeof copy);
    slot&=3;
    return slot<n%5 && ((mask>>slot)&1) ? copy[(indices>>(slot*8))&3](value) : 0;
}
