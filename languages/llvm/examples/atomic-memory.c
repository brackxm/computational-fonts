// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Named LLVM intrinsics keep real atomic bulk operations in frontend IR.
typedef unsigned U;
typedef unsigned long long W;
typedef unsigned long N;
extern void atomic_copy(void * __attribute__((align_value(4))),
                        const void * __attribute__((align_value(4))),N,U)
    __asm__("llvm.memcpy.element.unordered.atomic.p0.p0.i64");
extern void atomic_move(void * __attribute__((align_value(4))),
                        const void * __attribute__((align_value(4))),N,U)
    __asm__("llvm.memmove.element.unordered.atomic.p0.p0.i64");
extern void atomic_set(void * __attribute__((align_value(4))),unsigned char,N,U)
    __asm__("llvm.memset.element.unordered.atomic.p0.i64");

W atomic_copy_word(W word,U raw) {
    _Alignas(16) unsigned char source[8],dest[8];
    __builtin_memcpy(source,&word,8);
    __builtin_memset(dest,0x11,8);
    atomic_copy(dest,source,(raw&1)?8:4,4);
    W result;__builtin_memcpy(&result,dest,8);return result;
}

W atomic_move_word(W word,U direction) {
    _Alignas(16) unsigned char data[16];
    W upper=0x1716151413121110ULL;
    __builtin_memcpy(data,&word,8);__builtin_memcpy(data+8,&upper,8);
    U offset=(direction&1)?4:0;
    atomic_move(data+4-offset,data+offset,8,4);
    W result;__builtin_memcpy(&result,data,8);return result;
}

W atomic_set_word(W word,U fill,U raw) {
    _Alignas(16) unsigned char data[8];
    __builtin_memcpy(data,&word,8);
    atomic_set(data,(unsigned char)fill,(raw&1)?8:4,4);
    W result;__builtin_memcpy(&result,data,8);return result;
}
