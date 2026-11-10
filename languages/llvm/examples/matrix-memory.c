// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
typedef unsigned U;
typedef unsigned char E;
typedef E M23 __attribute__((matrix_type(2, 3)));
typedef E M32 __attribute__((matrix_type(3, 2)));

U matrix_padded_load(U a, U b, U c, U d, U e, U f, U raw) {
    E source[16] = {a,b,c,d,e,f,17,18,19,20,21,22,23,24,25,26};
    U stride = (raw & 3) + 2;
    M23 m = __builtin_matrix_column_major_load(source, 2, 3, stride);
    return m[0][0] + 2*m[1][0] + 3*m[0][1] + 4*m[1][1] + 5*m[0][2] + 6*m[1][2];
}

U matrix_padded_store(U a, U b, U c, U d, U e, U f) {
    E output[8] = {99,99,99,99,99,99,99,99};
    M23 m;
    m[0][0]=a; m[1][0]=b; m[0][1]=c; m[1][1]=d; m[0][2]=e; m[1][2]=f;
    __builtin_matrix_column_major_store(m, output, 3);
    return output[0] + 2*output[1] + 3*output[2] + 4*output[3] +
           5*output[4] + 6*output[5] + 7*output[6] + 8*output[7];
}

U matrix_memory_pipeline(U a, U b, U c, U d, U e, U f) {
    E source[8] = {a,b,99,c,d,99,e,f}, output[8] = {99,99,99,99,99,99,99,99};
    M23 m = __builtin_matrix_column_major_load(source, 2, 3, 3);
    M32 t = __builtin_matrix_transpose(m);
    __builtin_matrix_column_major_store(t, output, 4);
    return output[0] + 2*output[1] + 3*output[2] + 4*output[3] +
           5*output[4] + 6*output[5] + 7*output[6] + 8*output[7];
}
