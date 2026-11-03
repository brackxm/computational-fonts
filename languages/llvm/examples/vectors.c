// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Fixed integer vectors, runtime lane selection, shuffles and reductions.
typedef unsigned int u32;
typedef u32 V __attribute__((vector_size(16)));
u32 vector_mix(u32 a,u32 b,u32 c,u32 d,u32 i){
 V x={a,b,c,d}, y={3,5,7,11};
 V r=(x+y)^__builtin_shufflevector(x,y,3,0,5,2);
 return r[i&3];
}
u32 vector_reduce(u32 a,u32 b,u32 c,u32 d){V x={a,b,c,d};return __builtin_reduce_add(x);}
u32 vector_loop(u32 a,u32 b,u32 c,u32 d){
 u32 x[4]={a,b,c,d},y[4];
 #pragma clang loop vectorize(enable) interleave_count(1) unroll(disable)
 for(u32 i=0;i<4;i++)y[i]=x[i]^(x[(i+1)&3]>>3);
 return y[0]+y[1]+y[2]+y[3];
}
