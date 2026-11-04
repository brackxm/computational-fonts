// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Independent scalar oracles; no LLVM experimental intrinsic declarations.
typedef unsigned int U;
U reference_first(U a,U b,U c,U d){
 U values[]={a&255,b&255,c&255,d&255};
 for(U i=0;i<4;++i)if(values[i])return i;
 return 4;
}
U reference_last(U a,U b,U c,U d,U mask,U fallback){
 U values[]={a,b,c,d};
 for(U i=4;i;--i)if(mask&(1u<<(i-1)))return values[i-1];
 return fallback;
}
U reference_match(U a,U b,U c,U d,U first,U second,U mask){
 U values[]={a,b,c,d};U result=0;
 for(U i=0;i<4;++i)if((mask&(1u<<i))&&(values[i]==first||values[i]==second))result|=1u<<i;
 return result;
}
U reference_callback(U x,U mask){
 if(mask&8)return x;
 if(mask&4)return x*7;
 if(mask&2)return x-5;
 if(mask&1)return x+3;
 return x;
}
