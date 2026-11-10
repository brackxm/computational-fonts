// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
// clang -O1 -Xclang -disable-llvm-passes -fno-discard-value-names -S -emit-llvm
struct Annotated { unsigned x __attribute__((annotate("field-tag"))); };
unsigned annotated_value(unsigned x) {
    return __builtin_annotation(x, "value-tag") + 3;
}
unsigned annotated_variable(unsigned x) {
    unsigned y __attribute__((annotate("local-tag", 7))) = x;
    return y + 5;
}
unsigned annotated_field(unsigned x) {
    struct Annotated d;
    d.x = x;
    return d.x + 7;
}
