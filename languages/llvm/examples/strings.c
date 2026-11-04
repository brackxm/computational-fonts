// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// String library calls with runtime characters, bytes and copy sizes.
typedef unsigned long long u64;
typedef unsigned int u32;
typedef __SIZE_TYPE__ size_t;
extern char *strchr(const char *,int);
extern char *strrchr(const char *,int);
extern char *strcpy(char *,const char *);
extern char *stpcpy(char *,const char *);
extern char *strncpy(char *,const char *,size_t);
extern char *stpncpy(char *,const char *,size_t);

static u32 position(const char *p,const char *base){
 if(p==base) return 0;
 if(p==base+1) return 1;
 if(p==base+2) return 2;
 if(p==base+3) return 3;
 if(p==base+4) return 4;
 if(p==base+5) return 5;
 if(p==base+6) return 6;
 if(p==base+7) return 7;
 if(p==base+8) return 8;
 return 256;
}

u32 string_first(u64 word,u32 needle){
 u64 data[2]={word,0};
 return position(strchr((const char *)data,(int)needle),(const char *)data);
}
u32 string_last(u64 word,u32 needle){
 u64 data[2]={word,0};
 return position(strrchr((const char *)data,(int)needle),(const char *)data);
}
u64 string_copy(u64 word){
 u64 source[2]={word,0},dest[2]={~0ULL,~0ULL};
 char *p=strcpy((char *)dest,(const char *)source);
 return p==(char *)dest?dest[0]:0;
}
u32 string_copy_end(u64 word){
 u64 source[2]={word,0},dest[2]={0,0};
 return position(stpcpy((char *)dest,(const char *)source),(const char *)dest);
}
u64 string_pad(u64 word,u32 count){
 u64 source[2]={word,0},dest[2]={~0ULL,~0ULL};
 char *p=strncpy((char *)dest,(const char *)source,count%9);
 return p==(char *)dest?dest[0]:0;
}
u32 string_pad_end(u64 word,u32 count){
 u64 source[2]={word,0},dest[2]={0,0};
 return position(stpncpy((char *)dest,(const char *)source,count%9),(const char *)dest);
}
