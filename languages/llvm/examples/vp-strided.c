// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Independent scalar equivalents of the strided VP examples.
typedef unsigned u32;
typedef unsigned long long u64;
u32 strided_sum(u64 word,u32 reverse,u32 mask,u32 n) {
    u32 sum=0;
    for(u32 i=0;i<4;i++) if(i<n%5 && ((mask>>i)&1)) {
        u32 index=(reverse&1)?7-2*i:2*i;
        sum+=(word>>(8*index))&255;
    }
    return sum;
}
u32 strided_store(u32 word,u32 mode,u32 mask,u32 n) {
    unsigned char data[4]={0};
    for(u32 i=0;i<4;i++) if(i<n%5 && ((mask>>i)&1)) {
        u32 index=mode%3==1?3-i:mode%3==2?1:i;
        data[index]=(word>>(8*i))&255;
    }
    return (u32)data[0]|((u32)data[1]<<8)|((u32)data[2]<<16)|((u32)data[3]<<24);
}
typedef u32 (*Callback)(u32);
static u32 add3(u32 x){return x+3;}
static u32 mul5(u32 x){return x*5;}
static u32 xor7(u32 x){return x^7;}
static u32 sub2(u32 x){return x-2;}
static Callback const callbacks[4]={add3,mul5,xor7,sub2};
u32 strided_call(u32 value,u32 reverse,u32 slot) {
    slot&=3;
    return callbacks[(reverse&1)?3-slot:slot](value);
}
