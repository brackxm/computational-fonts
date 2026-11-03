// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Indexed vector memory and independent native callback references.
typedef unsigned int u32;
__attribute__((noinline)) static u32 helper(const u32 *values,const u32 *indices,u32 count){
 u32 sum=0;
 #pragma clang loop vectorize(enable) vectorize_width(4) vectorize_predicate(enable) interleave_count(1) unroll(disable)
 for(u32 i=0;i<4;i++)if(i<count)sum+=values[indices[i]&3];
 return sum;
}
u32 gather_sum(u32 a,u32 b,u32 c,u32 d,u32 word,u32 n){
 u32 values[4]={a,b,c,d};u32 indices[4]={word&3,(word>>8)&3,(word>>16)&3,(word>>24)&3};
 return helper(values,indices,n%5);
}

typedef u32 (*Callback)(u32);
static u32 add3(u32 value){return value+3;}
static u32 mul5(u32 value){return value*5;}
static u32 xor7(u32 value){return value^7;}
static u32 sub2(u32 value){return value-2;}
static Callback const callbacks[4]={add3,mul5,xor7,sub2};
u32 gathered_call(u32 value,u32 indices,u32 mask,u32 slot){
 slot &= 3;
 return ((mask>>slot)&1)?callbacks[(indices>>(slot*8))&3](value):0;
}
u32 compressed_call(u32 value,u32 mask,u32 slot){
 Callback selected[4];u32 count=0;
 for(u32 i=0;i<4;i++)if((mask>>i)&1)selected[count++]=callbacks[i];
 slot &= 3;
 return slot<count?selected[slot](value):0;
}
