// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Predicated tails and portable native references for byte compaction.
typedef unsigned int u32;
__attribute__((noinline)) static u32 helper(const u32 *xs,u32 n){
 u32 result=0;
 #pragma clang loop vectorize(enable) vectorize_predicate(enable) vectorize_width(4) interleave_count(1) unroll(disable)
 for(u32 i=0;i<4;i++) if(i<n) result += xs[i];
 return result;
}
u32 masked_sum(u32 a,u32 b,u32 c,u32 d,u32 n){
 u32 xs[4]={a,b,c,d}; return helper(xs,n%5);
}

u32 packed_word(u32 word,u32 mask) {
 u32 result=0,j=0;
 for(u32 i=0;i<4;i++) if((mask>>i)&1) {result|=((word>>(i*8))&255)<<(j*8);j++;}
 return result;
}
u32 expanded_word(u32 word,u32 mask,u32 fallback) {
 u32 result=0,j=0;
 for(u32 i=0;i<4;i++) {
  u32 value=fallback&255;
  if((mask>>i)&1) {value=(word>>(j*8))&255;j++;}
  result|=value<<(i*8);
 }
 return result;
}
