// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Clang can name target-independent LLVM intrinsics through asm declarations.
// -O0 preserves these calls; -O1 canonicalizes them to fixed shuffles.
typedef unsigned u32;
typedef u32 v4 __attribute__((ext_vector_type(4)));
typedef u32 v2 __attribute__((ext_vector_type(2)));
#ifndef NATIVE_REFERENCE
extern v4 reverse(v4) __asm__("llvm.vector.reverse.v4i32");
extern v4 splice(v4,v4,int) __asm__("llvm.vector.splice.v4i32");
extern v4 interleave(v2,v2) __asm__("llvm.vector.interleave2.v4i32");
extern v4 insert(v4,v2,unsigned long long) __asm__("llvm.vector.insert.v4i32.v2i32");
extern v2 extract(v4,unsigned long long) __asm__("llvm.vector.extract.v2i32.v4i32");
#endif

u32 shape_mix(u32 a,u32 b,u32 c,u32 d) {
    v4 x={a,b,c,d};
#ifdef NATIVE_REFERENCE
    // Ordinary C vector shuffles avoid host backend failures for the explicit
    // subvector intrinsics while retaining an independent vector computation.
    v4 r=__builtin_shufflevector(x,x,3,2,1,0);
    v4 y=__builtin_shufflevector(r,x,3,4,5,6);
    v2 hi=__builtin_shufflevector(y,y,2,3);
    v4 z=__builtin_shufflevector(hi,hi,0,2,1,3);
    z[2]=c;z[3]=d;
#else
    v4 y=splice(reverse(x),x,-1);
    v2 hi=extract(y,2);
    v4 z=interleave(hi,hi);
    z=insert(z,(v2){c,d},2);
#endif
    return z[0]+z[1]*3+z[2]*5+z[3]*7+y[0]*13;
}
