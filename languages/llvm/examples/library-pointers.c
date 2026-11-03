// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Runtime selection of standard library callbacks and supplied function bodies.
#include <string.h>
#include <strings.h>
typedef unsigned U;
typedef unsigned long long W;
typedef void* (*Copy)(void*,const void*,size_t);
typedef int (*Compare)(const void*,const void*,size_t);
typedef size_t (*Length)(const char*);
typedef void* (*Fill)(void*,int,size_t);
static Copy copies[2]={memcpy,memmove};
static Compare comparisons[2]={memcmp,bcmp};
__attribute__((noinline)) static size_t custom_length(const char*p){return (unsigned char)*p?99:0;}
__attribute__((noinline)) static void* custom_fill(void*p,int byte,size_t n){return memset(p,byte^85,n);}
static Length lengths[2]={strlen,custom_length};
static Fill fills[2]={memset,custom_fill};
__attribute__((noinline)) static Copy choose_copy(U which){return copies[which&1];}
W library_copy(U which,W value,U n){
    Copy local[2];W out=0;
    __builtin_memcpy(local,copies,sizeof(local));
    Copy callback=(which&2)?local[which&1]:choose_copy(which);
    callback(&out,&value,n>8?8:n);
    return out;
}
U library_equal(U which,W a,W b,U n){return comparisons[which&1](&a,&b,n>8?8:n)==0;}
W library_length(U which,W value){
    value&=0x00ffffffffffffffULL;
    return lengths[which&1]((const char*)&value);
}
W library_fill(U which,W value,U byte,U n){
    void* out=fills[which&1](&value,(int)byte,n>8?8:n);
    W result;__builtin_memcpy(&result,out,8);return result;
}
