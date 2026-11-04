// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Integral 64-bit pointer casts, tags and little-endian byte reconstruction.
typedef unsigned int u32;
typedef unsigned long long u64;
typedef unsigned char u8;
typedef __UINTPTR_TYPE__ uptr;
typedef u32 (*callback)(u32);

__attribute__((noinline)) static u32 *untag(uptr bits){return (u32 *)(bits&~(uptr)3);}
u32 tagged_data(u32 value,u32 index){
 u32 data[4]={value,value+7,value^0xa5a5a5a5U,~value};
 return *untag((uptr)&data[index&3]|3);
}
__attribute__((aligned(4))) static u32 add_three(u32 x){return x+3;}
__attribute__((aligned(4))) static u32 sub_five(u32 x){return x-5;}
static const uptr callback_bits[2]={(uptr)add_three,(uptr)sub_five};
__attribute__((noinline)) static callback untag_callback(uptr bits){return (callback)(bits&~(uptr)3);}
u32 tagged_callback(u32 value,u32 which){
 return untag_callback(callback_bits[which&1]|3)(value);
}
__attribute__((noinline)) static uptr fold_bytes(const u8 *b){
 return (uptr)b[0]|((uptr)b[1]<<8)|((uptr)b[2]<<16)|((uptr)b[3]<<24)|
        ((uptr)b[4]<<32)|((uptr)b[5]<<40)|((uptr)b[6]<<48)|((uptr)b[7]<<56);
}
u32 byte_roundtrip(u32 value){
 u32 *p=&value;
 uptr bits=fold_bytes((const u8 *)&p);
 return *(u32 *)bits;
}
u32 pointer_distance(u32 index){
 u8 data[16];
 return (u32)((uptr)&data[index&15]-(uptr)data);
}
u32 alignment_offset(u32 index){
 __attribute__((aligned(16))) u8 data[16];
 return (u32)((uptr)&data[index&15]&15);
}
__attribute__((noinline)) static void *from_bits(uptr bits){return (void *)bits;}
u64 numeric_bits(u64 bits){return (uptr)from_bits((uptr)bits);}
u32 pointer_patch(u32 value){
 __attribute__((aligned(8))) u8 data[8]={0,0,0,0,0,0,0,0};
 data[2]=(u8)value;
 u8 *p=&data[3];
 u8 *bytes=(u8 *)&p;
 bytes[0]-=1;
 return *p;
}
