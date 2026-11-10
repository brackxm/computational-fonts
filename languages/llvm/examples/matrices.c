// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// Clang -fenable-matrix; unsigned byte elements wrap after each matrix product.
typedef unsigned int U;
typedef unsigned char E;
typedef E M2 __attribute__((matrix_type(2,2)));
typedef E M23 __attribute__((matrix_type(2,3)));
typedef E M21 __attribute__((matrix_type(2,1)));
U matrix_product(U a,U b,U c,U d,U x,U y,U z,U w){
 M2 A,B;
 A[0][0]=a;A[1][0]=b;A[0][1]=c;A[1][1]=d;
 B[0][0]=x;B[1][0]=y;B[0][1]=z;B[1][1]=w;
 M2 P=A*B;
 return (U)P[0][0]+3u*P[1][0]+5u*P[0][1]+7u*P[1][1];
}
U matrix_transpose(U a,U b,U c,U d,U e,U f){
 M23 A;
 A[0][0]=a;A[1][0]=b;A[0][1]=c;A[1][1]=d;A[0][2]=e;A[1][2]=f;
 __auto_type T=__builtin_matrix_transpose(A);
 return (U)T[0][0]+2u*T[1][0]+3u*T[2][0]+4u*T[0][1]+5u*T[1][1]+6u*T[2][1];
}
U matrix_chain(U a,U b,U c,U d,U x,U y){
 M2 A;
 M21 B;
 A[0][0]=a;A[1][0]=b;A[0][1]=c;A[1][1]=d;
 B[0][0]=x;B[1][0]=y;
 M21 P=__builtin_matrix_transpose(A)*B;
 return (U)P[0][0]|((U)P[1][0]<<8);
}
