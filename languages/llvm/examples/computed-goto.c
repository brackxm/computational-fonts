// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// GNU C labels-as-values, pointer transport and bounded threaded dispatch.
typedef unsigned int U;
__attribute__((noinline)) U computed_table(U value,U which){
 static void *const labels[]={&&add,&&bitxor,&&multiply,&&subtract};
 goto *labels[which&3];
add:return value+3;
bitxor:return value^5;
multiply:return value*7;
subtract:return value-4;
}
__attribute__((noinline)) static void *fetch(void *const *table,U index){return table[index];}
__attribute__((noinline)) U computed_copy(U value,U which){
 static void *const labels[]={&&add,&&bitxor,&&multiply,&&subtract};
 void *copy[4];__builtin_memcpy(copy,labels,sizeof copy);
 goto *fetch(copy,which&3);
add:return value+3;
bitxor:return value^5;
multiply:return value*7;
subtract:return value-4;
}
__attribute__((noinline)) static void *identity(void *p){return p;}
__attribute__((noinline)) U computed_transfer(U value,U which){
 void *p=which&1?&&yes:&&no;
 goto *identity(p);
yes:return value+9;
no:return value-4;
}
__attribute__((noinline)) U threaded_code(U value,U code,U count){
 static void *const labels[]={&&add,&&bitxor,&&multiply,&&stop};
 U left=(count&3)+1;
 goto *labels[code&3];
add:value+=3;goto next;
bitxor:value^=5;goto next;
multiply:value*=7;goto next;
stop:return value;
next:
 if(!--left)return value;
 code>>=2;goto *labels[code&3];
}
