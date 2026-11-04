// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Bounded malloc/calloc/realloc/free, entirely inside the font's memory.
#include <stdlib.h>
typedef unsigned int u32;
typedef unsigned char u8;
__attribute__((noinline)) static u32 *make_pair(u32 value){
 u32 *p=malloc(2*sizeof(u32));
 if(!p) return p;
 p[0]=value;p[1]=value+7;
 return p;
}
u32 heap_escape(u32 value){
 u32 *p=make_pair(value);if(!p) return 0;
 u32 result=p[0]+p[1];free(p);return result;
}
u32 heap_calloc(u32 count,u32 value){
 count=(count&3)+1;
 u32 *p=calloc(count,sizeof(u32));if(!p) return 0;
 p[count-1]=value;u32 result=p[0]^p[count-1];free(p);return result;
}
u32 heap_resize(u32 value,u32 grow){
 u32 *p=malloc(sizeof(u32));if(!p) return 0;
 p[0]=value;u32 count=(grow&1)+1;
 u32 *q=realloc(p,count*sizeof(u32));if(!q){free(p);return 0;}
 if(count==2) q[1]=value+7;
 u32 result=q[0]+(count==2?q[1]:0);free(q);return result;
}
u32 heap_shrink(u32 value){
 u32 *p=make_pair(value);if(!p) return 0;
 u32 *q=realloc(p,sizeof(u32));if(!q){free(p);return 0;}
 u32 result=q[0];free(q);return result;
}
static void *zero_alloc(size_t n){return calloc(1,n);}
static void *(*const allocators[2])(size_t)={malloc,zero_alloc};
__attribute__((noinline)) static void *allocate(void *(*f)(size_t),size_t n){return f(n);}
__attribute__((noinline)) static void release(void (*f)(void *),void *p){f(p);}
u32 heap_indirect(u32 value,u32 which){
 u32 *p=allocate(allocators[which&1],sizeof(u32));if(!p) return 0;
 *p=value;u32 result=*p;release(free,p);return result;
}
u32 heap_pointer_copy(u32 value){
 u32 **p=malloc(sizeof(void *));if(!p) return 0;
 *p=&value;u32 **q=realloc(p,2*sizeof(void *));if(!q){free(p);return 0;}
 u32 result=**q;free(q);return result;
}
