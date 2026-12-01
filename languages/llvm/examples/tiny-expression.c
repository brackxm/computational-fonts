// Copyright 2026 Michael Brackx
// SPDX-License-Identifier: Apache-2.0
typedef short Registers __attribute__((ext_vector_type(8)));

enum EvalStatus {
    EVAL_OK,
    DIVISION_BY_ZERO,
    OVERFLOW,
    INVALID_PROGRAM,
};

// Each instruction is one byte: operator (2 bits), left register (3 bits),
// and right register (3 bits), starting at the least significant bit.
unsigned int tiny_expression(short a, short b, short c, short d, unsigned int program) {
    Registers registers = {a, b, c, d};
    unsigned int status = program >> 24 ? INVALID_PROGRAM : EVAL_OK;

#pragma clang loop unroll(full)
    for (unsigned int step = 0; step < 3; ++step) {
        unsigned int instruction = program >> (8 * step);
        unsigned int operation = instruction & 3;
        unsigned int left_index = (instruction >> 2) & 7;
        unsigned int right_index = (instruction >> 5) & 7;
        short left = registers[left_index];
        short right = registers[right_index];
        short sum, difference, product;
        unsigned int add_status = __builtin_add_overflow(left, right, &sum) ? OVERFLOW : EVAL_OK;
        unsigned int sub_status = __builtin_sub_overflow(left, right, &difference) ? OVERFLOW : EVAL_OK;
        unsigned int mul_status = __builtin_mul_overflow(left, right, &product) ? OVERFLOW : EVAL_OK;
        unsigned int div_status = right == 0 ? DIVISION_BY_ZERO :
                                  left == -32768 && right == -1 ? OVERFLOW : EVAL_OK;
        // Guard both exceptional divisions before evaluating the quotient.
        short divisor = div_status == EVAL_OK ? right : 1;
        short quotient = (_BitInt(16))left / (_BitInt(16))divisor;
        short value = operation < 2 ? (operation == 0 ? sum : difference) :
                                      (operation == 2 ? product : quotient);
        unsigned int next = operation < 2 ? (operation == 0 ? add_status : sub_status) :
                                            (operation == 2 ? mul_status : div_status);
        // Register 7 is constant zero. All other sources must already exist.
        if ((left_index >= 4 + step && left_index < 7) ||
            (right_index >= 4 + step && right_index < 7))
            next = INVALID_PROGRAM;
        if (status == EVAL_OK)
            status = next;
        registers[4 + step] = value;
    }

    return status << 16 | (status == EVAL_OK ? (unsigned short)registers[6] : 0);
}
