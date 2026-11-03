// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Portable byte programs, with real libc calls retained by noinline helpers.
typedef unsigned long long u64;
typedef unsigned int u32;
typedef __SIZE_TYPE__ size_t;
extern int memcmp(const void *,const void *,size_t);
extern void *memchr(const void *,int,size_t);
extern size_t strlen(const char *);
extern size_t strnlen(const char *,size_t);
extern int strcmp(const char *,const char *);
extern int strncmp(const char *,const char *,size_t);
__attribute__((noinline)) static int compare(const void *a,const void *b,size_t n){return memcmp(a,b,n);}
u32 byte_order(u64 a,u64 b,u32 n){
 int r=compare(&a,&b,n%9);
 return (r>0)-(r<0);
}
u32 byte_equal(u64 a,u64 b,u32 n){return compare(&a,&b,n%9)==0;}
__attribute__((noinline)) static const unsigned char *find(const void *p,int c,size_t n){return memchr(p,c,n);}
u32 byte_find(u64 word,u32 needle,u32 n){
 const unsigned char *p=find(&word,(int)needle,n%9);
 return p?*p:256;
}
__attribute__((noinline)) static size_t length(const char *p){return strlen(p);}
__attribute__((noinline)) static size_t bounded_length(const char *p,size_t n){return strnlen(p,n);}
u32 byte_length(u64 word){u64 data[2]={word,0};return (u32)length((const char *)data);}
u32 byte_bounded_length(u64 word,u32 n){u64 data[2]={word,0};return (u32)bounded_length((const char *)data,n%10);}
__attribute__((noinline)) static int string_compare(const char *a,const char *b){return strcmp(a,b);}
__attribute__((noinline)) static int bounded_compare(const char *a,const char *b,size_t n){return strncmp(a,b,n);}
u32 string_order(u64 a,u64 b){u64 left[2]={a,0},right[2]={b,0};int r=string_compare((const char *)left,(const char *)right);return (r>0)-(r<0);}
u32 string_prefix_order(u64 a,u64 b,u32 n){u64 left[2]={a,0},right[2]={b,0};int r=bounded_compare((const char *)left,(const char *)right,n%10);return (r>0)-(r<0);}
