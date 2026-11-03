// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Clang -ffixed-point. Integer entry/return values carry raw fixed-point bits.
typedef short _Accum A;
typedef unsigned short _Accum U;
typedef _Sat short _Accum S;
typedef _Sat unsigned short _Accum T;
#define BINARY(name,type,op) \
unsigned short name(unsigned short a,unsigned short b) { \
    type x,y,r; unsigned short bits; \
    __builtin_memcpy(&x,&a,2); __builtin_memcpy(&y,&b,2); \
    r=x op y; __builtin_memcpy(&bits,&r,2); return bits; \
}
BINARY(fixed_mul,A,*)
BINARY(fixed_div,A,/)
BINARY(fixed_sat_mul,S,*)
BINARY(fixed_sat_div,S,/)
BINARY(fixed_unsigned_mul,U,*)
BINARY(fixed_unsigned_div,U,/)
BINARY(fixed_unsigned_sat_mul,T,*)
BINARY(fixed_unsigned_sat_div,T,/)
#define FRACTION(name,type) \
unsigned char name(unsigned char a,unsigned char b) { \
    type x,y,r; unsigned char bits; \
    __builtin_memcpy(&x,&a,1); __builtin_memcpy(&y,&b,1); \
    r=x*y; __builtin_memcpy(&bits,&r,1); return bits; \
}
FRACTION(fixed_fraction_mul,short _Fract)
FRACTION(fixed_unsigned_fraction_mul,unsigned short _Fract)
