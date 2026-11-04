// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Runtime concatenation and explicit glibc fortified string entry points.
typedef unsigned long long u64;
typedef unsigned int u32;
typedef __SIZE_TYPE__ size_t;
extern char *strcat(char *,const char *);
extern char *strncat(char *,const char *,size_t);
extern char *__strcpy_chk(char *,const char *,size_t);
extern char *__stpcpy_chk(char *,const char *,size_t);
extern char *__strncpy_chk(char *,const char *,size_t,size_t);
extern char *__stpncpy_chk(char *,const char *,size_t,size_t);
extern char *__strcat_chk(char *,const char *,size_t);
extern char *__strncat_chk(char *,const char *,size_t,size_t);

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

u64 string_concat(u64 prefix,u64 word){
 u64 source[2]={word,0},dest[2]={prefix&0xffffff,0};
 char *p=strcat((char *)dest,(const char *)source);
 return p==(char *)dest?dest[0]:0;
}
u64 string_nconcat(u64 prefix,u64 word,u32 count){
 u64 source[2]={word,0},dest[2]={prefix&0xffffff,0};
 char *p=strncat((char *)dest,(const char *)source,count%9);
 return p==(char *)dest?dest[0]:0;
}
u64 checked_string_copy(u64 word,u32 bound){
 u64 source[2]={word,0},dest[2]={0,0};
 char *p=__strcpy_chk((char *)dest,(const char *)source,bound);
 return p==(char *)dest?dest[0]:0;
}
u32 checked_string_copy_end(u64 word,u32 bound){
 u64 source[2]={word,0},dest[2]={0,0};
 return position(__stpcpy_chk((char *)dest,(const char *)source,bound),(const char *)dest);
}
u64 checked_string_pad(u64 word,u32 count,u32 bound){
 u64 source[2]={word,0},dest[2]={~0ULL,~0ULL};
 char *p=__strncpy_chk((char *)dest,(const char *)source,count%9,bound);
 return p==(char *)dest?dest[0]:0;
}
u32 checked_string_pad_end(u64 word,u32 count,u32 bound){
 u64 source[2]={word,0},dest[2]={0,0};
 return position(__stpncpy_chk((char *)dest,(const char *)source,count%9,bound),(const char *)dest);
}
u64 checked_string_concat(u64 prefix,u64 word,u32 bound){
 u64 source[2]={word,0},dest[2]={prefix&0xffffff,0};
 char *p=__strcat_chk((char *)dest,(const char *)source,bound);
 return p==(char *)dest?dest[0]:0;
}
u64 checked_string_nconcat(u64 prefix,u64 word,u32 count,u32 bound){
 u64 source[2]={word,0},dest[2]={prefix&0xffffff,0};
 char *p=__strncat_chk((char *)dest,(const char *)source,count%9,bound);
 return p==(char *)dest?dest[0]:0;
}
